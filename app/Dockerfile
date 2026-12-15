# Stage 1: Build React + TypeScript frontend
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python + poppler-utils + on-demand Chromium/noVNC runtime (ARM64 / Raspberry Pi & x86_64)
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Warsaw

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
      poppler-utils \
      tzdata \
      curl \
      chromium \
      xvfb \
      x11vnc \
      novnc \
      websockify \
      fonts-liberation \
      fonts-dejavu-core && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend
RUN pip install --no-cache-dir \
    fastapi \
    "uvicorn[standard]" \
    python-multipart \
    httpx \
    pydantic \
    playwright

COPY backend/ ./
COPY --from=frontend-builder /build/frontend/dist /app/frontend/dist

RUN mkdir -p /data/files/paragony

ENV BUDGET_DB_PATH=/data/budget.db \
    BUDGET_DATA_DIR=/data/files \
    AUTO_SYNC_ENABLED=true \
    AUTO_SYNC_HOUR=7 \
    BIEDRONKA_KEEPALIVE_MINUTES=25 \
    REMOTE_VNC_ENABLED=true \
    REMOTE_VNC_PORT=6080

EXPOSE 8000 6080

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/connectors/status || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
