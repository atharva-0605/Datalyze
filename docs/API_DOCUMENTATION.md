# Datalyze AI — API Documentation

Base prefix: `/api/v1` (configured via `API_V1_STR`).  
Protected endpoints require:
- `Authorization: Bearer <jwt_token>`
- `X-Workspace-ID: <workspace_db_id>` (for workspace-scoped resources)

Role tiers:
- **Public:** Unauthenticated
- **All Members:** `viewer`, `analyst`, `admin`, `owner`
- **Analyst+:** `analyst`, `admin`, `owner`
- **Admin+:** `admin`, `owner`
- **Owner:** `owner`

## Health & System

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/v1/health` | Public | Application, database, and cached Groq AI connectivity status |

## Authentication (`/api/v1/auth`)

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/auth/register` | Public | Atomically creates user, owned workspace, and Owner membership (rate-limited; client-supplied roles ignored) |
| `POST` | `/auth/login` | Public | Verifies credentials and returns `HS256` JWT Bearer token |
| `GET` | `/auth/me` | JWT | Returns authenticated user profile |
| `GET` | `/auth/admin-only` | Role guard | Administrative role verification endpoint |
| `GET` | `/auth/manager-only` | Role guard | Manager/Owner role verification endpoint |

## Workspaces & Invitations (`/api/v1/workspaces`)

| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/workspaces/` | JWT | Lists authorized workspaces and caller's role in each |
| `POST` | `/workspaces/` | JWT | Creates a new workspace with caller as `owner` |
| `PUT` | `/workspaces/{workspace_id}` | Admin+ | Renames workspace |
| `DELETE` | `/workspaces/{workspace_id}` | Owner | Deletes workspace |
| `POST` | `/workspaces/{workspace_id}/transfer-ownership` | Owner | Transfers ownership to an existing member |
| `GET` | `/workspaces/{workspace_id}/members` | All Members | Lists workspace members and roles |
| `PATCH` | `/workspaces/{workspace_id}/members/{user_id}/role` | Owner / Admin | Updates member role (prevents removing last owner) |
| `DELETE` | `/workspaces/{workspace_id}/members/{user_id}` | Owner / Admin | Removes member (protects last owner) |
| `POST` | `/workspaces/{workspace_id}/invites` | Admin+ | Creates expiring, single-use invitation bound to email & role (raw token returned once) |
| `GET` | `/workspaces/{workspace_id}/invites` | Admin+ | Lists pending invitations (without raw tokens) |
| `DELETE` | `/workspaces/{workspace_id}/invites/{invitation_id}` | Admin+ | Revokes pending invitation |
| `POST` | `/workspaces/invitations/accept` | JWT | Accepts invitation matching authenticated recipient email |

## Datasets, Quality & Cleaning (`/api/v1/datasets`)

| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/datasets/config` | All Members | Returns supported file extensions and `MAX_UPLOAD_SIZE_MB` |
| `POST` | `/datasets/upload` | Analyst+ | Uploads and validates CSV/XLSX/XLS/JSON, infers schema, computes quality score, stores original file |
| `GET` | `/datasets/` | All Members | Lists workspace datasets |
| `GET` | `/datasets/{dataset_uuid}` | All Members | Returns dataset metadata and health report |
| `POST` | `/datasets/{dataset_uuid}/heal` | Analyst+ | Applies user-selected cleaning options and creates a separate cleaned copy |
| `GET` | `/datasets/{dataset_uuid}/records` | All Members | Returns dataset records with total/returned row metadata |
| `GET` | `/datasets/{dataset_id}/download` | All Members | Downloads immutable original dataset file |
| `GET` | `/datasets/{dataset_id}/download-healed` | All Members | Downloads cleaned copy file |
| `GET` | `/datasets/{dataset_uuid}/ai-summary` | All Members | Generates grounded AI (or deterministic) dataset summary |
| `GET` | `/datasets/{dataset_uuid}/anomaly-explanations` | All Members | Returns statistical + AI-assisted anomaly root-cause findings |
| `POST` | `/datasets/{dataset_uuid}/nlp-query` | All Members | Runs single-turn natural-language dataset query |

## Statistical Analytics & ML (`/api/v1/analytics`)

| Method | Path | Role | Description |
|---|---|---|---|
| `POST` | `/analytics/stats` | All Members | Full-dataset KPIs, filters, grouping, time granularity, and Pearson correlations |
| `POST` | `/analytics/distribution` | All Members | Numeric histogram bins or categorical frequency counts |
| `POST` | `/analytics/drift/compare` | All Members | Explicit baseline-vs-current drift test (`KS` / Chi-square / `TVD`) |
| `POST` | `/analytics/forecast` | Analyst+ | Chronological time-series forecast, naive baseline comparison (`MAE`/`RMSE`/`MAPE`), and what-if scenario |
| `POST` | `/analytics/cluster` | Analyst+ | Reproducible scaled K-Means clustering, silhouette score, and 2D PCA projection |
| `POST` | `/analytics/narrate` | Analyst+ | Generates and deduplicates narrative insight from verified statistics |

## Conversational AI Analyst (`/api/v1/query`)

| Method | Path | Role | Description |
|---|---|---|---|
| `POST` | `/query/chat` | All Members | Multi-turn dataset-grounded Q&A (`session_id`, `dataset_uuid`, `message`) |
| `GET` | `/query/history` | All Members | Retrieves scoped conversation history |
| `DELETE` | `/query/history` | All Members | Clears conversation history for a dataset session |
| `GET` | `/query/sessions` | All Members | Lists chat sessions for the active workspace/dataset |
| `GET` | `/query/suggestions` | All Members | Returns schema-aware suggested analytical questions |

## Dashboard, Widgets & Templates

| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/widgets/` | All Members | Lists persisted custom widgets |
| `POST` | `/widgets/` | Analyst+ | Creates persistent custom widget |
| `GET` | `/widgets/{widget_uuid}` | All Members | Fetches widget configuration |
| `PUT` | `/widgets/{widget_uuid}` | Analyst+ | Updates widget configuration |
| `DELETE` | `/widgets/{widget_uuid}` | Analyst+ | Deletes widget |
| `GET` | `/dashboard/download-csv` | All Members | Downloads dataset as CSV |
| `GET` | `/dashboard/export-excel` | All Members | Formula-safe Excel workbook export |
| `POST` | `/dashboard/export-interactive-html` | All Members | Exports self-contained offline interactive HTML dashboard |
| `GET` | `/templates/` | All Members | Lists labelled `Sample / Demo` templates |
| `POST` | `/templates/{template_id}/clone` | Analyst+ | Clones sample dataset into authorized workspace |
| `POST` | `/schema/preview-headers` | Analyst+ | Previews headers of uploaded tabular file |
| `POST` | `/schema/analyze` | Analyst+ | Analyzes column mappings |
| `POST` | `/schema/confirm` | Analyst+ | Persists user-confirmed schema mapping |

## Drift History, Insights & Reports

| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/workspace/{workspace_id}/drift-history` | All Members | Lists persisted drift fingerprint logs |
| `GET` | `/insights/` | All Members | Lists workspace insights |
| `GET` | `/insights/{insight_id}` | All Members | Fetches single authorized insight |
| `GET` | `/insights/reports` | All Members | Lists legacy executive reports metadata |
| `POST` | `/insights/generate-report` | Analyst+ | Triggers summary insight/report generation |
| `GET` | `/reports/` | All Members | Lists canonical archived reports |
| `POST` | `/reports/generate` | Analyst+ | Generates PDF (or labelled HTML fallback) report and archives it |
| `GET` | `/reports/{report_id}/download` | All Members | Downloads archived report artifact |
| `DELETE` | `/reports/{report_id}` | Analyst+ | Deletes archived report record and file |
| `GET` | `/reports/export-bi` | All Members | Exports Power BI template (`.pbix`) or formula-safe `.xlsx` fallback |
| `POST` | `/reports/generate-presentation` | Analyst+ | Generates and archives PowerPoint (`.pptx`) presentation deck |

> **Disabled Public Sharing Endpoints:** `POST /reports/{report_id}/share`, `GET /reports/{report_id}/shares`, `DELETE /reports/{report_id}/shares/{share_id}`, `GET /reports/public/{token}`, and `GET /reports/public/{token}/download` are permanently disabled and return **`410 Gone`** (`"Public report sharing has been disabled."`). Unauthenticated calls to auth-protected share management routes return `401`; Viewer write attempts return `403`.

## Digest & Integrations (`/api/v1/digest`, `/api/v1/integrations`)

| Method | Path | Role | Description |
|---|---|---|---|
| `GET` | `/digest/` | All Members | Read-only activity summary (idempotent; does not mutate login timestamps) |
| `GET` | `/integrations/` | All Members | Lists workspace integrations with masked secrets |
| `POST` | `/integrations/` | Admin+ | Saves email digest configuration (SSRF-validated for legacy webhook entries) |
| `POST` | `/integrations/{integration_id}/toggle` | Admin+ | Enables/disables integration |
| `POST` | `/integrations/{integration_id}/test` | Admin+ | Tests live SMTP TLS login and authentication |
| `GET` | `/integrations/smtp-status` | All Members | Reports sanitized SMTP configuration state |
| `POST` | `/integrations/trigger-digest` | Admin+ | Sends manual email digest (10-minute duplicate guard per recipient) |

## WebSocket Authentication & Events

1. Request a short-lived ticket: `POST /api/v1/ws/ticket` (requires JWT + `X-Workspace-ID`). Returns a single-use opaque ticket valid for **`30s`**.
2. Connect: `ws://<host>/api/v1/ws/canvas/{workspace_id}?ticket=<opaque_ticket>`.
3. Server validates origin against `ALLOWED_ORIGINS`, consumes the ticket, and derives user identity and role server-side.
4. **Supported Events:**
   - `CURSOR_MOVE` (all authorized roles)
   - `SLIDER_TICK` (`analyst`, `admin`, `owner`)
   - `PIN_COMMENT` (`analyst`, `admin`, `owner`, max 500 chars, persisted in `canvas_comments`)

## Standard Error Codes

- `400 Bad Request` — Invalid columns, incompatible aggregations, malformed files, or insufficient data.
- `401 Unauthorized` — Missing, expired, or invalid JWT token.
- `403 Forbidden` — Insufficient workspace role permission.
- `404 Not Found` — Resource does not exist or belongs to another workspace (prevents enumeration).
- `410 Gone` — Disabled public report sharing endpoints.
- `413 Payload Too Large` — File exceeds `MAX_UPLOAD_SIZE_MB`.
- `429 Too Many Requests` — Rate limit or duplicate-digest guard triggered.
- `503 Service Unavailable` — External AI (Groq) or SMTP service unavailable/unconfigured.
