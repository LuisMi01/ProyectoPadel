# Imagen de la API para Railway (docs/DESPLIEGUE.md).
# Railway la usa sola si el servicio tiene «Root Directory» = backend: no hace falta railway.json.
#
#   docker build -t palaideal-api backend
#   docker run --rm -p 8000:8000 -e DATABASE_URL=… palaideal-api

FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

# Fuera de local por defecto: cookie Secure y CORREO_MODO=consola prohibido. Así, si se olvida
# la variable en Railway, la API no se comporta como en un portátil.
ENV ENTORNO=produccion

RUN useradd --create-home --uid 10001 api && mkdir /app && chown api /app
WORKDIR /app
USER api

# Primero solo las dependencias: esta capa se reutiliza mientras no cambie uv.lock.
COPY --chown=api pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY --chown=api . .
RUN uv sync --locked --no-dev

EXPOSE 8000

# 1. Migraciones (idempotente: si ya están aplicadas no hace nada; si fallan, no arranca y Railway
#    mantiene el despliegue anterior).
# 2. API en el puerto que da Railway ($PORT). --proxy-headers y --forwarded-allow-ips: la IP del
#    usuario llega en X-Forwarded-For desde el proxy; sin ellas, todas las peticiones parecerían
#    venir del proxy y el límite de enlaces por IP bloquearía a todo el mundo a la vez.
CMD ["sh", "-c", "python -m alembic upgrade head && exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
