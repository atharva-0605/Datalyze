# Datalyze AI — Technical Documentation

## Technology Stack

### Frontend (`frontend/package.json`)
| Package | Version | Role |
|---|---|---|
| `react` / `react-dom` | `^18.3.1` | Component UI framework |
| `typescript` | `^5.2.2` | Static typing |
| `vite` | `^5.2.11` | Dev server, proxy (`/api`, `ws: true`), production bundler |
| `tailwindcss` | `^3.4.4` | Utility-first styling (Emerald/Teal/Slate light theme) |
| `react-router-dom` | `^6.23.1` | Client routing with lazy-loaded route chunks |
| `recharts` | `^2.12.7` | Responsive interactive charting |
| `axios` | `^1.7.2` | Authenticated HTTP client |
| `lucide-react` | `^0.395.0` | Consistent vector iconography |

### Backend (`backend/requirements.txt`)
| Package | Version | Status |
|---|---|---|
| `fastapi` | `0.111.0` | Active REST & WebSocket framework |
| `uvicorn[standard]` | `0.30.1` | ASGI server |
| `pydantic` / `pydantic-settings` | `2.7.4` / `2.3.4` | Request/response & env validation |
| `SQLAlchemy` | `2.0.31` | Async ORM |
| `alembic` | `1.20.1` | Versioned non-destructive migrations |
| `aiosqlite` | `0.20.0` | Active local SQLite async driver |
| `asyncpg` | `0.29.0` | PostgreSQL async driver (URL normalization implemented; not yet runtime-tested) |
| `python-jose[cryptography]` | `3.3.0` | `HS256` JWT sign/verify |
| `passlib[bcrypt]` / `bcrypt` | `1.7.4` / `4.1.3` | Password hashing |
| `pandas` | `2.2.2` | Active tabular ingestion, cleaning, analytics |
| `numpy` | `2.4.6` | Active numerical computing |
| `scipy` | `1.18.0` | Active `ks_2samp` and `chi2_contingency` drift tests |
| `scikit-learn` | `1.9.0` | Active `KMeans`, `StandardScaler`, `PCA`, `silhouette_score` |
| `anyio` | `4.14.1` | Active async file/IO helpers |
| `openpyxl` | `3.1.5` | Excel read/write & formula-safe exports |
| `weasyprint` | `62.1` | PDF report generation (falls back to HTML when GTK is absent) |
| `python-pptx` / `matplotlib` | `1.0.2` / `3.11.0` | PowerPoint executive deck generation & static chart images |
| `jinja2` | `3.1.4` | Autoescaped HTML report templates |
| `httpx` | `0.27.0` | Async Groq Cloud API client & test transport |
| `python-multipart` | `0.0.9` | File upload parsing |
| `pytest` / `pytest-asyncio` | `8.2.2` / `0.23.7` | Automated regression test suite |

## Frontend Implementation

- **Theme System:** Light-only design palette (`#059669` primary emerald, `#0D9488` teal, `#10B981` accent, `#F8FAFC` background, `#FFFFFF` card surface, `#0F172A` primary text, `#64748B` secondary text, `#E2E8F0` border).
- **State Contexts:**
  - `AuthContext` manages JWT storage, `/auth/me` hydration, and expired-session logout cleanup.
  - `WorkspaceContext` tracks workspaces using real database IDs, active role permissions, and clears user-specific state on logout or workspace switch.
- **Data Fetching:** `useDatasets` handles workspace-scoped dataset listing, uploads, cleaning requests, downloads, and full-dataset records with truncation awareness.
- **Safe Rendering:** `SafeMarkdown` renders headings, lists, bold, italic, and inline code without `dangerouslySetInnerHTML`.
- **Code Splitting:** Route views are lazy-loaded via `React.lazy` and `Suspense` in `App.tsx`.

## Data Ingestion & Schema Inference

Implemented in `backend/app/services/ingestion.py` and `backend/app/services/doctor.py`:
- **Supported Formats:** `.csv`, `.xlsx`, `.xls`, `.json`.
- **Validation:** Extension check, empty-file rejection, magic-byte/archive verification (`.xlsx` OpenXML zip check, `.xls` OLE2 header check, binary-null check for text formats), and configurable upload limit (`MAX_UPLOAD_SIZE_MB`, default `50`).
- **CSV Robustness:** Automatic encoding fallback (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`) and delimiter sniffing (`,`, `;`, `\t`, `|`).
- **Excel Support:** Multi-sheet selection via explicit sheet parameter.
- **Column Integrity:** Outer whitespace trimming and explicit duplicate-header disambiguation (`_dup2`, etc.); missing/unnamed headers labelled `column_N` with warnings.
- **Domain Independence:** Automatically classifies columns into `numeric`, `categorical`, `boolean`, `datetime`, and `text` without assuming retail or sales column names.

## Data Doctor & Quality Scoring Formula

Every uploaded dataset receives a reproducible **Data Quality Score** (`0–100`) calculated from three weighted dimensions:

```text
completeness_score = max(0, 100 × (1 − missing_ratio))   [weight: 0.45]
uniqueness_score   = max(0, 100 × (1 − duplicate_ratio)) [weight: 0.25]
consistency_score  = max(0, 100 × (1 − mismatch_ratio))  [weight: 0.30]

health_score = round(
    0.45 × completeness_score
  + 0.25 × uniqueness_score
  + 0.30 × consistency_score,
    2
)
```

- Statistical outliers and negative numeric values are flagged for user awareness and are **never** silently treated as corrupt or removed automatically.
- A score of `100` indicates zero missing cells, exact duplicate rows, and detected type mismatches; it does not mean outliers are absent.

## Cleaning Pipeline & VisualDiff

- Triggered via `POST /api/v1/datasets/{dataset_uuid}/heal` with explicit user-selected options (remove duplicates, numeric/categorical imputation strategies, whitespace trimming, type conversion).
- Original uploaded files remain **immutable** on disk. Cleaning writes a separate versioned copy with clean filenames and records affected row/cell counts.
- `VisualDiff` displays actual before-and-after row counts, missing cells, duplicate counts, column type status (`Unchanged`/`Valid` vs modified), and unresolved anomalies.

## Statistical Analytics & Dynamic Dashboards

Implemented in `backend/app/services/analytics_engine.py` and `backend/app/api/analytics.py`:
- **Supported Aggregations:** `sum`, `mean`, `median`, `count`, `distinct_count`, `min`, `max`, `std`.
- **Operations:** Full-dataset KPIs, filtered slices (`eq`, `in`, `range`, `date_range`), categorical grouping, datetime granularity grouping (`day`, `week`, `month`, `year`), histograms/frequency distributions, and Pearson correlation matrices.
- **Honest Calculations:** Missing results are never coerced to `0`; incompatible column/aggregation pairs return explicit `400` errors; preview truncation is clearly distinguished from full-dataset calculations.
- **Interactive Offline Export:** `backend/app/services/interactive_dashboard_export.py` compiles a self-contained single `.html` dashboard with embedded authorized dataset snapshot, saved widget configurations, client-side cross-filtering/slicers/drill-down, and zero external CDN dependencies (CSP-safe serialization).

## Machine Learning (`backend/app/services/ml_engine.py`)

- **Time-Series Forecasting:**
  - Requires valid datetime + numeric target columns and sufficient observations.
  - Detects cadence, duplicate timestamps, and missing periods.
  - Performs chronological train/test evaluation (no data leakage) against a naive forecasting baseline.
  - Reports actual `MAE`, `RMSE`, and mathematically valid `MAPE`.
  - What-if scenario sliders adjust hypothetical forecast projections client-side without mutating original evaluation metrics or claiming improved accuracy.
- **K-Means Clustering:**
  - Runs reproducible `KMeans(n_clusters=k, n_init=10, random_state=...)` after `StandardScaler` normalization on user-selected numeric features.
  - Computes `silhouette_score` only when mathematically valid (`2 <= n_labels <= n_samples - 1`).
  - Projects 2D coordinates with `PCA(n_components=2)` strictly for visualization when `>= 2` features exist.
  - Explicitly notes that clustering measures separation, not prediction accuracy.

## Data Drift Detection (`backend/app/services/drift_monitor.py`)

- Compares an explicit **baseline** dataset against a **current** dataset (`POST /api/v1/analytics/drift/compare`).
- Minimum sample threshold: `MIN_DRIFT_SAMPLE_SIZE = 5` non-null observations per dataset.
- **Numeric Columns:** Two-sample Kolmogorov-Smirnov test (`scipy.stats.ks_2samp`).
  - `p < 0.05` → `DRIFTED`
  - `0.05 <= p < 0.20` → `WARNING`
  - `p >= 0.20` → `STABLE`
- **Categorical Columns:** Contingency Chi-square test (`scipy.stats.chi2_contingency`) and Total Variation Distance (`TVD`).
- Incompatible data types return `INCOMPATIBLE`; sparse columns return `INSUFFICIENT_DATA`. The UI flags mixed results as `Partially Comparable` and formats near-zero values as `< 0.0001`.

## Grounded AI Analyst & Narrative Insights

Implemented in `backend/app/core/ai_engine.py`, `backend/app/services/chat_copilot.py`, `backend/app/services/insights.py`, and `backend/app/services/root_cause_engine.py`:
- **Provider:** Groq Cloud HTTPS API (`https://api.groq.com/openai/v1/chat/completions`), configured model `openai/gpt-oss-20b`.
- **Reasoning Budget Handling:** Handles reasoning-token limits cleanly with bounded retries, timeouts, and sanitized error codes (`AIServiceError`).
- **Scoped Payload:** Sends column schema metadata, bounded recent chat history (`MAX_HISTORY_MESSAGES = 6`), and verified backend aggregates/limitations—never full raw datasets or credentials.
- **Two-Step Grounding:**
  1. Groq (or deterministic parser when AI is unavailable) emits a structured JSON intent.
  2. Strict allowlist (`VALID_AGGREGATIONS`, `VALID_OPERATORS`, schema column/type check) validates the intent and executes on Pandas/NumPy.
  3. Final explanation cites only the verified backend results, applied filters, rows analyzed, and limitations.
- **Persistence:** Successful user/assistant turns are stored in `analyst_chat_sessions` scoped to workspace, user, session, and dataset UUID. Provider errors are never saved as successful analytical answers.

## Report Generation & SMTP Integration

- **PDF / HTML Reports (`report_engine.py`):** Jinja2 autoescaped HTML compiled to PDF via `WeasyPrint`, falling back transparently to `completed_html_fallback` (`HTML Report`) if GTK is absent.
- **PowerPoint Decks (`report_generator.py`):** Headless `matplotlib` (`Agg`) charts embedded into `python-pptx` slides and archived in `reports`.
- **Excel / BI Exports (`dashboard.py`, `reports.py`, `excel_safety.py`):** Formula-injection-safe `.xlsx` workbooks (`openpyxl`) or `.pbix` template export if template file exists.
- **Gmail SMTP (`email_service.py`):** Verified `SMTP_SSL` (`:465`) or required `STARTTLS` (`:587`), preferring `AUTH PLAIN` when advertised to avoid Gmail `AUTH LOGIN` disconnects. Runs asynchronously via `asyncio.to_thread()`. Manual send only with 10-minute duplicate-send protection (`digest_delivery_logs`). Controlled by `SMTP_ENABLED` (set `false` on free-tier hosts that block outbound SMTP).

## 11. Production Build & Cloud Persistence

- **Single-Service Serving (`app/main.py`):** When compiled assets exist in `frontend/dist` (or `FRONTEND_DIST_DIR`), FastAPI serves `/assets/*` and SPA fallback routes (`index.html`) from the same origin as `/api/v1/*` and WebSockets, while keeping `/api/v1/*` 404 responses separate.
- **Database Compatibility (`app/core/database.py`, `alembic/env.py`):** Supports local SQLite and Neon PostgreSQL (`postgresql+asyncpg://` with verified TLS 1.3, `pool_size=3`, `max_overflow=2`, `pool_recycle=300s`). `ENV=production` rejects SQLite and `sslmode=disable`. `alembic_version.version_num` is widened to `VARCHAR(64)` on PostgreSQL.
- **Object Storage Abstraction (`app/core/object_storage.py`):** Supports `local` (development) and private `supabase` Storage using `httpx` with bounded 1 MiB streaming transfers and `apikey`-only `sb_secret_` auth. `ENV=production` requires `STORAGE_BACKEND=supabase` with HTTPS. Bundled sample templates under `storage/templates/` remain local and read-only until cloned.
- **Free-Tier Safeguards:** Single-threaded BLAS/OpenMP defaults, sampled `silhouette_score` (`SILHOUETTE_MAX_SAMPLES=1000`), `MAX_ANALYTICS_ROWS=100000`, `MAX_CONCURRENT_HEAVY_TASKS=1`, `MAX_UPLOAD_SIZE_MB=25`, concurrently locked per-workspace (`MAX_WORKSPACE_STORAGE_MB=50`) and global (`MAX_GLOBAL_STORAGE_MB=800`) storage quotas using exact recorded `datasets.file_size` and `reports.file_size` byte totals, and durable PostgreSQL `pending_storage_cleanups` tracking (Alembic `0005_phase_6_1_6_storage_and_cleanup`) for safe idempotent retry of failed remote deletions.
- **Container & Blueprint:** Multi-stage `Dockerfile` (Node 22 LTS + Python 3.12 with WeasyPrint Linux libs, non-root user, single Uvicorn worker running `alembic upgrade head` first), `.dockerignore`, and `render.yaml` (`healthCheckPath: /api/v1/health/live`). See [DEPLOYMENT_GUIDE.md](./DEPLOYMENT_GUIDE.md).
