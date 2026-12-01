# Cuentas y sesión de usuario

Sin contraseñas: **crear cuenta e iniciar sesión son el mismo paso**. La persona escribe su correo,
recibe un enlace y, al abrirlo, entra. Si el correo no tenía cuenta, se crea en ese momento.

## Flujo

```
Web (/acceso/)                     API                                   Base de datos
──────────────                     ───                                   ─────────────
correo ──► POST /acceso/enlace ──► límite: 5/hora por correo y 20/hora por IP
                                   token aleatorio ───────────────────► token_acceso (solo el hash, 15 min)
                                   correo con {WEB_URL}/acceso/verificar/?token=…
◄── 202 (exista o no la cuenta)

/acceso/verificar/?token=… ──► POST /acceso/verificar
                                   ¿hash válido y sin caducar? ───────► token_acceso
                                   crea usuario si no existe ─────────► usuario
                                   sesión nueva ──────────────────────► sesion (solo el hash, 30 días)
                                   borra todos los enlaces de ese correo
◄── 204 + cookie «sesion» (HttpOnly, SameSite)

GET /perfil (con la cookie) ──► usuario de la sesión, o 401
POST /acceso/cerrar ──────────► borra la sesión y la cookie
POST /acceso/cerrar-todas ────► borra todas las sesiones del usuario
DELETE /perfil ───────────────► borra el usuario (sesiones, palas y avisos en cascada)
```

| Respuesta | Cuándo |
|---|---|
| `202` en `/acceso/enlace` | Siempre que se envía, exista o no la cuenta (no revela qué correos están registrados). |
| `429` en `/acceso/enlace` | Más de `ENLACES_POR_HORA` enlaces para el mismo correo, o más de `ENLACES_POR_HORA_IP` desde la misma IP, en una hora. |
| `503` en `/acceso/enlace` | El envío del correo ha fallado (Resend o SMTP), o `CORREO_MODO=consola` fuera de local. No queda ningún token creado. El motivo está en el log de la API. |
| `400` en `/acceso/verificar` | Token inventado, caducado o ya usado. |
| `403` en cualquier POST/DELETE | La cabecera `Origin` no está en `CORS_ORIGINS` (protección CSRF, `app/core/origen.py`). |

Código: `app/services/acceso.py`, `app/api/routes/acceso.py`, `app/core/correo.py`,
`app/services/plantillas_correo.py`. Tests del flujo completo: `tests/test_acceso.py`.

## Seguridad

- Tokens de 256 bits (`secrets.token_urlsafe(32)`); en la base de datos solo su SHA-256.
- El enlace caduca a los 15 minutos, sirve una vez y, al entrar, invalida los demás pedidos.
- Cookie `HttpOnly` (JavaScript no puede leerla), `Secure` fuera de local y `SameSite=Lax`.
- Las peticiones que cambian datos se rechazan si vienen de otra web (`Origin`).
- Límite por IP (bloque /64 en IPv6) para que nadie use la API para enviar correos masivos. Solo se
  guarda un hash de la IP, que desaparece al borrarse el enlace caducado.
- `CORREO_MODO=consola` solo funciona en local: fuera da error, para que un despliegue mal configurado
  se note y para que los enlaces de acceso no acaben en los logs.
- Borrar la cuenta elimina sesiones, palas guardadas y avisos; las recomendaciones quedan anónimas.

## Configuración (`backend/.env`)

| Variable | Por defecto | Para qué |
|---|---|---|
| `WEB_URL` | `http://localhost:4321` | Base del enlace del correo. En producción, el dominio de la web. |
| `CORS_ORIGINS` | `["http://localhost:4321"]` | Orígenes que pueden llamar a la API con cookie. Debe incluir `WEB_URL`. |
| `CORREO_MODO` | `consola` | `consola` escribe el correo en el log (solo local); `resend` lo envía con la API HTTPS de Resend (la opción en Railway); `smtp` lo envía por SMTP. |
| `CORREO_REMITENTE` | `palaideal <no-responder@palaideal.es>` | Remitente. El dominio debe estar verificado en el proveedor. |
| `RESEND_API_KEY` | — | Clave de Resend (`re_…`) con `CORREO_MODO=resend`. |
| `SMTP_HOST`, `SMTP_PUERTO`, `SMTP_USUARIO`, `SMTP_PASSWORD` | — / `587` | Datos del proveedor con `CORREO_MODO=smtp`. |
| `SMTP_SEGURIDAD` | `starttls` | `starttls` (587), `ssl` (465) o `ninguno`. |
| `TOKEN_ACCESO_MINUTOS` | `15` | Validez del enlace. |
| `ENLACES_POR_HORA` | `5` | Límite por correo. |
| `ENLACES_POR_HORA_IP` | `20` | Límite por IP. |
| `SESION_DIAS` | `30` | Duración de la sesión. |
| `COOKIE_SAMESITE` | `lax` | Ver "Despliegue". |
| `COOKIE_DOMINIO` | vacío | Normalmente vacío (la cookie queda en el dominio de la API). |

Proveedor de correo: **Resend**, por su API HTTPS, porque Railway bloquea la salida por SMTP en los
planes Free, Trial y Hobby. Con `CORREO_MODO=smtp` vale cualquier proveedor con SMTP (Brevo, Amazon
SES, Postmark…) sin tocar código.

## Despliegue: la web llama a la API a través de `/api`

La cookie de sesión la pone la API y el navegador la envía en cada `fetch(..., {credentials: "include"})`
de la web. Con `SameSite=Lax`, solo viaja si la web y la API son el **mismo sitio**:

| Web | API | ¿Funciona? |
|---|---|---|
| `palaideal.vercel.app` | `palaideal.vercel.app/api` → Railway (*rewrite* de `vercel.json`) | ✓ la cookie es de la web (**montaje elegido**) |
| `localhost:4321` | `localhost:4321/api` → `localhost:8000` (proxy de `astro.config.mjs`) | ✓ (desarrollo) |
| `palaideal.es` | `api.palaideal.es` | ✓ mismo sitio |
| `palaideal.vercel.app` | `palaideal-api.up.railway.app` | ✗ sitios distintos: la cookie no viaja |

Por eso en producción `PUBLIC_API_URL=/api`. La otra salida, `COOKIE_SAMESITE=none` con la API en
otro dominio, falla en Safari y en los navegadores que bloquean cookies de terceros. Pasos completos
de Railway, Resend y Vercel: **docs/DESPLIEGUE.md**.

Detrás del proxy, la API (`app/core/proxy.py`) trata igual las rutas con y sin barra final (la web se
publica con barra final y Vercel puede reenviarlas así) y responde con `Cache-Control: no-store`.

### IP real detrás del proxy

Vercel y Railway ponen proxies delante de la API. Para que el límite por IP vea la IP del usuario y no
la del proxy, uvicorn arranca con `--proxy-headers --forwarded-allow-ips='*'` (ya lo hace
`backend/Dockerfile`). Vercel reescribe `X-Forwarded-For` con la IP real; quien llame directamente al
dominio de Railway podría falsearla, pero sigue valiendo el límite por correo.

## Desarrollo local

```bash
docker compose up -d
cd backend && uv run alembic upgrade head && uv run python -m uvicorn app.main:app --reload
cd frontend && npm run dev
```

Pide un enlace en http://localhost:4321/acceso/: con `CORREO_MODO=consola`, el correo (con el enlace)
aparece en la terminal de la API.

## Pendiente

- Verificar en Resend el dominio remitente (SPF/DKIM). Hasta entonces solo se puede enviar desde
  `onboarding@resend.dev` a la dirección de la cuenta de Resend (docs/DESPLIEGUE.md).
- Volcar a la cuenta las palas guardadas y los avisos que hoy viven en el navegador (`lib/cuenta.ts`),
  cuando el catálogo esté en la base de datos.
