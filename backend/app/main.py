"""Punto de entrada de la API: uvicorn app.main:app"""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.core.config import get_settings
from app.core.errores import registrar_manejadores
from app.core.origen import ComprobarOrigen
from app.core.proxy import SinBarraFinal, SinCache


def configurar_registro() -> None:
    """Muestra los mensajes de la aplicación (loggers app.*) desde el nivel INFO.

    uvicorn solo configura sus propios loggers. Sin esto, los de la aplicación se quedaban en el
    nivel WARNING por defecto y no salía, por ejemplo, el correo de CORREO_MODO=consola con el
    enlace de acceso.
    """
    registro = logging.getLogger("app")
    if not registro.handlers:
        salida = logging.StreamHandler()
        salida.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
        registro.addHandler(salida)
    registro.setLevel(logging.INFO)


def crear_app() -> FastAPI:
    configurar_registro()
    ajustes = get_settings()
    app = FastAPI(title="ProyectoPadel API", version="0.1.0")
    # El último middleware añadido es el primero en ejecutarse: CORS responde antes los
    # preflight y después ComprobarOrigen filtra las peticiones que cambian datos.
    app.add_middleware(ComprobarOrigen, origenes_permitidos=ajustes.cors_origins)
    app.add_middleware(SinBarraFinal)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ajustes.cors_origins,
        allow_credentials=True,  # la sesión viaja en cookie
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SinCache)  # el más externo: también cubre preflight y errores
    registrar_manejadores(app)
    app.include_router(api_router)
    return app


app = crear_app()
