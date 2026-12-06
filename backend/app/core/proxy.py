"""Ajustes para servir la API detrás del proxy de la web (docs/DESPLIEGUE.md).

En producción la web llama a /api/… en su propio dominio y Vercel reenvía la petición a Railway.
Así la cookie de sesión es del mismo sitio que la web y la aceptan todos los navegadores.

Son middlewares ASGI puros (no BaseHTTPMiddleware) para no tocar las respuestas en flujo (SSE).
"""

from starlette.types import ASGIApp, Message, Receive, Scope, Send


class SinBarraFinal:
    """Trata /acceso/enlace/ igual que /acceso/enlace.

    La web se publica con barra final en todas las URL (vercel.json, trailingSlash), así que
    Vercel puede reenviar /api/perfil como /perfil/. FastAPI respondería con una redirección a la
    URL sin barra, pero con el dominio de Railway: el navegador saldría del proxy y la cookie
    dejaría de viajar. Quitar la barra antes de buscar la ruta lo evita.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and len(scope["path"]) > 1 and scope["path"].endswith("/"):
            scope = dict(scope)
            scope["path"] = scope["path"].rstrip("/") or "/"
            if scope.get("raw_path"):
                scope["raw_path"] = scope["raw_path"].rstrip(b"/") or b"/"
        await self.app(scope, receive, send)


class SinCache:
    """Cache-Control: no-store en las respuestas que no digan otra cosa.

    Las respuestas de la API son de cada usuario (perfil, cookie de sesión…). Vercel cachea por
    defecto las respuestas que pasan por un rewrite externo si la cabecera lo permite: con
    no-store ninguna se puede servir a otra persona.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def enviar(mensaje: Message) -> None:
            if mensaje["type"] == "http.response.start":
                cabeceras = list(mensaje.get("headers", []))
                if not any(nombre.lower() == b"cache-control" for nombre, _ in cabeceras):
                    cabeceras.append((b"cache-control", b"no-store"))
                    mensaje = {**mensaje, "headers": cabeceras}
            await send(mensaje)

        await self.app(scope, receive, enviar)
