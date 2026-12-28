# syntax=docker/dockerfile:1
FROM node:24-alpine AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM alpine:3.22 AS model
RUN apk add --no-cache curl
COPY scripts/fetch_model.sh /fetch_model.sh
RUN /fetch_model.sh /model

FROM python:3.12-slim-bookworm AS app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 MALLOC_ARENA_MAX=2 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --only-binary :all: -r requirements.txt \
    && python -m compileall -q /usr/local/lib/python3.12/site-packages \
    && useradd --system --uid 10001 --no-create-home --home-dir /tmp claimgraph
COPY --from=model /model /app/models/bge-small-en-v1.5
COPY demo_corpus /app/demo_corpus
COPY LICENSE THIRD_PARTY_NOTICES.md /app/
COPY backend/ ./
COPY --from=frontend /src/dist /app/frontend/dist
USER 10001
ENV PREFECT_HOME=/tmp/prefect PREFECT_SERVER_ANALYTICS_ENABLED=false DO_NOT_TRACK=1 \
    PREFECT_LOGGING_LEVEL=WARNING PREFECT_SERVER_EPHEMERAL_STARTUP_TIMEOUT_SECONDS=120
EXPOSE 8080
CMD ["uvicorn", "claimgraph.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", \
     "--no-access-log", "--no-server-header", "--timeout-graceful-shutdown", "10"]
