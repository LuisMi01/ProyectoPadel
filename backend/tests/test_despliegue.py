"""Lo que necesita la API para funcionar en Railway detrás del proxy de Vercel (docs/DESPLIEGUE.md).

Ninguno de estos tests necesita PostgreSQL.
"""

import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core import correo
from app.core.config import Settings
from app.main import app


@pytest.mark.parametrize(
    ("dada", "esperada"),
    [
        # Formato de Railway (y de casi todos los proveedores).
        (
            "postgresql://u:p@postgres.railway.internal:5432/railway",
            "postgresql+psycopg://u:p@postgres.railway.internal:5432/railway",
        ),
        ("postgres://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),
        # Ya con driver: no se toca.
        ("postgresql+psycopg://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),
    ],
)
def test_database_url_usa_siempre_psycopg(dada, esperada):
    assert Settings(_env_file=None, database_url=dada).database_url == esperada


# --- Correo con la API de Resend ---------------------------------------------------------

CORREO = correo.Correo(para="ana@example.com", asunto="Tu enlace", texto="Hola", html="<p>Hola</p>")


def ajustes_resend(**cambios) -> Settings:
    datos = {
        "correo_modo": "resend",
        "resend_api_key": "re_prueba",
        "correo_remitente": "palaideal <hola@palaideal.es>",
    }
    return Settings(_env_file=None, **{**datos, **cambios})


def cliente_falso(respuesta: httpx.Response, peticiones: list[httpx.Request]) -> httpx.Client:
    def responder(peticion: httpx.Request) -> httpx.Response:
        peticiones.append(peticion)
        return respuesta

    return httpx.Client(transport=httpx.MockTransport(responder))


def test_resend_envia_el_correo():
    peticiones: list[httpx.Request] = []
    cliente = cliente_falso(httpx.Response(200, json={"id": "abc"}), peticiones)

    correo._enviar_resend(CORREO, ajustes_resend(), cliente)

    (peticion,) = peticiones
    assert str(peticion.url) == correo.RESEND_URL
    assert peticion.headers["authorization"] == "Bearer re_prueba"
    assert json.loads(peticion.content) == {
        "from": "palaideal <hola@palaideal.es>",
        "to": ["ana@example.com"],
        "subject": "Tu enlace",
        "text": "Hola",
        "html": "<p>Hola</p>",
    }


def test_resend_rechaza_el_correo_sin_dejar_direcciones_en_el_log(caplog, monkeypatch):
    # Las migraciones de conftest (logging.config.fileConfig de Alembic) desactivan los loggers
    # que ya existían; aquí hace falta leer el de correo.
    monkeypatch.setattr(correo.log, "disabled", False)
    cuerpo = {"message": "You can only send testing emails to your own email address (yo@mio.es)"}
    cliente = cliente_falso(httpx.Response(403, json=cuerpo), [])

    with caplog.at_level(logging.ERROR), pytest.raises(correo.ErrorCorreo):
        correo._enviar_resend(CORREO, ajustes_resend(), cliente)

    assert "403" in caplog.text and "testing emails" in caplog.text
    assert "@" not in caplog.text


def test_resend_sin_conexion():
    def sin_red(_peticion):
        raise httpx.ConnectError("sin red")

    cliente = httpx.Client(transport=httpx.MockTransport(sin_red))
    with pytest.raises(correo.ErrorCorreo):
        correo._enviar_resend(CORREO, ajustes_resend(), cliente)


def test_resend_sin_clave():
    with pytest.raises(correo.ErrorCorreo):
        correo._enviar_resend(CORREO, ajustes_resend(resend_api_key=""), cliente_falso(None, []))


def test_correo_modo_resend_usa_resend(monkeypatch):
    enviados = []
    monkeypatch.setattr(correo, "get_settings", lambda: ajustes_resend(entorno="produccion"))
    monkeypatch.setattr(correo, "_enviar_resend", lambda c, _ajustes: enviados.append(c))

    correo.enviar(CORREO)

    assert enviados == [CORREO]


# --- Detrás del proxy --------------------------------------------------------------------


def test_la_barra_final_no_redirige_fuera_del_proxy():
    """Vercel publica la web con barra final: /api/perfil puede llegar como /perfil/."""
    cliente = TestClient(app, follow_redirects=False)
    for ruta in ("/perfil", "/perfil/"):
        r = cliente.get(ruta)
        assert r.status_code == 401, (ruta, r.status_code, r.headers.get("location"))


def test_los_mensajes_de_la_aplicacion_se_ven():
    """uvicorn no configura los loggers de la app: sin esto no salía el enlace en modo consola."""
    # Nivel efectivo y no isEnabledFor: las migraciones de conftest desactivan los loggers.
    assert logging.getLogger("app.core.correo").getEffectiveLevel() <= logging.INFO
    assert logging.getLogger("app").handlers


def test_las_respuestas_no_se_cachean():
    r = TestClient(app).get("/perfil")
    assert r.headers["cache-control"] == "no-store"
