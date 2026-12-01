"""Envío de correo.

CORREO_MODO=consola escribe el correo en el log (solo en local).
CORREO_MODO=resend lo envía con la API HTTPS de Resend: es lo que hay que usar en Railway, que
bloquea la salida por SMTP en los planes Free, Trial y Hobby.
CORREO_MODO=smtp lo envía por SMTP con cualquier proveedor (Brevo, Amazon SES, Postmark…).
Los tests sustituyen el envío con `capturar_correos()`.
"""

import logging
import re
import smtplib
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import make_msgid

import httpx

from app.core.config import Settings, get_settings

log = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"
_DIRECCION = re.compile(r"[^\s\"'<>()]+@[^\s\"'<>()]+")


@dataclass(frozen=True)
class Correo:
    para: str
    asunto: str
    texto: str
    html: str


class ErrorCorreo(Exception):
    """No se ha podido entregar el correo al servidor SMTP."""


_capturados: list[Correo] | None = None


def enviar(correo: Correo) -> None:
    if _capturados is not None:
        _capturados.append(correo)
        return

    ajustes = get_settings()
    if ajustes.correo_modo == "consola":
        if not ajustes.es_local:
            # Fuera de local nadie lee la consola, y el cuerpo lleva un enlace de acceso que no
            # debe acabar en los logs. Mejor un error visible (503) que un "enviado" falso.
            log.error("CORREO_MODO=consola fuera de local: configura CORREO_MODO=smtp")
            raise ErrorCorreo("CORREO_MODO=consola solo se permite con ENTORNO=local")
        log.info("✉ Correo para %s — %s\n%s", correo.para, correo.asunto, correo.texto)
        return

    if ajustes.correo_modo == "resend":
        _enviar_resend(correo, ajustes)
        return

    mensaje = EmailMessage()
    mensaje["From"] = ajustes.correo_remitente
    mensaje["To"] = correo.para
    mensaje["Subject"] = correo.asunto
    mensaje["Message-ID"] = make_msgid()
    mensaje.set_content(correo.texto)
    mensaje.add_alternative(correo.html, subtype="html")

    contexto = ssl.create_default_context()
    try:
        if ajustes.smtp_seguridad == "ssl":
            servidor = smtplib.SMTP_SSL(
                ajustes.smtp_host, ajustes.smtp_puerto, context=contexto, timeout=10
            )
        else:
            servidor = smtplib.SMTP(ajustes.smtp_host, ajustes.smtp_puerto, timeout=10)
        with servidor:
            if ajustes.smtp_seguridad == "starttls":
                servidor.starttls(context=contexto)
            if ajustes.smtp_usuario:
                servidor.login(ajustes.smtp_usuario, ajustes.smtp_password.get_secret_value())
            servidor.send_message(mensaje)
    except (OSError, smtplib.SMTPException) as e:
        # No se registra el destinatario: es un dato personal.
        log.error("Fallo al enviar correo por SMTP: %s", type(e).__name__)
        raise ErrorCorreo from e


def _enviar_resend(correo: Correo, ajustes: Settings, cliente: httpx.Client | None = None) -> None:
    """POST https://api.resend.com/emails. `cliente` solo se pasa en los tests."""
    clave = ajustes.resend_api_key.get_secret_value()
    if not clave:
        log.error("CORREO_MODO=resend sin RESEND_API_KEY")
        raise ErrorCorreo("Falta RESEND_API_KEY")
    try:
        with cliente or httpx.Client(timeout=10) as http:
            respuesta = http.post(
                RESEND_URL,
                headers={"Authorization": f"Bearer {clave}"},
                json={
                    "from": ajustes.correo_remitente,
                    "to": [correo.para],
                    "subject": correo.asunto,
                    "text": correo.texto,
                    "html": correo.html,
                },
            )
    except httpx.HTTPError as e:
        log.error("Fallo al conectar con Resend: %s", type(e).__name__)
        raise ErrorCorreo from e
    if respuesta.is_error:
        # Resend explica el motivo en el cuerpo (remitente sin verificar, clave no válida…).
        # Se tapan las direcciones que traiga: el destinatario es un dato personal.
        motivo = _DIRECCION.sub("<correo>", respuesta.text[:300])
        log.error("Resend rechazó el correo: HTTP %s %s", respuesta.status_code, motivo)
        raise ErrorCorreo(f"Resend respondió {respuesta.status_code}")


@contextmanager
def capturar_correos() -> Iterator[list[Correo]]:
    """Para tests: guarda los correos en una lista en vez de enviarlos."""
    global _capturados
    previo, _capturados = _capturados, []
    try:
        yield _capturados
    finally:
        _capturados = previo
