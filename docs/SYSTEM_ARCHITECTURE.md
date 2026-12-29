# Datalyze AI — System Architecture

Datalyze AI follows a layered, multi-tenant client-server architecture that isolates browser UI, API security boundaries, domain-independent application modules, deterministic analytics/ML engines, local persistence, and scoped external services.

![Datalyze AI System Architecture](architecture/system_architecture.png)

> **Interactive Diagram:** Open [architecture/architecture.html](architecture/architecture.html) in a browser for native Archify interactive controls (guided views, zoom, search, route tracing, semantic lens, light/dark toggle, fullscreen, and export). The source specification is stored at [architecture/candidate.json](architecture/candidate.json).

## Five Architecture Layers

### 1. Presentation Layer (`frontend/src/`)
Built with **React 18**, **TypeScript**, **Vite**, **Tailwind CSS**, **Recharts**, and **Lucide Icons**.
- **Landing & Onboarding:** Public landing page, Sign In / Create Account (`AuthView`), and the 12-step **User Guide** (default post-registration screen, first sidebar item).
- **Analytics Workspace:** **Dashboard** (`DashboardView`), **Data Upload & Cleaning** (`IngestionView`, `VisualDiff`), **Advanced Analytics** (`AnalyticsWorkbench`), **AI Analyst** panel, and **Data Drift Monitor** (`WorkspaceHealthView`).
- **Reports, Templates & Settings:** **Insights & Reports** (`InsightsView`), **Templates** (`MarketplaceView`), **Integrations** (`IntegrationsView`), and **Workspace Settings** (`SettingsView`).
- **Navigation Order:** `User Guide` → `Dashboard` → `Data Upload` → `Drift Monitor` → `Insights & Reports` → `Templates` → `Integrations` → `Settings`.
- **Legacy Route Compatibility:** `/academy` redirects to `/guide`. Public sharing (`/share/:uuid`) and Learning Hub views have been removed.

### 2. API & Security Boundary (`backend/app/main.py`, `backend/app/api/`)
Built with **FastAPI**, **Pydantic v2**, and **Starlette middleware**.
- **Auth, RBAC & Isolation:** `HS256` JWT validation (strong `SECRET_KEY` required via environment), deny-by-default workspace membership checks, four roles (`Owner`, `Admin`, `Analyst`, `Viewer`), and cryptographically secure one-time expiring invitations.
- **FastAPI REST API (`/api/v1`):** Request validation, CORS origin enforcement, in-memory rate limiting, global exception sanitization, and audit logging with automatic token/ticket/credential redaction.
- **Upload & Path Guard:** Extension allowlist, magic-byte/content verification, configurable max upload size (`MAX_UPLOAD_SIZE_MB`), filename sanitization, and `ensure_within_dir()` traversal protection.
- **WebSocket Gateway (`/api/v1/ws/`):** Exchanges authenticated HTTP calls for short-lived (`30s`), single-use opaque tickets so JWTs are never placed in WebSocket query strings.

### 3. Core Application Modules (`backend/app/services/`)
- **Upload & Data Doctor:** Parses `CSV`, `XLSX`, `XLS`, and `JSON`, detects encodings/delimiters and multi-sheet Excel workbooks, infers schema types without retail assumptions, and computes weighted quality scores (`45%` completeness, `25%` uniqueness, `30%` type consistency).
- **Cleaning & Diff Engine:** Applies user-selected deduplication, imputation, whitespace trimming, and type coercion into a separate cleaned file copy while preserving the original upload immutably.
- **Dashboards & Widgets:** Computes schema-driven KPIs and persists custom widget layouts/configurations per workspace and dataset.
- **AI Analyst & Insights:** Manages bounded conversation history, dispatches intent interpretation and narrative grounding through the operation allowlist, clarifies ambiguous questions, and generates deterministic summaries when Groq is unavailable.
- **Drift, Reports & Digest Services:** Orchestrates baseline-vs-current drift checks, authenticated report archiving/downloads/deletions, and manually triggered email digests. All legacy public report sharing routes return `410 Gone`.

### 4. Deterministic Analytics & ML Layer
All mathematical and statistical computation runs locally inside the Python backend without external AI dependency:
- **Pandas / NumPy Engine:** Full-dataset descriptive statistics, filtering, categorical/datetime grouping, histograms, and Pearson correlation matrices.
- **SciPy & scikit-learn ML:** Chronological time-series forecasting with naive baseline evaluation (`MAE`, `RMSE`, conditional `MAPE`), `StandardScaler` K-Means clustering with silhouette score and optional 2D PCA coordinates, and two-sample `KS` / Chi-square / `TVD` drift testing.
- **Operation Allowlist:** Validates every structured analytical intent against the actual dataset schema and allowed aggregations/operators before execution. Blocks arbitrary SQL, Python, shell, and filesystem operations.
- **Export & Report Engines:** `WeasyPrint` (with labelled HTML fallback), formula-safe `openpyxl` workbooks, headless `matplotlib` + `python-pptx` executive slide decks, and self-contained offline interactive HTML dashboard export.

> **Runtime Note:** All active analytics and ML pipelines execute on **Pandas**, **NumPy**, **SciPy**, and **scikit-learn**. The unused `polars` dependency has been removed from `backend/requirements.txt`.

### 5. Persistence & External Services
- **Local Persistence Layer:**
  - **SQLAlchemy 2.0 Async ORM + Alembic (`0001–0004`):** Locally verified on **SQLite** (`sqlite+aiosqlite`). **PostgreSQL** (`postgresql+asyncpg`) URL normalization is implemented and migration-compatible, but live PostgreSQL runtime testing has not yet been executed.
  - **Isolated File Storage (`STORAGE_DIR`):** Workspace-scoped directories for original uploads, cleaned copies, archived reports, and exports.
- **External Services (Scoped Egress):**
  - **Groq Cloud API (`openai/gpt-oss-20b` over HTTPS):** Receives **scoped analytics context** only—column schema metadata, bounded recent chat history (up to 6 messages), and verified backend aggregates/limitations. Never receives raw dataset dumps, database credentials, or execution rights.
  - **Gmail SMTP (TLS):** Uses verified `SMTP_SSL` (`:465`) or required `STARTTLS` (`:587`) preferring `AUTH PLAIN`. Digests are sent **manually** upon authorized user action; there is no background scheduler.

## Key Data Flows

1. **Upload & Clean:** Browser → Upload Guard (`multipart`) → Data Doctor (schema + quality profile) → Original file stored in `STORAGE_DIR` → Optional Cleaning Engine → Separate cleaned copy + before/after diff.
2. **Analytics & ML:** Browser → FastAPI REST (`Bearer` JWT + `X-Workspace-ID`) → Dashboard / Analytics modules → Pandas/NumPy or SciPy/scikit-learn → Verified metrics and chart data.
3. **Grounded AI Query:** User question → AI Analyst (`chat_copilot.py`) → Groq (`openai/gpt-oss-20b`) parses intent from schema metadata → Operation Allowlist validates columns/types/operators → Backend computes results deterministically on Pandas/NumPy → Groq (or deterministic formatter) explains verified numbers → Persisted chat turn.
4. **Drift & Reports:** Baseline + Current UUIDs → SciPy `KS` / Chi-square / `TVD` tests → Persisted fingerprint history → Report Engines generate PDF/HTML/XLSX/PPTX/offline HTML → Stored in `STORAGE_DIR` for authenticated download.
5. **Manual Email Digest:** Owner/Admin clicks **Send Digest Now** → Backend gathers actual workspace metrics and insights → 10-minute duplicate guard → Gmail SMTP TLS → Recipient mailbox.
