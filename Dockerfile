# syntax=docker/dockerfile:1
# ------------------------------------------------------------------------------
# Stage 1: Build Frontend Static Assets (React + Vite -> dist/)
# ------------------------------------------------------------------------------
FROM node:22-bookworm-slim AS builder

WORKDIR /app

COPY package.json package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi

COPY tsconfig.json vite.config.ts index.html ./
COPY src ./src
COPY public ./public

RUN npm run build

# ------------------------------------------------------------------------------
# Stage 2: Unified Python Production Runtime (FastAPI + Uvicorn + FFmpeg)
# ------------------------------------------------------------------------------
FROM python:3.11-slim AS runner

ENV DEBIAN_FRONTEND=noninteractive \
    TZ=UTC \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    ca-certificates \
    curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip setuptools wheel && \
    pip install --no-cache-dir -r requirements.txt

COPY --from=builder /app/dist ./dist
COPY *.py ./
COPY metadata.json db_schema.jpg COMPLIANCE_152FZ.md ./
COPY certs ./certs
COPY scripts ./scripts

RUN if [ -f certs/russian_trusted_root_ca.pem ]; then \
        cp certs/russian_trusted_root_ca.pem /usr/local/share/ca-certificates/russian_trusted_root_ca.crt && \
        update-ca-certificates; \
    fi

RUN mkdir -p /app/data /app/artifacts /app/temp_lectures /app/backups && \
    chmod -R 777 /app/data /app/artifacts /app/temp_lectures /app/backups

ENV PORT=3000 \
    DB_TYPE=postgres \
    DB_HOST=postgres \
    DB_PORT=5432 \
    DB_USER=postgres \
    DB_PASSWORD=postgres_password \
    DB_NAME=lecture_db

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:${PORT}/api/config || exit 1

CMD ["python", "app_server.py"]
