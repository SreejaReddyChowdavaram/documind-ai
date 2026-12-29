# syntax=docker/dockerfile:1
# One image for the API, the worker and the migration job.
FROM ghcr.io/astral-sh/uv:0.9-python3.11-bookworm-slim AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /build
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates
COPY requirements.txt .
# "extra_ca" is an optional certificate for networks that inspect HTTPS. It is used only while building.
RUN --mount=type=cache,target=/root/.cache/uv --mount=type=secret,id=extra_ca \
    cat /etc/ssl/certs/ca-certificates.crt /run/secrets/extra_ca > /tmp/ca.pem 2>/dev/null; \
    export SSL_CERT_FILE=/tmp/ca.pem; \
    uv venv /venv && VIRTUAL_ENV=/venv uv pip install -r requirements.txt
# Bake the reranker in, so a container starts without downloading anything.
RUN SSL_CERT_FILE=/tmp/ca.pem /venv/bin/python -c "from fastembed.rerank.cross_encoder import TextCrossEncoder as T; T('Xenova/ms-marco-MiniLM-L-6-v2', cache_dir='/models')"

FROM python:3.11-slim-bookworm
# OpenCV, used by OCR, needs these two libraries.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --create-home app && install -d -o app -g app /data/storage
COPY --from=build /venv /venv
COPY --from=build --chown=app /models /models
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MODEL_CACHE_DIR=/models
WORKDIR /app
COPY alembic.ini ./
COPY migrations migrations
COPY app app
USER app
EXPOSE 8000
# The API is reachable only through the web server, which sets the real client address.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"]
