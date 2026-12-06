# Sprint Lab: the web app and its API in one image (ADR 0011).
#   docker compose up        → http://localhost:8000
# Videos and analyses live in the `data` volume; RTMPose weights are downloaded on first use
# into the `models` volume.

# --- 1. Web app (static files) ---------------------------------------------------------------
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
# Vite copies web/public with the host's modes (see the chmod in stage 2).
RUN npm run build && chmod -R a+rX dist

# --- 2. Python app ------------------------------------------------------------------------------
FROM python:3.13-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv
# OpenCV (drawing, image ops) needs these shared libraries even headless.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --extra api --no-install-project
COPY src/ src/
COPY norms/ norms/
COPY cues/ cues/
COPY artifacts/ artifacts/
# COPY keeps the host's modes: a checkout made with umask 027 would leave the code unreadable to
# the non-root app user (ModuleNotFoundError at start-up).
RUN chmod -R a+rX src norms cues artifacts \
 && uv sync --locked --no-dev --extra api
COPY --from=web /web/dist web/dist

ENV PATH="/app/.venv/bin:$PATH" \
    SPRINTLAB_APP_DATA=/data \
    SPRINTLAB_ELITE_DIR=/data/elite \
    SPRINTLAB_ELITE_LIBRARY=0 \
    SPRINTLAB_CACHE=/models \
    SPRINTLAB_WEB_DIST=/app/web/dist
# Before VOLUME: the volumes are created from these folders, owned by the app user.
RUN useradd --create-home sprintlab && mkdir -p /data /models && chown sprintlab /data /models
VOLUME ["/data", "/models"]
EXPOSE 8000
USER sprintlab
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["sprintlab", "serve", "--host", "0.0.0.0", "--port", "8000"]
