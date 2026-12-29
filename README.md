<div align="center">

# Datalyze AI

**Intelligent Data Analytics, Automated Data Quality & Grounded AI Insights**

*Upload any structured dataset. Profile quality, clean safely, analyze trends, ask grounded AI questions, and export portable reports — all inside an isolated workspace.*

![Python](https://img.shields.io/badge/Python-3.12-059669?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.111-0D9488?style=for-the-badge&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-10B981?style=for-the-badge&logo=react&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5.2-047857?style=for-the-badge&logo=typescript&logoColor=white)
![scikit-learn](https://img.shields.io/badge/ML-scikit--learn%20%E2%80%A2%20SciPy-059669?style=for-the-badge&logo=scikitlearn&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-56%2F56%20Passing-10B981?style=for-the-badge)
![Build](https://img.shields.io/badge/Build-TypeScript%20%26%20Vite%20OK-0D9488?style=for-the-badge)

**[Overview](#project-overview)** • **[Features](#key-features)** • **[Architecture](#system-architecture)** • **[Tech Stack](#technology-stack)** • **[Setup](#local-installation--setup)** • **[Documentation](#documentation-index)**

</div>

---

## Project Overview

**Datalyze AI** is a domain-independent, workspace-isolated analytics platform that turns raw tabular files (`CSV`, `XLSX`, `XLS`, `JSON`) into reliable metrics, interactive visualizations, statistical models, and executive reports.

Rather than locking users into hardcoded retail or sales templates, Datalyze adapts dynamically to any dataset schema. Every metric, chart, forecast, cluster summary, and drift test is computed deterministically by the Python backend. When Groq Cloud AI (`openai/gpt-oss-20b`) is configured, it interprets natural-language intent and explains verified backend results without executing arbitrary SQL or Python or inventing numerical values.

> **Scope Notice:** Datalyze AI is a portfolio engineering project intended for local and staged analytical workflows. Passing automated checks verify tested behaviors only and do not imply certified production compliance or universal statistical accuracy.

---

## Problem Statement

Working with real-world spreadsheet and CSV data typically forces teams across fragmented tools:

- **Poor Data Quality:** Missing cells, exact duplicate rows, inconsistent headers, and mixed types silently skew totals and averages.
- **Manual Cleaning Overhead:** Ad-hoc scripts risk overwriting original files and lose track of what actually changed.
- **Technical Barriers to Analysis:** Grouped statistics, correlation matrices, time-series forecasting, and clustering require coding expertise.
- **Unnoticed Distribution Shifts:** New uploads can drift significantly from historical baselines without obvious warning.
- **Unreliable AI Math:** General-purpose LLMs frequently hallucinate numbers when asked to analyze raw spreadsheets directly.
- **Disconnected Reporting:** Exporting findings into shareable dashboards, Excel workbooks, PDFs, or presentations requires repetitive manual work.

Datalyze AI unifies these steps into one guided, reproducible workflow with explicit data boundaries and non-destructive version tracking.

---

## Key Features

### Data Ingestion & Quality
- Multi-format uploads (`.csv`, `.xlsx`, `.xls`, `.json`) with magic-byte/content verification and configurable size limits.
- Automatic CSV encoding/delimiter detection, duplicate header disambiguation, and explicit multi-sheet Excel selection.
- Domain-independent schema inference (`numeric`, `categorical`, `boolean`, `datetime`, `text`).
- Weighted data quality scoring (`0–100`) alongside missing-value, duplicate, mixed-type, and outlier diagnostics.
- User-controlled cleaning (`Create Cleaned Copy`) with before-and-after diff reporting and immutable original file preservation.

### Interactive Analytics
- Schema-driven KPI cards (currency symbols applied only when column semantics justify it) and dynamic Recharts visualizations.
- Cross-filtering, grouped aggregations, descriptive statistics, column distributions, and Pearson correlation matrices.
- Database-persisted custom chart widgets scoped per workspace and dataset version.
- Self-contained offline **Interactive HTML Dashboard** exports with client-side cross-filtering, slicers, drill-down, sorting, and CSV export.

### Machine Learning & Statistical Intelligence
- Chronological time-series forecasting evaluated against a naive baseline (`MAE`, `RMSE`, conditional `MAPE`) with hypothetical what-if scenario adjustment.
- Reproducible `StandardScaler` K-Means clustering with cluster summaries, silhouette score, and 2D PCA projection.
- Two-sample Kolmogorov-Smirnov (`KS`) numeric drift detection and Chi-square / Total Variation Distance (`TVD`) categorical drift testing with `Partially Comparable` schema indicators.

### Grounded AI Analyst
- Natural-language Q&A powered by **Groq Cloud API (`openai/gpt-oss-20b`)** over scoped analytics context (schema metadata, bounded chat history, verified aggregates).
- Schema-checked operation allowlist executing every numerical calculation deterministically in Python — zero arbitrary SQL or Python execution.
- Scoped multi-turn conversation history, ambiguity clarification, grounded narrative insights, and deterministic fallback summaries when Groq is unavailable.

### Reports & Integrations
- Authenticated exports across **PDF** (`WeasyPrint`, with clearly labelled **HTML** fallback when GTK libraries are absent), formula-safe **XLSX** (`openpyxl`), and **PPTX** (`python-pptx` + `matplotlib`) decks.
- Archived report history and saved narrative insights with date filtering and role-guarded downloads/deletion.
- Clearly labelled **Sample / Demo** dataset templates ready to clone into any workspace.
- Manually triggered **Gmail SMTP** executive digests (`SMTP_SSL :465` / `STARTTLS :587`, `AUTH PLAIN`) with live login testing and a 10-minute duplicate-send guard.

### Workspace Management & Security
- Atomic registration provisioning a private workspace with the user as `Owner`; new users land directly on the interactive **User Guide**.
- Multi-workspace membership with server-enforced RBAC: `Owner`, `Admin`, `Analyst`, and `Viewer`.
- Expiring, single-use, email-bound team invitations and last-owner protection.
- Short-lived (`30s`), single-use opaque tickets for authenticated WebSocket canvas events.
- Persistent workspace records across users, memberships, datasets, widgets, reports, insights, and AI conversations.

---

## End-to-End Application Workflow

```mermaid
flowchart LR
    A[Register / Sign In] --> B[User Guide]
    B --> C[Select Workspace]
    C --> D[Upload Dataset]
    D --> E[Quality Score & Issues]
    E --> F[Clean Copy - Optional]
    F --> G[Dashboard & Analytics]
    G --> H[Forecast / Cluster / Drift]
    G --> I[Ask AI Analyst]
    H --> J[Reports & Offline HTML]
    I --> J
    J --> K[Manual Email Digest]
```

1. Register and walk through the 12-step **User Guide** (returning users open **Dashboard** directly).
2. Create or switch workspaces from the header selector.
3. Upload a `.csv`, `.xlsx`, `.xls`, or `.json` file (selecting a sheet for multi-sheet Excel workbooks).
4. Review inferred schema, quality breakdown, duplicates, missing values, and flagged outliers.
5. Optionally apply cleaning rules to produce a separate cleaned copy while keeping the original intact.
6. Explore KPIs, charts, cross-filters, and persistent custom widgets on the Dashboard.
7. Run grouped stats, correlations, forecasting, K-Means clustering, or baseline-vs-current drift checks.
8. Ask plain-English questions via the **AI Analyst** and inspect exact backend calculation metadata.
9. Generate and download **PDF/HTML**, **XLSX**, **PPTX**, or offline interactive **HTML** dashboard artifacts.
10. Send a manual workspace summary via **Gmail SMTP** email digest.

---

## System Architecture

![Datalyze AI System Architecture](docs/architecture/system_architecture.png)

> **Interactive Diagram:** GitHub does not execute standalone HTML inline. Download or open [docs/architecture/architecture.html](docs/architecture/architecture.html) locally in a browser for guided views, zoom, search, route tracing, semantic lens, light/dark toggle, fullscreen, and export. See [docs/SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md) for the complete architecture guide.

1. **Presentation Layer** — React 18, TypeScript, Vite, Tailwind CSS, and Recharts serving onboarding, dashboards, upload/cleaning, drift monitoring, insights/reports, templates, integrations, and workspace settings.
2. **API & Security Boundary** — FastAPI `/api/v1` gateway enforcing `HS256` JWT validation, 4-role RBAC, deny-by-default workspace isolation, rate limiting, audit redaction, upload magic-byte checks, traversal-safe storage guards, and `30s` WebSocket ticket auth.
3. **Core Application Modules** — Domain-independent services for ingestion, Data Doctor profiling, non-destructive cleaning/diff, dashboards/widgets, grounded AI orchestration, drift checks, report archiving, and manual email digests.
4. **Deterministic Analytics & Machine Learning** — Local Python computation (`Pandas`, `NumPy`, `SciPy`, `scikit-learn`), operation allowlist validation, and report/export engines (`WeasyPrint`/HTML, `openpyxl`, `python-pptx`, offline BI HTML).
5. **Persistence & External Services** — SQLAlchemy 2.0 async ORM + Alembic (`0001–0004`) verified locally on SQLite (PostgreSQL `asyncpg` URL normalization configured, runtime verification pending), workspace-isolated file storage (`STORAGE_DIR`), scoped Groq Cloud HTTPS calls (`openai/gpt-oss-20b`), and TLS-verified Gmail SMTP.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React `18.3.1`, TypeScript `5.2.2`, Vite `5.2.11`, Tailwind CSS `3.4.4`, Recharts `2.12.7`, Axios, Lucide React |
| **Backend** | Python `3.12`, FastAPI `0.111.0`, Uvicorn `0.30.1`, Pydantic `2.7.4`, `anyio` `4.14.1` |
| **Data Processing** | Pandas `2.2.2`, NumPy `2.4.6` |
| **ML & Statistics** | scikit-learn `1.9.0` (`KMeans`, `StandardScaler`, `PCA`, `silhouette_score`), SciPy `1.18.0` (`ks_2samp`, `chi2_contingency`) |
| **Generative AI** | Groq Cloud API (`openai/gpt-oss-20b` over HTTPS) via `httpx` `0.27.0` |
| **Database & ORM** | SQLAlchemy `2.0.31` (async), Alembic `1.20.1`, SQLite (`aiosqlite` `0.20.0`, verified locally), PostgreSQL (`asyncpg` `0.29.0`, configured; runtime verification pending) |
| **Reports & Exports** | WeasyPrint `62.1` (HTML fallback), `openpyxl` `3.1.5`, `python-pptx` `1.0.2`, Matplotlib `3.11.0`, Jinja2 `3.1.4`, self-contained HTML |
| **Security** | `python-jose[cryptography]` (`HS256` JWT), `passlib[bcrypt]` / `bcrypt` `4.1.3`, RBAC, path-traversal & formula-injection guards |
| **Communication** | Authenticated WebSockets (`30s` single-use tickets), Gmail SMTP (`SMTP_SSL :465` / `STARTTLS :587`, `AUTH PLAIN`) |
| **Testing & Tooling** | Pytest `8.2.2`, `pytest-asyncio` `0.23.7`, TypeScript `tsc`, Vite production build |

---

## Technical Highlights

- **Domain-Independent Schema Inference:** Detects column types automatically without assuming sales, revenue, or retail columns.
- **Non-Destructive Cleaning:** Original uploads remain immutable; cleaning writes a separate versioned copy with verified before-and-after deltas.
- **Full-Dataset Deterministic Calculations:** Aggregations, correlations, ML, and drift tests run on full uploaded datasets in Python, clearly distinguishing preview truncation when applicable.
- **Grounded AI Execution:** Groq translates natural language into JSON intents validated against the active schema and a strict operation allowlist before Python computes results — preventing unverified math and arbitrary code execution.
- **Multi-Tenant Isolation & Migrations:** Every tenant resource is scoped by server-verified `workspace_id`, managed through versioned non-destructive Alembic migrations (`0001–0004`).
- **Secure File & Export Handling:** Upload validation checks extensions, magic bytes/content, and size limits; Excel exports sanitize formula-injection prefixes; storage paths are confined within `STORAGE_DIR`.
- **Non-Blocking Email Delivery:** Gmail SMTP executes inside `asyncio.to_thread()` with verified TLS and 10-minute duplicate-send protection.

### Data Quality Scoring Formula

```text
Data Quality Score = 0.45 × Completeness + 0.25 × Uniqueness + 0.30 × Consistency
```

- **Completeness (`45%`):** `max(0, 100 × (1 − missing_cells / total_cells))`
- **Uniqueness (`25%`):** `max(0, 100 × (1 − duplicate_rows / total_rows))`
- **Type Consistency (`30%`):** `max(0, 100 × (1 − type_mismatched_cells / total_cells))`

Statistical outliers and negative numeric values are flagged for review rather than automatically penalized or deleted.

---

## Machine Learning & Evaluation

All analytical and ML outputs depend entirely on the uploaded dataset — Datalyze reports computed metrics for each run rather than static benchmark claims.

| Capability | Method | Evaluation & Safeguards |
|---|---|---|
| **Time-Series Forecasting** | Chronological trend forecasting with optional what-if scenario scaling | Chronological train/test split (no future leakage) vs. naive baseline; reports `MAE`, `RMSE`, and conditional `MAPE`; what-if edits never overwrite evaluation scores |
| **Clustering** | Reproducible `KMeans` (`StandardScaler` normalized) with 2D `PCA` visualization | `silhouette_score` (`−1` to `+1`) computed only when mathematically valid; explicitly labelled exploratory (not prediction accuracy) |
| **Numeric Drift Detection** | Two-sample Kolmogorov-Smirnov test (`ks_2samp`) | Minimum sample guard (`>= 5` rows per sample); `p < 0.05` → `DRIFTED`, `0.05–0.20` → `WARNING`, `≥ 0.20` → `STABLE` |
| **Categorical Drift Detection** | Chi-square contingency test (`chi2_contingency`) & Total Variation Distance (`TVD`) | Incompatible or sparse columns labelled explicitly (`INCOMPATIBLE`, `INSUFFICIENT_DATA`, `Partially Comparable`) |

---

## Testing & Verification

Latest verified results from a single clean sequential backend test run and production build:

| Verification | Result |
|---|---|
| Backend automated regression suite | **56/56 passed** |
| Regression test files | **11** |
| TypeScript compilation (`npx tsc --noEmit`) | **Passed** |
| Frontend production build (`npm run build`) | **Passed** |
| Dependency compatibility (`python -m pip check`) | **Passed** |
| Backend health endpoint (`/api/v1/health`) | **HTTP 200** |
| Archify architecture validation | **9/9 passed** |
| Technical documentation | **9 files** |

See [docs/TESTING_AND_EVALUATION.md](docs/TESTING_AND_EVALUATION.md) for the complete test matrix, evaluation methodology, and reproduction commands. Automated tests verify covered behaviors only and do not guarantee zero defects or universal model accuracy.

---

## Repository Structure

```text
Datalyze/
├── frontend/
│   ├── src/
│   │   ├── components/         # Layout, AnalyticsWorkbench, VisualDiff, SafeMarkdown, UI kit
│   │   ├── context/            # AuthContext, WorkspaceContext
│   │   ├── hooks/              # useDatasets
│   │   ├── views/              # Landing, Auth, UserGuide, Dashboard, Ingestion, Drift, Reports, Templates, Integrations, Settings
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── package.json
│   ├── tailwind.config.js
│   ├── tsconfig.json
│   └── vite.config.ts
├── backend/
│   ├── app/
│   │   ├── api/                # Versioned REST endpoints, RBAC deps, WebSocket gateway
│   │   ├── core/               # Config, database, security, storage, rate limiting, logging, AI client
│   │   ├── migrations/         # Legacy baseline migration helpers
│   │   ├── models/             # SQLAlchemy ORM models
│   │   ├── schemas/            # Pydantic request/response schemas
│   │   ├── services/           # Ingestion, Data Doctor, analytics, ML, drift, AI copilot, reports, exports, SMTP
│   │   ├── database_init.py
│   │   └── main.py
│   ├── alembic/                # Non-destructive migrations (0001–0004)
│   ├── storage/templates/      # Labelled sample demo datasets
│   ├── tests/                  # 11 isolated pytest regression suites
│   ├── alembic.ini
│   ├── .env.example
│   └── requirements.txt
├── docs/
│   ├── PROJECT_OVERVIEW.md
│   ├── SYSTEM_ARCHITECTURE.md
│   ├── TECHNICAL_DOCUMENTATION.md
│   ├── API_DOCUMENTATION.md
│   ├── DATABASE_SCHEMA.md
│   ├── SETUP_GUIDE.md
│   ├── USER_GUIDE.md
│   ├── SECURITY.md
│   ├── TESTING_AND_EVALUATION.md
│   └── architecture/
│       ├── architecture.html
│       ├── system_architecture.png
│       └── candidate.json
├── .gitignore
└── README.md
```

---

## Local Installation & Setup

### Prerequisites
- **Python** `3.12+`
- **Node.js** `18+` and `npm`
- **Optional:** GTK / Pango runtime for native PDF rendering via `WeasyPrint` (falls back to HTML reports automatically on Windows when absent)

### 1. Clone the Repository
```bash
git clone https://github.com/atharva-0605/Datalyze.git
cd Datalyze
```

### 2. Backend Setup
**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### 3. Configure `backend/.env`
Generate a strong JWT secret:
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Update `backend/.env` using your own values (never commit `.env`):
```env
# Required
SECRET_KEY=<generated-random-hex-secret>
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60
ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173
DATABASE_URL=sqlite+aiosqlite:///./datalyze.db
STORAGE_DIR=./storage
MAX_UPLOAD_SIZE_MB=50

# Optional — enables Groq-powered conversational AI & narratives
GROQ_API_KEY=<your-groq-api-key>
GROQ_MODEL=openai/gpt-oss-20b

# Optional — enables manual Gmail SMTP email digest delivery (use an App Password)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=465
SMTP_USER=<your-email@gmail.com>
SMTP_PASSWORD=<your-gmail-app-password>
```

### 4. Apply Migrations & Start the Backend
```bash
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- Health check: `http://127.0.0.1:8000/api/v1/health`
- Interactive API docs: `http://127.0.0.1:8000/docs`

### 5. Start the Frontend
In a second terminal:
```bash
cd frontend
npm install
npm run dev
```
Open the local URL printed by Vite (typically `http://localhost:3000` or `http://localhost:5173`). Vite proxies `/api` and WebSocket (`ws: true`) traffic to the backend.

For troubleshooting and platform details, see [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md).

---

## Documentation Index

| Document | Description |
|---|---|
| [Project Overview](docs/PROJECT_OVERVIEW.md) | Problem statement, objectives, target users, implemented features, and workflow |
| [System Architecture](docs/SYSTEM_ARCHITECTURE.md) | Five-layer architecture, component boundaries, data flows, and diagram links |
| [Technical Documentation](docs/TECHNICAL_DOCUMENTATION.md) | Dependencies, ingestion, quality scoring formula, analytics, ML, AI grounding, and exports |
| [API Documentation](docs/API_DOCUMENTATION.md) | REST endpoints, role requirements, error codes, and WebSocket ticket protocol |
| [Database Schema](docs/DATABASE_SCHEMA.md) | Tables, foreign keys, workspace isolation model, and Alembic migration history |
| [Setup Guide](docs/SETUP_GUIDE.md) | Prerequisites, environment variables, Groq/SMTP setup, migrations, and troubleshooting |
| [User Guide](docs/USER_GUIDE.md) | Step-by-step walkthrough of every screen and role permission |
| [Security](docs/SECURITY.md) | Authentication, RBAC, upload/path guards, AI privacy boundaries, and known limitations |
| [Testing & Evaluation](docs/TESTING_AND_EVALUATION.md) | Automated regression suite, verified workflows, evaluation methods, and reproduction commands |

---

## Security & Privacy

- **Authentication & Authorization:** `bcrypt` password hashing, `HS256` JWT validation, server-side 4-role RBAC, and expiring single-use team invitations.
- **Workspace Isolation:** Deny-by-default membership checks filter every query by server-verified `workspace_id`; cross-workspace lookups return `404`.
- **Safe File Handling:** Extension, content/magic-byte, and size checks on upload; traversal-safe storage confinement within `STORAGE_DIR`; immutable original datasets; formula-safe Excel exports.
- **AI Privacy & Grounding:** Groq receives scoped analytics context only (schema metadata, bounded recent chat, verified aggregates) — never raw dataset dumps or credentials — and LLM outputs cannot execute SQL, Python, or shell commands.
- **Credentials & Transport:** Secrets live strictly in local `backend/.env` (excluded from Git); logs redact tokens, tickets, and passwords; Gmail SMTP enforces verified TLS.
- **Public Sharing Disabled:** Unauthenticated report sharing endpoints return `410 Gone`.

See [docs/SECURITY.md](docs/SECURITY.md) for full details and known limitations.

---

## Current Limitations & Future Scope

- **PostgreSQL Runtime Verification:** `postgres://` / `postgresql://` → `postgresql+asyncpg://` normalization and migrations are implemented, but live PostgreSQL runtime verification is pending deployment staging.
- **Horizontal Scaling:** Rate limiting and WebSocket tickets currently use in-memory stores; Redis is recommended for multi-worker deployments.
- **External AI Availability:** Conversational intent translation and narrative explanations depend on Groq availability; core ingestion, cleaning, analytics, ML, drift, and reporting work offline.
- **Manual Email Digests:** Digest frequency labels are used in email subjects only; background scheduling is not implemented.
- **Dataset Suitability:** Forecasting and K-Means clustering require valid column types and sufficient observations.

---

## Author

**Atharva Pawar**  
AI & Data Science Undergraduate | AI/ML & Full-Stack Developer  
GitHub: [https://github.com/atharva-0605](https://github.com/atharva-0605)

---

## License

A formal license has not yet been selected for this repository. All rights remain reserved by the author until a `LICENSE` file is added.
