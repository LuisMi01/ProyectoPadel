# Despliegue: API y base de datos en Railway, web en Vercel

```
Navegador ──► https://<web>.vercel.app            web estática (Vercel)
                 │
                 └─ /api/*  ──rewrite de vercel.json──►  https://<api>.up.railway.app   API (Railway, Dockerfile)
                                                            ├──► PostgreSQL (Railway, red privada)
                                                            └──► Resend (correo, por HTTPS)
```

**Por qué la web llama a `/api` y no directamente a Railway.** La sesión es una cookie que pone la
API. Si la web está en `vercel.app` y la API en `railway.app`, son sitios distintos y la cookie es de
terceros: con `SameSite=Lax` no viaja, y con `SameSite=None` Safari (y cada vez más navegadores) la
bloquea. Con el *rewrite*, el navegador solo habla con el dominio de la web y la cookie es propia.
Tampoco hace falta CORS. Funciona igual con dominio propio.

**Por qué Resend y no SMTP.** Railway bloquea la salida por SMTP en los planes Free, Trial y Hobby
(solo la abre en Pro). La API envía el correo con la API HTTPS de Resend (`CORREO_MODO=resend`).
Si algún día se usa otro proveedor por SMTP, basta con `CORREO_MODO=smtp` y las variables `SMTP_*`.

> El código de este montaje tiene que estar en la rama que despliegues. Hasta que el PR se fusione,
> despliega la rama `feature/acceso-railway` (o `develop` después de fusionarlo).

## 1. Railway: base de datos

1. *New Project* → *Deploy PostgreSQL* (o, en un proyecto existente, *+ New → Database → PostgreSQL*).
2. En el servicio de Postgres, *Settings → Region*: **EU West (Amsterdam)**, para que los datos de los
   usuarios se queden en la UE.

No hay que crear tablas: la API aplica las migraciones sola en cada despliegue.

## 2. Railway: API

1. *+ New → GitHub Repo* → `LuisMi01/ProyectoPadel`.
2. En el servicio nuevo, *Settings*:
   - *Source → Root Directory*: `backend`. Railway encuentra `backend/Dockerfile` y lo usa (si no lo
     detectara, añade la variable `RAILWAY_DOCKERFILE_PATH=Dockerfile`).
   - *Source → Branch*: la rama que quieras desplegar (ver la nota de arriba).
   - *Source → Watch Paths*: `/backend/**`, para que un cambio solo de la web no redespliegue la API.
   - *Deploy → Healthcheck Path*: `/internas/estado`.
   - *Region*: la misma que Postgres (EU West).
   - *Networking → Generate Domain*. Puedes editar el nombre antes de crearlo, p. ej.
     `palaideal-api.up.railway.app`. **Apúntalo**: es el `<api>` de los pasos siguientes.
3. *Variables → Raw Editor* y pega esto, cambiando lo que va entre `< >`:

   ```env
   DATABASE_URL=${{Postgres.DATABASE_URL}}
   ENTORNO=produccion
   WEB_URL=https://<web>.vercel.app
   CORS_ORIGINS=["https://<web>.vercel.app"]
   CORREO_MODO=resend
   RESEND_API_KEY=<clave de Resend, empieza por re_>
   CORREO_REMITENTE=palaideal <onboarding@resend.dev>
   TOKEN_INTERNO=<cadena aleatoria larga>
   ```

   - `${{Postgres.DATABASE_URL}}` es una referencia de Railway a la base del paso 1, por la red
     privada (`Postgres` es el nombre del servicio; si lo renombraste, cámbialo). No copies la URL a
     mano. La API acepta el formato `postgresql://…` de Railway tal cual.
   - `WEB_URL`: el dominio público de la web, sin barra final. El enlace del correo apunta ahí.
   - `CORS_ORIGINS`: el mismo dominio, en formato JSON. La API rechaza (403) cualquier POST que llegue
     con otro `Origin`.
   - `TOKEN_INTERNO`: protege `GET /internas/catalogo`. Genera uno con `openssl rand -hex 32` o
     `python -c "import secrets; print(secrets.token_hex(32))"`.
   - Opcional: `ANTHROPIC_API_KEY` para las explicaciones con IA (sin ella se usa la plantilla).
   - `PORT` no hace falta: lo pone Railway y la imagen lo usa.
4. *Deploy*. En los logs verás las migraciones de Alembic y después `Uvicorn running on…`.

## 3. Resend: correo

1. Crea la cuenta en resend.com → *API Keys → Create API Key* (permiso *Sending access*) y pégala en
   `RESEND_API_KEY` en Railway.
2. **Para probar ya:** sin dominio verificado, Resend solo deja enviar desde `onboarding@resend.dev` y
   solo a la dirección con la que creaste la cuenta de Resend. Por eso `CORREO_REMITENTE` lleva ese
   remitente: pide el enlace con **tu** correo.
3. **Para usuarios reales:** *Domains → Add Domain* (p. ej. `palaideal.es`), añade en el DNS los
   registros que indica (SPF y DKIM) y, cuando aparezca como verificado, cambia en Railway
   `CORREO_REMITENTE=palaideal <no-responder@palaideal.es>`.

## 4. Vercel: web

1. En `vercel.json` (raíz del repositorio), cambia el destino del *rewrite* por el dominio de Railway
   del paso 2. El valor de ahora (`pon-aqui-tu-api.invalid`) no existe a propósito: no lleva a ningún
   sitio hasta que pongas el tuyo.

   ```json
   "rewrites": [
     { "source": "/api/:path*", "destination": "https://<api>.up.railway.app/:path*" }
   ]
   ```

   Va en una rama y PR como cualquier cambio (docs/GITFLOW.md). El destino de un *rewrite* no admite
   variables de entorno de Vercel, por eso está escrito en el archivo.
2. *Settings → Environment Variables*: `PUBLIC_API_URL` = `/api` (Production y Preview).
3. Vuelve a desplegar: `PUBLIC_API_URL` se lee al compilar, no en tiempo de ejecución.

`vercel.json` ya desactiva la caché de Vercel para `/api` (`x-vercel-enable-rewrite-caching: 0`) y la
API responde con `Cache-Control: no-store`: ninguna respuesta con datos de un usuario se puede servir
a otro.

## 5. Comprobar que funciona

1. `https://<api>.up.railway.app/internas/estado` → `{"estado":"ok","base_de_datos":true}`.
2. `https://<web>.vercel.app/api/internas/estado/` → lo mismo (el proxy funciona).
3. En `https://<web>.vercel.app/acceso/`, pide un enlace con tu correo, ábrelo en el mismo navegador
   y deberías acabar en *Tu cuenta* con tu correo arriba. Prueba también en Safari o en un iPhone.

| Síntoma | Causa probable |
|---|---|
| «El acceso por correo todavía no está activo» | Falta `PUBLIC_API_URL=/api` en Vercel, o no se ha vuelto a desplegar. |
| «No hemos podido enviar el enlace» | Mira los logs de la API en Railway: `Resend rechazó el correo: HTTP 403 …` (remitente sin verificar o destinatario que no es el de tu cuenta de Resend), `CORREO_MODO=resend sin RESEND_API_KEY`, o `CORREO_MODO=consola fuera de local`. |
| «No hemos podido enviar el enlace» y en Railway no aparece la petición | El *rewrite* de `vercel.json` aún apunta a `pon-aqui-tu-api.invalid` o a un dominio mal escrito. |
| 403 «Origen no permitido» | `CORS_ORIGINS` no coincide exactamente con el dominio de la web (`https://`, sin barra final). |
| El correo lleva a `localhost` | Falta `WEB_URL` en Railway. |
| «El enlace es bueno, pero no hemos podido abrir tu sesión» | La cookie no se guarda: comprueba que `PUBLIC_API_URL` es `/api` y no el dominio de Railway, y que el navegador no bloquea las cookies. |
| El despliegue falla en Railway | Logs del *build* o del arranque: lo más habitual es `DATABASE_URL` sin la referencia a Postgres. |

**Probar antes de llegar a `main`.** La rama de producción de Vercel es `main`, así que hasta la
próxima *release* estos cambios solo están en las *previews*. Cada rama tiene una URL de *preview* fija
(Vercel → *Deployments* → la rama → *Domains*, del estilo `…-git-feature-acceso-railway-….vercel.app`).
Para probar ahí, pon esa URL en `WEB_URL` y en `CORS_ORIGINS` de Railway (se pueden poner las dos:
`CORS_ORIGINS=["https://<preview>","https://<web>"]`). La API rechaza los POST de cualquier dominio
que no esté en `CORS_ORIGINS`, y el enlace del correo siempre lleva a `WEB_URL`. Si la *preview* pide
iniciar sesión en Vercel (*Deployment Protection*), ábrela con tu cuenta de Vercel en ese navegador.

## Probar el mismo montaje en local

```bash
docker compose up -d
cd backend && uv run alembic upgrade head && uv run python -m uvicorn app.main:app --reload
cd frontend && PUBLIC_API_URL=/api npm run dev     # o PUBLIC_API_URL=/api en frontend/.env
```

El servidor de desarrollo reenvía `/api` a `http://localhost:8000` (`astro.config.mjs`), igual que
Vercel en producción. Para probar la imagen de Railway tal cual:

```bash
docker build -t palaideal-api backend
docker run --rm -p 8000:8000 --network app_default -e ENTORNO=local \
  -e DATABASE_URL=postgresql://padel:padel@db:5432/padel palaideal-api
```

## Más adelante

- **Dominio propio** (p. ej. `palaideal.es` en Vercel): cambia `WEB_URL` y `CORS_ORIGINS` en Railway.
  El *rewrite* puede seguir igual.
- **Tareas programadas** (`python -m app.jobs daily|weekly|monthly`): en Railway, otro servicio del
  mismo repositorio con *Root Directory* `backend`, las mismas variables, *Custom Start Command*
  `python -m app.jobs daily` y un *Cron Schedule* (en UTC, p. ej. `0 4 * * *`). Entre otras cosas,
  borra los enlaces de acceso caducados. No hace falta para que el acceso funcione.
- **Límite por IP**: la API se fía de `X-Forwarded-For`, que Vercel reescribe con la IP real. Quien
  llame directamente al dominio de Railway podría falsearla, pero sigue valiendo el límite por correo.
