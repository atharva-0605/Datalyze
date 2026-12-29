# Datalyze AI — Render Deployment Guide

This guide covers deploying **Datalyze AI** as a **single free Docker web service** on Render using **Neon PostgreSQL**, private **Supabase Storage**, and **Groq Cloud**.

## Architecture

- **Single Container (`Dockerfile`):**
  1. Stage 1 (`node:22-alpine`): installs `frontend/` dependencies with `npm ci` and builds compiled assets to `frontend/dist`.
  2. Stage 2 (`python:3.12-slim`): installs Linux system libraries for WeasyPrint PDF generation, installs `backend/requirements.txt`, copies backend code + bundled read-only sample templates (`backend/storage/templates/`), and copies `frontend/dist`.
- **Single Origin:** FastAPI serves `/api/v1/*`, WebSockets (`/api/v1/ws/...`), `/assets/*`, and SPA fallback routes (`index.html`) from the same Render URL.
- **Startup Command:** Runs `alembic upgrade head` (non-destructive, including `0005_phase_6_1_6_storage_and_cleanup`) and then starts a single Uvicorn worker bound to `0.0.0.0:${PORT}` with no `--reload`.
- **Health Check:** `GET /api/v1/health/live` (lightweight liveness probe; does not wake Groq or external storage). Full readiness probe remains `GET /api/v1/health`.

## Required Render Environment Variables

Configure all `sync: false` secrets in the Render Dashboard (**never** commit secrets to Git or `render.yaml`):

| Variable | Example / Production Value | Notes |
| --- | --- | --- |
| `ENV` | `production` | Rejects SQLite, `sslmode=disable`, and local storage |
| `DATABASE_URL` | *(Neon PostgreSQL URL)* | Normalized to `postgresql+asyncpg://` with verified TLS 1.3 |
| `SECRET_KEY` | *(32+ char random hex)* | Generate via `python -c "import secrets; print(secrets.token_hex(32))"` |
| `ALLOWED_ORIGINS` | `https://your-service.onrender.com` | Comma-separated exact HTTPS origin(s) for CORS/WebSocket |
| `STORAGE_BACKEND` | `supabase` | Required in production; no silent fallback to local disk |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` | Must use HTTPS in production |
| `SUPABASE_SECRET_KEY` | *(Supabase `sb_secret_...` key)* | Server-side only; sent exclusively via `apikey` header |
| `SUPABASE_STORAGE_BUCKET` | `datalyze-files` | Bucket must remain **private** (`public = false`) |
| `GROQ_API_KEY` | *(Groq API key)* | Optional; core analytics work without it |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Configurable active Groq model |
| `SMTP_ENABLED` | `false` | Disables outbound SMTP on Render Free (ports 25/465/587 blocked) |
| `MAX_UPLOAD_SIZE_MB` | `25` | Matches Supabase `datalyze-files` 25 MiB limit |
| `MAX_WORKSPACE_STORAGE_MB` | `50` | Conservative per-workspace cap (datasets, cleaned copies, clones, reports) |
| `MAX_GLOBAL_STORAGE_MB` | `800` | Global cap safely below Supabase Free's 1 GB quota |
| `MAX_CONCURRENT_HEAVY_TASKS` | `1` | Keeps peak RSS safely under Render's 512 MB limit |
| `MAX_ANALYTICS_ROWS` | `100000` | Prevents oversized DataFrames from exhausting container RAM |
| `SILHOUETTE_MAX_SAMPLES` | `1000` | Bounds `O(n²)` silhouette distance matrix allocation |

## Manual Deployment Steps

1. Push the finalized repository (verify `git status` excludes `.env`, `.env.production`, `*.db`, `backend/storage/workspaces/`, `backend/storage/logs/`).
2. In Render Dashboard: **New → Blueprint** (or **New → Web Service → Docker**) targeting this repository and `render.yaml`.
3. Supply all `sync: false` environment variables in Render's Environment tab.
4. Deploy manually (`autoDeploy: false` is set in `render.yaml`).
5. Confirm build logs show `npm run build` and `pip install -r requirements.txt` succeeded, and startup logs show `alembic upgrade head` completed cleanly.

## Post-Deploy Verification Checklist (Must Be Verified on Render Linux)

Because Docker is not installed on the local Windows workstation, verify these items directly after the first Render deploy:

- [ ] `GET /api/v1/health/live` returns `200 {"status": "online"}`.
- [ ] `GET /api/v1/health` returns `database: healthy`, `storage: healthy`, `storage_backend: supabase`, and accurate `ai_engine` status.
- [ ] SPA navigation and browser hard refresh on `/dashboard`, `/upload`, `/insights`, and `/settings` load cleanly without `404`.
- [ ] Register a temporary test account, verify WebSocket connection on the collaborative canvas uses `wss://`, upload a CSV, clean it, run analytics and AI Analyst.
- [ ] Generate a report (`POST /api/v1/reports/generate`) and verify **native PDF** output (`X-Report-Format: PDF`) via WeasyPrint on Linux.
- [ ] Check Integrations page shows **Email Disabled on Host** with no failed SMTP TCP timeouts.
- [ ] Monitor Render **Metrics → Memory** under clustering/forecasting/report generation to confirm peak RSS stays safely below **512 MB**.
- [ ] Delete the temporary test workspace and account after verification (confirm Supabase objects removed).

## Free-Tier Limits & Notes

- **Render Free:** 512 MB RAM, spins down after idle, shares monthly free instance hours across any other free Render services on your account; cold starts take ~30–60 seconds.
- **Neon Free:** Connection pooling disabled on `neondb`; small SQLAlchemy pool (`pool_size=3`, `max_overflow=2`, `pool_recycle=300s`).
- **Supabase Free:** 1 GB total storage; protected by `MAX_UPLOAD_SIZE_MB=25`, `MAX_WORKSPACE_STORAGE_MB=50`, and `MAX_GLOBAL_STORAGE_MB=800` using **exact recorded byte sizes** across `datasets.file_size` and `reports.file_size` (with `asyncio.Lock` + PostgreSQL advisory lock for concurrent uploads). Any failed remote deletion is recorded durably in PostgreSQL (`pending_storage_cleanups`, sanitized, zero credentials) for safe idempotent retry via `retry_pending_cleanups_db()`.
- **Email Digests:** Disabled on Render Free (`SMTP_ENABLED=false`) because outbound SMTP ports are restricted. Local Gmail SMTP development remains fully supported when `SMTP_ENABLED=true`.
