# Deployment Guide

Datalyze AI is deployed as a single free Docker web service on **Render** (`https://datalyze-w8g3.onrender.com`), backed by **Neon PostgreSQL**, private **Supabase Storage**, and **Groq Cloud**.

## Container Architecture

- **Stage 1 (`node:22-alpine`):** Installs frontend dependencies with `npm ci` and builds `frontend/dist`.
- **Stage 2 (`python:3.12-slim`):** Installs WeasyPrint system libraries (`libcairo2`, `libpango-1.0-0`, `libpangoft2-1.0-0`, `libharfbuzz0b`, `libgdk-pixbuf-2.0-0`, `libffi-dev`, `shared-mime-info`, fonts), installs `backend/requirements.txt`, copies backend code and read-only sample templates (`backend/storage/templates/`), and copies `frontend/dist`.
- **Single origin:** FastAPI serves `/api/v1/*`, WebSockets (`/api/v1/ws/...`), `/assets/*`, and SPA fallback routes (`index.html`) from one URL.
- **Startup command:** Runs non-destructive `alembic upgrade head` (revisions `0001–0005`), then starts one non-reloading Uvicorn worker bound to `0.0.0.0:${PORT:-10000}` as non-root `appuser`.
- **Health checks:** `GET /api/v1/health/live` is the lightweight Render liveness probe (no external calls); `GET /api/v1/health` checks database, storage, and cached Groq status.

## Required Environment Variables

Set all secrets in the Render Dashboard (`sync: false` in `render.yaml`). Never commit `.env` or `.env.production`.

| Variable | Production Value | Purpose |
| --- | --- | --- |
| `ENV` | `production` | Rejects SQLite, `sslmode=disable`, and local storage |
| `DATABASE_URL` | *(Neon PostgreSQL URL)* | Normalized to `postgresql+asyncpg://` with TLS 1.3 verification |
| `SECRET_KEY` | *(32+ char random hex)* | `HS256` JWT signing (`python -c "import secrets; print(secrets.token_hex(32))"`) |
| `ALLOWED_ORIGINS` | `https://datalyze-w8g3.onrender.com` | Comma-separated exact origin(s) for CORS and WebSockets |
| `STORAGE_BACKEND` | `supabase` | Required in production; no silent fallback to local disk |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` | HTTPS required in production |
| `SUPABASE_SECRET_KEY` | *(Supabase `sb_secret_...` key)* | Server-side only, sent exclusively via `apikey` header |
| `SUPABASE_STORAGE_BUCKET` | `datalyze-files` | Bucket must remain **private** (`public = false`) |
| `GROQ_API_KEY` | *(Groq API key)* | Optional; core ingestion, analytics, and ML work without it |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Active Groq model for conversational analyst and insights |
| `SMTP_ENABLED` | `false` | Disables outbound SMTP on Render Free (ports 25/465/587 blocked) |
| `MAX_UPLOAD_SIZE_MB` | `25` | Matches the Supabase bucket size limit |
| `MAX_WORKSPACE_STORAGE_MB` | `50` | Per-workspace quota (datasets, cleaned copies, clones, reports) |
| `MAX_GLOBAL_STORAGE_MB` | `800` | Application-wide cap safely below Supabase Free's 1 GB quota |
| `MAX_CONCURRENT_HEAVY_TASKS` | `1` | Bounds concurrent analytics/ML work inside 512 MB RAM |
| `MAX_ANALYTICS_ROWS` | `100000` | Prevents oversized DataFrames from exhausting memory |
| `SILHOUETTE_MAX_SAMPLES` | `1000` | Bounds `O(n²)` silhouette distance matrix allocation |

## Manual Redeploy Steps

1. Confirm `git status` excludes `.env`, `.env.production`, `*.db`, `backend/storage/workspaces/`, and `backend/storage/logs/`.
2. Connect the repository to Render using `render.yaml` (`runtime: docker`, `plan: free`, `autoDeploy: false`).
3. Configure all `sync: false` variables in Render's Environment tab and trigger a manual deploy.
4. Verify build logs show `npm run build` and `pip install -r requirements.txt` succeeded, and startup logs show `alembic upgrade head` finished cleanly.

## Status & Remaining Live Checks

- **Verified:** Linux Docker image build, Neon PostgreSQL migrations (`0001–0005`), FastAPI production startup, and `GET /api/v1/health/live` returning HTTP `200`.
- **Still to verify end-to-end on Render:** `/api/v1/health` (DB/Supabase/Groq), SPA refresh across client routes, `wss://` WebSocket handshake, live upload/clean/analytics/AI Analyst flows, native Linux WeasyPrint PDF output, memory headroom under 512 MB, and cleanup of temporary test data.

## Free-Tier Notes

- **Render Free:** 512 MB RAM, idle spin-down with cold-start delays of **50+ seconds**, shared monthly free instance hours.
- **Neon Free:** Direct connection with small SQLAlchemy pool (`pool_size=3`, `max_overflow=2`, `pool_recycle=300s`).
- **Supabase Free:** 1 GB total storage protected by exact `datasets.file_size` + `reports.file_size` quota checks (with `asyncio.Lock` and PostgreSQL advisory lock). Failed remote deletions are recorded durably in `pending_storage_cleanups` for idempotent retry.
- **Local Gmail SMTP:** Supported locally with `SMTP_ENABLED=true`, `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=465` (`SMTP_SSL`) or `587` (`STARTTLS`), and a Google **App Password**; disabled on Render Free (`SMTP_ENABLED=false`).
