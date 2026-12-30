# Technical Details

## Ingestion, Quality Scoring & Cleaning

Implemented in `backend/app/services/ingestion.py` and `backend/app/services/doctor.py`:

- **Formats & validation:** `.csv`, `.xlsx`, `.xls`, and `.json` with extension allowlist, empty-file rejection, magic-byte/archive verification (`.xlsx` OpenXML zip, `.xls` OLE2 header, binary-null check for text), and `MAX_UPLOAD_SIZE_MB` enforcement (`25 MB` in production).
- **Robust parsing:** CSV encoding fallback (`utf-8-sig`, `utf-8`, `cp1252`, `latin-1`), delimiter sniffing (`,`, `;`, `\t`, `|`), explicit multi-sheet Excel selection, duplicate-header disambiguation (`_dup2`), and domain-independent type inference (`numeric`, `categorical`, `boolean`, `datetime`, `text`).
- **Weighted Data Quality Score (`0–100`):**
  ```text
  completeness = max(0, 100 × (1 − missing_ratio))    [weight: 0.45]
  uniqueness   = max(0, 100 × (1 − duplicate_ratio))  [weight: 0.25]
  consistency  = max(0, 100 × (1 − mismatch_ratio))   [weight: 0.30]
  health_score = round(0.45 × completeness + 0.25 × uniqueness + 0.30 × consistency, 2)
  ```
- **Non-destructive cleaning:** Statistical outliers and negative numeric values are flagged only — never silently dropped. Cleaning writes a separate versioned copy (`healed_` prefix) while preserving the original upload immutably, with actual before/after diffs (`VisualDiff`).

## Analytics, ML, Drift & Exports

- **Statistical analytics (`analytics_engine.py`, `api/analytics.py`):** Full-dataset `sum`, `mean`, `median`, `count`, `distinct_count`, `min`, `max`, and `std`; categorical and datetime grouping (`day`/`week`/`month`/`year`); filtering (`eq`, `in`, `range`, `date_range`); histograms; Pearson correlations. Missing values are never coerced to `0`.
- **ML (`ml_engine.py`):** Chronological time-series forecasting vs. a naive baseline (`MAE`, `RMSE`, conditional `MAPE`); scaled `KMeans` clustering with reproducible `silhouette_score` (capped at `SILHOUETTE_MAX_SAMPLES=1000` to prevent `O(n²)` memory spikes) and 2D `PCA` visualization.
- **Drift monitor (`drift_monitor.py`):** Compares baseline vs. current datasets via `ks_2samp` (numeric) and `chi2_contingency` + `TVD` (categorical), handling `INCOMPATIBLE` types, `INSUFFICIENT_DATA` (`< 5` rows), and `Partially Comparable` schemas.
- **Reports & exports:** `WeasyPrint` PDF (with clearly labelled HTML fallback), `python-pptx` decks with headless `matplotlib` charts, formula-injection-safe `openpyxl` `.xlsx` workbooks (`excel_safety.py`), Power BI `.pbix` template export (`Datalyze_Presentation_Master.pbix`), and self-contained offline interactive HTML dashboards with cross-filtering and zero CDN dependencies.

## Grounded AI Analyst

Implemented in `backend/app/core/ai_engine.py`, `chat_copilot.py`, `insights.py`, and `root_cause_engine.py`:

- Calls Groq Cloud (`openai/gpt-oss-20b` over HTTPS) with **scoped analytics context only**: column schema metadata, up to `6` recent chat turns, and verified backend aggregates/limitations — never raw dataset dumps or credentials.
- Two-step grounding: LLM emits a structured JSON intent → strict server-side allowlist validates columns, types, operators, and aggregations → Python/Pandas computes every number → explanation cites only verified results.
- Zero arbitrary SQL, Python, or shell execution. Provider failures return truthful error states and deterministic fallbacks without storing errors as successful answers.

## Database, Migrations & Cloud Storage

- **ORM & migrations:** SQLAlchemy 2.0 async + Alembic (`0001–0005`), supporting local SQLite (`aiosqlite`) and **Neon PostgreSQL** (`postgresql+asyncpg://` with verified `TLSv1.3`, `pool_size=3`, `max_overflow=2`, `pool_recycle=300s`). `ENV=production` rejects SQLite and `sslmode=disable`. `alembic_version.version_num` is widened to `VARCHAR(64)` on PostgreSQL.
- **Key tables (21 total after `0005`):**
  - Identity & access: `users`, `workspaces`, `workspace_memberships`, `workspace_invitations`
  - Data & UI: `datasets`, `templates`, `widgets`, `schema_mappings`
  - Analytics & AI: `dataset_fingerprints`, `anomaly_explanations`, `insights`, `analyst_chat_sessions`, `canvas_comments`
  - Reports & ops: `reports` (includes exact `file_size`), `executive_reports` (legacy preserved), `report_share_links` (legacy preserved; endpoints return `410 Gone`), `integrations`, `digest_delivery_logs`, `pending_storage_cleanups`
  - Tracking: `alembic_version`, `schema_migrations`
- **Object storage (`object_storage.py`):** Unified `local` and private `supabase` backends via `httpx` with `1 MiB` streaming chunks and guaranteed temp-file cleanup. Modern `sb_secret_` keys are sent exclusively in the `apikey` header (never as JWTs) and redacted from logs. Bundled sample CSVs (`backend/storage/templates/`) remain local and read-only until cloned into a workspace.
- **Quotas & durable cleanup:** `check_workspace_storage_quota()` enforces `MAX_WORKSPACE_STORAGE_MB` (`50 MB`) and `MAX_GLOBAL_STORAGE_MB` (`800 MB`) using exact `datasets.file_size` + `reports.file_size`, serialized with `asyncio.Lock` + PostgreSQL `pg_advisory_xact_lock(6160001)`. Failed remote deletions are recorded idempotently in `pending_storage_cleanups` for safe retry via `retry_pending_cleanups_db()`.
- **Legacy migration safety:** `backend/app/migrations/v001_workspace_membership.py` and `v002_persistence.py` remain active idempotent startup helpers; `backend/run_migration.py` is intentionally retired and exits `1` if executed.

## Security Controls

- **Authentication & RBAC:** `bcrypt` password hashing (`passlib`), mandatory strong `SECRET_KEY` (`≥ 32` chars) for `HS256` JWTs, atomic registration ignoring client-supplied roles/workspace IDs, and 4 server-enforced roles (`Owner`, `Admin`, `Analyst`, `Viewer`) with last-owner protection and expiring single-use hashed invitation tokens.
- **Tenant & file isolation:** Every tenant query filters by resource ID and verified `workspace_id` (cross-tenant probes return `404`). Storage keys block path traversal, null bytes, invalid categories, and cross-workspace access. Public unauthenticated report sharing is disabled (`410 Gone`).
- **WebSockets & logging:** `30s` single-use opaque tickets issued via `POST /api/v1/ws/ticket` (no JWTs in URLs), `Origin` checked against `ALLOWED_ORIGINS`, role-checked write events, global log redaction (`Bearer`, JWTs, tickets, `gsk_`, `sb_secret_`), and sanitized `500` responses.
- **Safe rendering & SSRF:** Frontend `SafeMarkdown` avoids `dangerouslySetInnerHTML`; legacy webhook URL checks block non-HTTPS, loopback, and private/metadata IPs. In-memory rate limiting and WS tickets assume a single-worker deployment (use Redis if scaling horizontally).
- **API documentation:** Live OpenAPI / Swagger docs are served at `/docs` when running locally.
