# Multi-stage production build for Datalyze AI (single free Render web service)
# Stage 1: Build compiled React + Vite frontend (Node 22 LTS)
FROM node:22-alpine AS frontend-builder

WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# Stage 2: Python 3.12 runtime serving FastAPI + compiled SPA assets
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1 \
    PORT=10000 \
    FRONTEND_DIST_DIR=/app/frontend/dist

# System dependencies required for WeasyPrint native PDF generation and fonts
RUN apt-get update && apt-get install -y --no-install-recommends \
    libcairo2 \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libharfbuzz0b \
    libgdk-pixbuf-2.0-0 \
    libffi-dev \
    shared-mime-info \
    fonts-liberation \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend source and bundled read-only sample templates (secrets/DBs excluded via .dockerignore)
COPY backend/ ./

# Copy compiled frontend static assets from Stage 1
COPY --from=frontend-builder /build/frontend/dist /app/frontend/dist

# Run as non-root user
RUN useradd --create-home --shell /bin/sh appuser \
    && mkdir -p /app/backend/storage/logs \
    && chown -R appuser:appuser /app/backend /app/frontend

USER appuser

EXPOSE 10000

# Run non-destructive Alembic migrations before starting single-worker Uvicorn (no --reload)
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]
