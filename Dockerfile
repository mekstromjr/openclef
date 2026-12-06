# syntax=docker/dockerfile:1.7

# --- Stage 1: build the SvelteKit frontend ---
FROM node:20.18-alpine AS frontend-build
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- Stage 2: python runtime ---
FROM python:3.12.7-slim-bookworm AS runtime

# uv copied from official slim image — avoids pip-bootstrap cost.
COPY --from=ghcr.io/astral-sh/uv:0.5.13 /uv /uvx /bin/

# libpq5 covers asyncpg's runtime symbol resolution; curl is for HEALTHCHECK.
# The worker's backups run pg_dump, which must be at least the server's
# major version: Debian's own client is older, so it comes from the
# PostgreSQL project's repository (openclef#45). Raise PG_CLIENT_MAJOR
# along with the database server.
ARG PG_CLIENT_MAJOR=16
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 curl ca-certificates gnupg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
       | gpg --dearmor -o /usr/share/keyrings/postgresql.gpg \
    && echo "deb [signed-by=/usr/share/keyrings/postgresql.gpg] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" \
       > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends "postgresql-client-${PG_CLIENT_MAJOR}" \
    && apt-get purge -y gnupg && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/pyproject.toml backend/alembic.ini ./
COPY backend/src ./src

RUN uv pip install --system --no-cache .

# Frontend build artifacts → /app/static; FastAPI serves them via
# StaticFiles + SPA-fallback handler in main.py.
COPY --from=frontend-build /src/build /app/static

COPY backend/scripts/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && mkdir -p /app/data

ENV OPENCLEF_STATIC_DIR=/app/static \
    OPENCLEF_DATA_DIR=/app/data \
    PYTHONUNBUFFERED=1

# Reported by /api/v1/version. Declared last so a new value only rebuilds
# this layer. CI passes the tag, or the short SHA for untagged builds.
ARG OPENCLEF_VERSION=dev
ENV OPENCLEF_VERSION=${OPENCLEF_VERSION}

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD curl -fsS http://localhost:8000/health || exit 1

ENTRYPOINT ["/entrypoint.sh"]
