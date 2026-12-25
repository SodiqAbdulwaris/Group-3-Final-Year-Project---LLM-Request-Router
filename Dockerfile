# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.13.9 AS uv
FROM python:3.12-slim-bookworm AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /build
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_SYSTEM_CERTS=true
COPY pyproject.toml uv.lock ./

FROM build AS api-dependencies
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca; fi && \
    uv sync --locked --no-dev --no-install-project

FROM build AS ui-dependencies
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca; fi && \
    uv sync --locked --only-group ui --no-install-project

FROM node:24-slim AS ui-assets
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm \
    --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi && \
    npm ci
COPY frontend/src/ ./src/
RUN npm run build

FROM python:3.12-slim-bookworm AS runtime
WORKDIR /router
ENV PATH="/build/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER 10001:10001

FROM runtime AS ui
COPY --from=ui-dependencies --chown=10001:10001 /build/.venv /build/.venv
COPY --from=ui-assets --chown=10001:10001 /frontend/dist /router/frontend/dist
COPY --chown=10001:10001 frontend.py ./
COPY --chown=10001:10001 frontend/src/route-inspector.css ./frontend/src/
COPY --chown=10001:10001 .streamlit/ ./.streamlit/
ENV HOME=/tmp
EXPOSE 8501
CMD ["streamlit", "run", "frontend.py", "--server.address=0.0.0.0"]

FROM runtime AS api
COPY --from=api-dependencies --chown=10001:10001 /build/.venv /build/.venv
COPY --chown=10001:10001 routing_model.py ./
COPY --chown=10001:10001 app/ ./app/
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--no-access-log", "--timeout-graceful-shutdown", "130"]
