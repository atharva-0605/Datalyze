<div align="center">

# Datalyze AI

*Intelligent Data Analytics, Automated Data Quality & Grounded AI Insights.*

![Python](https://img.shields.io/badge/Python-3.12-059669?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.111-0D9488?style=for-the-badge&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-10B981?style=for-the-badge&logo=react&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5.2-047857?style=for-the-badge&logo=typescript&logoColor=white)
![ML](https://img.shields.io/badge/ML-scikit--learn%20%E2%80%A2%20SciPy-059669?style=for-the-badge&logo=scikitlearn&logoColor=white)
![Groq](https://img.shields.io/badge/AI-Groq%20GPT--OSS%2020B-0D9488?style=for-the-badge)
![Tests](https://img.shields.io/badge/Tests-72%20Passed%20%E2%80%A2%207%2F7%20Deploy-10B981?style=for-the-badge)

[![Live Demo](https://img.shields.io/badge/Live%20Demo-datalyze--w8g3.onrender.com-059669?style=for-the-badge&logo=render&logoColor=white)](https://datalyze-w8g3.onrender.com)

**[Live Demo](https://datalyze-w8g3.onrender.com)** • **[Features](#key-features)** • **[Screenshots](#application-screenshots)** • **[Architecture](#system-architecture)** • **[Setup](#installation--setup)** • **[Documentation](#documentation)**

</div>

---

## About

Raw spreadsheets and CSV exports rarely arrive clean enough for trustworthy analysis, while general-purpose AI tools often hallucinate numbers when asked to summarize tabular data directly. **Datalyze AI** is a domain-independent, workspace-isolated analytics platform that combines automated data profiling, non-destructive cleaning, deterministic statistical analytics, machine learning, drift monitoring, and Groq-powered conversational AI—ensuring every number is calculated in Python while external AI handles intent interpretation and grounded explanations only.

**Live Application:** [https://datalyze-w8g3.onrender.com](https://datalyze-w8g3.onrender.com) *(hosted on Render Free — initial wake-up may take 50+ seconds after idle)*

> **Scope Notice:** Datalyze AI is deployed as a portfolio engineering application on free-tier infrastructure. Container build, database migrations, production startup, and the liveness endpoint have been verified; full end-to-end production workflow testing is still ongoing, and automated checks do not represent certified compliance or universal model accuracy.

---

## Key Features

- **Universal Data Ingestion** — Upload `.csv`, `.xlsx`, `.xls`, and `.json` files with magic-byte validation, encoding/delimiter detection, multi-sheet Excel selection, and automatic schema inference without hardcoded retail assumptions.
- **Data Quality Profiling** — Detects missing cells, duplicate rows, mixed types, and statistical outliers using a transparent weighted Data Quality Score (`45%` completeness, `25%` uniqueness, `30%` type consistency).
- **Non-Destructive Cleaning** — User-controlled deduplication, imputation, whitespace trimming, and type coercion create a separate cleaned copy with before-and-after diffs while preserving original uploads immutably.
- **Interactive Dashboards & Widgets** — Dynamic KPI cards, Recharts visualizations, cross-filtering, grouped aggregations, correlations, and database-persisted custom widgets.
- **Forecasting & Clustering** — Chronological time-series forecasting vs. a naive baseline (`MAE`, `RMSE`, conditional `MAPE`, hypothetical what-if slider) plus scaled K-Means clustering with silhouette score and 2D PCA projection.
- **Data Drift Monitor** — Compares baseline and current datasets using two-sample KS tests (numeric) and Chi-square / TVD (categorical), flagging `DRIFTED`, `WARNING`, `STABLE`, and `Partially Comparable` schemas.
- **Grounded AI Analyst** — Answers plain-English questions via Groq (`openai/gpt-oss-20b`) over scoped analytics context and a strict backend operation allowlist—zero arbitrary SQL or Python execution.
- **Reports, Offline Exports & Digests** — Exports PDF (`WeasyPrint` with labelled HTML fallback), formula-safe Excel (`openpyxl`), PowerPoint (`python-pptx`), self-contained offline interactive HTML dashboards, and manual Gmail SMTP email digests.
- **Secure Multi-Tenant Workspaces** — `HS256` JWT auth, 4-role RBAC (`Owner`, `Admin`, `Analyst`, `Viewer`), expiring one-time invitations, `30s` single-use WebSocket tickets, and strict `workspace_id` isolation.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React `18.3`, TypeScript `5.2`, Vite `5.2`, Tailwind CSS `3.4`, Recharts `2.12`, Axios, Lucide React |
| **Backend** | Python `3.12`, FastAPI `0.111`, Uvicorn `0.30`, Pydantic `2.7`, `anyio` `4.14` |
| **Data & ML** | Pandas `2.2`, NumPy `2.4`, SciPy `1.18`, scikit-learn `1.9` (`KMeans`, `StandardScaler`, `PCA`, `silhouette_score`) |
| **Generative AI** | Groq Cloud API (`openai/gpt-oss-20b` over HTTPS) via `httpx` |
| **Database & ORM** | Neon PostgreSQL (production, `asyncpg`), SQLite (`aiosqlite`, local dev), SQLAlchemy `2.0` (async), Alembic `1.20` (`0001–0005`) |
| **Object Storage** | Supabase Storage (private persistent production bucket), local filesystem (`STORAGE_DIR`, dev) |
| **Hosting & Container** | Render (single free Docker web service), multi-stage container with Node.js `22` (frontend build) and Python `3.12` (FastAPI runtime + SPA serving) |
| **Reports & Exports** | WeasyPrint `62.1` (HTML fallback), `openpyxl` `3.1`, `python-pptx` `1.0`, Matplotlib `3.11`, Jinja2 `3.1`, offline HTML |
| **Security & Messaging** | `python-jose` (`HS256` JWT), `passlib`/`bcrypt`, RBAC, WebSockets (`30s` tickets), Gmail SMTP (`SSL :465` / `STARTTLS :587`, local dev only) |

---

## Application Screenshots

| Landing Page | Analytics Dashboard |
| :---: | :---: |
| ![Landing Page](docs/screenshots/01_landing_page.png) | ![Analytics Dashboard](docs/screenshots/02_dashboard.png) |

| Data Upload & Quality | Advanced Analytics |
| :---: | :---: |
| ![Data Upload & Quality](docs/screenshots/03_data_upload.png) | ![Advanced Analytics](docs/screenshots/04_advanced_analytics.png) |

| AI Analyst | Drift Monitor |
| :---: | :---: |
| ![AI Analyst](docs/screenshots/05_ai_analyst.png) | ![Drift Monitor](docs/screenshots/06_drift_monitor.png) |

<p align="center">
  <strong>Insights &amp; Reports</strong><br />
  <img src="docs/screenshots/07_insights_reports.png" alt="Insights and Reports" width="82%" />
</p>

*Captured at `1440×900` from the running React + FastAPI app inside an isolated demonstration workspace using non-sensitive industrial telemetry data.*

---

## System Architecture

![Datalyze AI System Architecture](docs/architecture/system_architecture.png)

Open [docs/architecture/architecture.html](docs/architecture/architecture.html) locally in a browser for interactive zoom, guided views, route tracing, search, light/dark toggle, and export (GitHub does not render standalone HTML inline).

- **Presentation Layer** — React 18, TypeScript, Vite, Tailwind CSS, and Recharts serving onboarding, dashboards, cleaning, drift checks, reports, templates, integrations, and settings.
- **API & Security Boundary** — FastAPI `/api/v1` gateway enforcing JWT auth, 4-role RBAC, workspace isolation, rate limiting, audit redaction, upload guards, and `30s` WebSocket tickets.
- **Core Application Modules** — Domain-independent services for ingestion, Data Doctor profiling, non-destructive cleaning, widgets, AI orchestration, drift checks, reports, and manual digests.
- **Deterministic Analytics & ML** — Local Python engines (`Pandas`, `NumPy`, `SciPy`, `scikit-learn`), strict operation allowlisting, and report/export generators.
- **Persistence & External Services** — Neon PostgreSQL + Alembic (`0001–0005`) in production (SQLite for local dev), private Supabase Storage for persistent objects (`local` in dev), scoped Groq Cloud HTTPS inference, and TLS Gmail SMTP (local development only).
- **Production Deployment** — Single-service Render Docker deployment built with Node.js `22` (compiled React SPA) and Python `3.12` (FastAPI serving `/api/v1/*`, WebSockets, and static assets from one origin). See [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md).

---

## Production Limitations

- **Cold Starts** — Hosted on Render Free; instances spin down when idle and may take **50 seconds or more** to wake on the first request.
- **Upload Limit** — Maximum upload file size of **25 MB** per dataset in production.
- **Workspace Storage Quota** — **50 MB** limit per workspace across datasets, cleaned copies, template clones, and reports/exports.
- **Global Storage Quota** — **800 MB** application-wide storage cap to stay within Supabase Free tier limits.
- **Email Digests Disabled** — Outbound SMTP email digests are **intentionally disabled on Render Free** (`SMTP_ENABLED=false`) because free-tier hosting restricts outbound SMTP ports; Gmail SMTP remains supported locally.

---

## Testing & Evaluation

| Verification | Result |
|---|---|
| Backend regression suite (prior to final deployment corrections) | **72 passed** |
| Focused final deployment correction tests (`test_phase_6_1_6_deploy.py`) | **7/7 passed** |
| Linux Docker production build | **Passed** |
| Neon PostgreSQL Alembic migration (`0001–0005`) | **Passed** |
| FastAPI production startup (Render) | **Passed** |
| Production liveness endpoint (`/api/v1/health/live`) | **HTTP 200** |
| TypeScript compilation (`npx tsc --noEmit`) & Vite build (`npm run build`) | **Passed** |
| Dependency check (`python -m pip check`) | **Passed** |
| Archify architecture validation | **9/9 passed** |

*Note: Production build, migration, startup, and liveness checks have passed; full end-to-end verification of every workflow on the live hosted instance has not yet been completed.*

Automated tests run against isolated temporary databases and mocked external AI/SMTP calls. See [docs/TESTING_AND_EVALUATION.md](docs/TESTING_AND_EVALUATION.md) for methodology and reproduction commands.

---

## Installation & Setup

**Prerequisites:** Python `3.12+` and Node.js `18+` (GTK/Pango optional for native PDF rendering; falls back to HTML reports automatically on Windows).

```bash
git clone https://github.com/atharva-0605/Datalyze.git
cd Datalyze
```

**Backend (`PowerShell` — use `source .venv/bin/activate` and `cp` on macOS/Linux):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Generate SECRET_KEY: python -c "import secrets; print(secrets.token_hex(32))"
# Set SECRET_KEY (required), plus optional GROQ_API_KEY and SMTP_* values in backend/.env
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**Frontend (new terminal):**
```bash
cd frontend
npm install
npm run dev
```

Open the local Vite URL (typically `http://localhost:3000`); `/api` and WebSockets proxy automatically to `:8000`. Full configuration details and troubleshooting live in [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md).

---

## Documentation

| Document | Description |
|---|---|
| [Project Overview](docs/PROJECT_OVERVIEW.md) | Problem statement, objectives, features, workflow, and limitations |
| [System Architecture](docs/SYSTEM_ARCHITECTURE.md) | Five-layer architecture, boundaries, and data flows |
| [Technical Documentation](docs/TECHNICAL_DOCUMENTATION.md) | Stack, ingestion, quality formula, analytics, ML, AI grounding, and exports |
| [API Documentation](docs/API_DOCUMENTATION.md) | Endpoints, auth, RBAC, error codes, and WebSocket ticket protocol |
| [Database Schema](docs/DATABASE_SCHEMA.md) | Tables, foreign keys, workspace isolation, and Alembic migrations |
| [Setup Guide](docs/SETUP_GUIDE.md) | Local setup, env vars, Groq/SMTP configuration, and troubleshooting |
| [Deployment Guide](docs/DEPLOYMENT_GUIDE.md) | Render Docker deployment, env checklist, cloud storage, and limits |
| [User Guide](docs/USER_GUIDE.md) | Step-by-step walkthrough of every screen and role |
| [Security](docs/SECURITY.md) | Auth, RBAC, upload/path guards, AI boundaries, and known limitations |
| [Testing & Evaluation](docs/TESTING_AND_EVALUATION.md) | Regression suite, evaluation methods, and verification commands |

---

## Author

**Atharva Pawar** — AI & Data Science Undergraduate | AI/ML & Full-Stack Developer  
GitHub: [https://github.com/atharva-0605](https://github.com/atharva-0605)

**License:** No formal `LICENSE` file has been selected yet; all rights remain reserved until one is added.
