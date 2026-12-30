# Datalyze AI

Domain-independent data analytics platform combining automated quality profiling, non-destructive cleaning, machine learning, drift monitoring, and grounded conversational AI.

[![Python 3.12](https://img.shields.io/badge/Python-3.12-059669?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-0D9488?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 18](https://img.shields.io/badge/React-18-10B981?style=flat-square&logo=react&logoColor=white)](https://react.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-047857?style=flat-square&logo=postgresql&logoColor=white)](https://neon.tech/)

**[Live Demo](https://datalyze-w8g3.onrender.com)** *(Render free tier — inactive services may take 50+ seconds to wake on visit.)*

## Overview

Raw spreadsheets and CSV exports rarely arrive clean enough for reliable analysis, while general-purpose AI tools can hallucinate numbers when asked to summarize tabular data directly. **Datalyze AI** is a portfolio full-stack and AI/ML project built with React, FastAPI, Neon PostgreSQL, private Supabase Storage, and Groq Cloud. Every metric, chart series, forecast, cluster summary, and drift test is computed deterministically in Python; Groq handles natural-language intent interpretation and grounded explanations only.

## Key Features

- **Data Ingestion & Quality Profiling:** Uploads `.csv`, `.xlsx`, `.xls`, and `.json` files with content validation, encoding/delimiter detection, multi-sheet Excel selection, schema inference, and a weighted Data Quality Score (`45%` completeness, `25%` uniqueness, `30%` type consistency).
- **Non-Destructive Cleaning:** Creates a separate cleaned copy with before-and-after diffs while preserving original uploads immutably; outliers and negative values are flagged rather than silently deleted.
- **Interactive Dashboards & Widgets:** Schema-driven KPIs, Recharts charts, cross-filtering, grouped aggregations, correlations, and database-persisted custom widgets.
- **Forecasting & Clustering:** Chronological time-series forecasting vs. a naive baseline (`MAE`, `RMSE`, conditional `MAPE`, what-if slider) plus scaled K-Means clustering with sampled silhouette score and 2D PCA projection.
- **Data Drift Monitor:** Compares baseline and current datasets using two-sample KS tests (numeric) and Chi-square / TVD (categorical), flagging `DRIFTED`, `WARNING`, `STABLE`, and `Partially Comparable` schemas.
- **Grounded AI Analyst:** Answers plain-English questions via Groq (`openai/gpt-oss-20b`) through a strict backend operation allowlist with zero arbitrary SQL or Python execution, plus deterministic fallbacks when AI is offline.
- **Reports & Offline Exports:** Exports PDF (`WeasyPrint` with labelled HTML fallback), formula-safe Excel, PowerPoint decks, self-contained offline interactive HTML dashboards, and manual Gmail SMTP digests (local dev).
- **Workspace Isolation & Security:** `HS256` JWT auth, 4-role RBAC (`Owner`, `Admin`, `Analyst`, `Viewer`), single-use expiring invitations, `30s` WebSocket tickets, traversal-safe storage keys, and strict `workspace_id` isolation.

## Screenshots

| Landing Page | Analytics Dashboard |
| :---: | :---: |
| ![Datalyze AI landing page](docs/screenshots/01_landing_page.png) | ![Datalyze AI analytics dashboard](docs/screenshots/02_dashboard.png) |

| Data Upload & Quality | Advanced Analytics |
| :---: | :---: |
| ![Datalyze AI data upload and quality view](docs/screenshots/03_data_upload.png) | ![Datalyze AI advanced analytics view](docs/screenshots/04_advanced_analytics.png) |

| AI Analyst | Drift Monitor |
| :---: | :---: |
| ![Datalyze AI analyst view](docs/screenshots/05_ai_analyst.png) | ![Datalyze AI drift monitor view](docs/screenshots/06_drift_monitor.png) |

| Insights & Reports |
| :---: |
| ![Datalyze AI insights and reports view](docs/screenshots/07_insights_reports.png) |

*Screenshots were captured at `1440×900` inside an isolated demo workspace using non-sensitive sample telemetry data.*

## Architecture

![Datalyze AI system architecture diagram](docs/architecture/system_architecture.png)

Interactive diagram: [docs/architecture/architecture.html](docs/architecture/architecture.html)

## Tech Stack

- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Recharts, Axios, Lucide React
- **Backend & Hosting:** Python 3.12, FastAPI, Uvicorn, Pydantic v2, single Render Docker service (Node.js 22 frontend build + Python runtime)
- **Data & ML:** Pandas, NumPy, SciPy, scikit-learn (`KMeans`, `StandardScaler`, `PCA`, `silhouette_score`)
- **AI, DB & Storage:** Groq Cloud (`openai/gpt-oss-20b`), Neon PostgreSQL (`asyncpg`, SQLAlchemy 2.0, Alembic `0001–0005`), private Supabase Storage (`local` filesystem + SQLite for dev)
- **Exports & Auth:** WeasyPrint, `openpyxl`, `python-pptx`, Matplotlib, offline HTML, `python-jose` JWT, `passlib`/`bcrypt`, WebSockets

## Testing & Deployment

- **Earlier full regression run** (prior to final deployment corrections): `72` backend tests passed (`0` failed; `71` upstream `python-jose` deprecation warnings).
- **Final deployment correction checks:** `7/7` focused tests passed (`test_phase_6_1_6_deploy.py`), covering exact storage quotas, durable `pending_storage_cleanups`, Alembic `0005`, `SMTP_ENABLED=false`, and SPA routing.
- **Live Render & cloud checks:** Linux Docker build passed, Neon PostgreSQL migrations (`0001–0005`) passed, FastAPI production startup succeeded, and `GET /api/v1/health/live` returned HTTP `200`. Full end-to-end testing of every workflow on the live hosted instance has not been completed yet.

## Local Setup

**Prerequisites:** Python `3.12+` and Node.js `20+` (GTK/Pango optional for native PDF rendering on Windows; HTML fallback is automatic).

```bash
git clone https://github.com/atharva-0605/Datalyze.git
cd Datalyze

# Backend (Windows PowerShell: .\.venv\Scripts\Activate.ps1 and copy .env.example .env)
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Generate and set SECRET_KEY: python -c "import secrets; print(secrets.token_hex(32))"
# Optional: set GROQ_API_KEY and Gmail SMTP_* values (keep ENV=development locally)
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Frontend (second terminal)
cd ../frontend
npm install
npm run dev
```

Open the URL printed by Vite (typically `http://localhost:3000`); `/api` and WebSockets proxy automatically to `:8000`. Interactive API docs run at `http://127.0.0.1:8000/docs`.

## Production Limitations

- Free-tier Render hosting sleeps after inactivity; cold starts can take **50 seconds or more**.
- Production limits: **25 MB** max file upload, **50 MB** per-workspace storage quota, **800 MB** application-wide storage cap, and single-worker execution.
- Outbound SMTP email digests are intentionally disabled on Render Free (`SMTP_ENABLED=false`); Gmail SMTP works locally.
- Portfolio project only — not certified for regulated compliance, and full live end-to-end verification is still pending.

## Documentation

- [Deployment Guide](docs/deployment.md) — Render, Neon, Supabase, env vars, and verification checklist
- [Evaluation & Testing](docs/evaluation.md) — Test suite, verified results, ML methodology, and limitations
- [Technical Details](docs/technical_details.md) — Ingestion, quality formula, AI grounding, schema, and security

## Author

**Atharva Pawar** — AI & Data Science Undergraduate · [GitHub](https://github.com/atharva-0605)
