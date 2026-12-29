# Datalyze AI — Setup Guide

## Prerequisites

- **Python:** `3.12+` (verified on Python `3.12.0`)
- **Node.js:** `18+` (verified on Node `v24.13.0`) and `npm`
- **Git:** For cloning the repository
- **Optional System Libraries:** GTK / Pango runtime for native PDF generation via `WeasyPrint` (without GTK on Windows, Datalyze automatically exports clearly labelled HTML reports instead).

## 1. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> **Note:** On macOS/Linux, activate with `source .venv/bin/activate`. All active runtime libraries—including `scikit-learn`, `numpy`, and `anyio`—are declared in `backend/requirements.txt`.

## 2. Environment Configuration

Copy the sanitized example template to create your local `backend/.env`:

```powershell
copy .env.example .env
```

Fill in placeholders with your own values (never commit `backend/.env`):

```env
# Required — generate a strong random secret (at least 32 chars)
SECRET_KEY=<generate-strong-random-hex-secret>
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60

# Allowed frontend origins (comma-separated)
ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173

# Database (SQLite verified locally; postgres:// / postgresql:// auto-normalized to asyncpg)
DATABASE_URL=sqlite+aiosqlite:///./datalyze.db

# Storage & upload limit
STORAGE_DIR=./storage
MAX_UPLOAD_SIZE_MB=50

# Optional Groq Cloud AI (conversational AI Analyst & narrative insights)
GROQ_API_KEY=<your-groq-api-key>
GROQ_MODEL=openai/gpt-oss-20b

# Optional Gmail SMTP (manual email digest delivery)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=465
SMTP_USER=<your-email@gmail.com>
SMTP_PASSWORD=<your-gmail-app-password>
```

Generate a strong `SECRET_KEY` with Python:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

### Groq Cloud API Setup (Optional)
1. Create an API key in the Groq Console and set `GROQ_API_KEY` in `backend/.env`.
2. Keep `GROQ_MODEL=openai/gpt-oss-20b` (or set another active tool/JSON-capable Groq model available on your account).
3. Core ingestion, cleaning, dashboards, forecasting, clustering, drift monitoring, and reports work **without** `GROQ_API_KEY`.

### Gmail SMTP Setup (Optional)
1. Enable 2-Step Verification on your Google account.
2. Create an **App Password** (do **not** use your regular Gmail password).
3. Set `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=465` (`SMTP_SSL`) or `587` (`STARTTLS`), `SMTP_USER`, and `SMTP_PASSWORD`.
4. After starting the app, configure the recipient in **Integrations** and click **Test SMTP Login**.

## 3. Database Migrations

Run non-destructive Alembic migrations from `backend/`:

```powershell
alembic upgrade head
```

> Do **not** run the retired `backend/run_migration.py` script; it intentionally exits with an error to protect existing data.

## 4. Start the Backend Server

From `backend/`:

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify health: `http://127.0.0.1:8000/api/v1/health`  
Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

## 5. Frontend Setup & Startup

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite (typically `http://localhost:3000` or `http://localhost:5173`). Vite proxies `/api` requests (including WebSockets with `ws: true`) to the backend.

## 6. Production Build Check

```powershell
cd frontend
npx tsc --noEmit
npm run build
```

When `frontend/dist/index.html` exists (or `FRONTEND_DIST_DIR` points to it), FastAPI serves the compiled React SPA and `/assets/*` directly from the same origin as `/api/v1/*` and WebSockets. For full cloud deployment instructions (Render Free + Neon PostgreSQL + private Supabase Storage), see [DEPLOYMENT_GUIDE.md](./DEPLOYMENT_GUIDE.md).

## Troubleshooting

- **`SECRET_KEY` startup failure:** Ensure `backend/.env` exists and `SECRET_KEY` is not empty or a weak placeholder.
- **Database startup failure:** Check `DATABASE_URL` syntax. Silent fallback to SQLite is disabled so misconfigurations fail visibly.
- **Groq shows degraded/offline:** Confirm `GROQ_API_KEY` is valid and `GROQ_MODEL` is active on your account. Deterministic analytics remain unaffected.
- **SMTP login fails (`SMTPServerDisconnected` or auth error):** Confirm you used a Gmail **App Password**, port `465` (`SMTP_SSL`) or `587` (`STARTTLS`), and outbound access to `smtp.gmail.com`.
- **PDF reports export as `.html`:** `WeasyPrint` GTK libraries are missing on the host OS; HTML fallback reports open cleanly in any browser and can be printed to PDF.
- **Port already in use:** Stop previous `uvicorn` or `vite` processes or pick an alternate `--port`.
