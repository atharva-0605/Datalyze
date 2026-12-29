# Datalyze AI — Database Schema

Datalyze AI uses **SQLAlchemy 2.0 Async ORM** with **Alembic** versioned, non-destructive schema migrations.

## Database Configuration Status

| Engine | Driver / Dialect | Status |
|---|---|---|
| **SQLite** | `sqlite+aiosqlite:///./datalyze.db` | **Verified locally** (development & regression tests) |
| **PostgreSQL** | `postgresql+asyncpg://...` | **Compatible (unverified runtime)** — `postgres://` and `postgresql://` URLs are automatically normalized to `postgresql+asyncpg://` in `backend/app/core/database.py`; live PostgreSQL runtime testing is pending deployment staging |

Silent fallback between databases is disabled: invalid or empty `DATABASE_URL` values fail fast at startup.

## Tables & Relationships

### Identity, Workspaces & Access Control

| Table | Model | Key Columns & Foreign Keys | Notes |
|---|---|---|---|
| `users` | `User` | `id` (PK), `email` (unique), `hashed_password`, `default_workspace_id` → `workspaces.id` (`SET NULL`) | Passwords hashed with `bcrypt` |
| `workspaces` | `Workspace` | `id` (PK), `name`, `owner_id` → `users.id` (`SET NULL`) | Tenant boundary root |
| `workspace_memberships` | `WorkspaceMembership` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`), `user_id` → `users.id` (`CASCADE`), `role` (`owner`/`admin`/`analyst`/`viewer`) | Supports multi-workspace users with independent roles |
| `workspace_invitations` | `WorkspaceInvitation` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`), `invited_by_id` → `users.id` (`SET NULL`), `accepted_by_id` → `users.id` (`SET NULL`), `email`, `role`, `token_hash`, `expires_at`, `revoked_at` | Single-use, expiring invitations bound to email & role |

### Datasets, Widgets, Templates & Schema Mappings

| Table | Model | Key Columns & Foreign Keys | Notes |
|---|---|---|---|
| `datasets` | `Dataset` | `id` (PK), `uuid` (unique), `workspace_id` → `workspaces.id` (`CASCADE`), `uploaded_by_id` → `users.id` (`SET NULL`), `template_id` → `templates.id` (`SET NULL`), `filename`, `storage_path`, `row_count`, `health_score`, `health_report` (JSON) | Distinguishes original uploads from cleaned copies (`healed_` prefix) |
| `templates` | `Template` | `id` (PK), `key`, `name`, `description`, `file_path` | Catalog of clearly labelled `Sample / Demo` datasets |
| `widgets` | `Widget` | `id` (PK), `uuid`, `workspace_id` → `workspaces.id` (`CASCADE`), `dataset_uuid`, `title`, `chart_type`, `x_axis_column`, `y_axis_column`, `filters_json`, `layout_order` | Database-persisted custom dashboard charts |
| `schema_mappings` | `SchemaMapping` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`) | Optional template-specific column mappings |

### Analytics, Drift, Insights & Conversation Persistence

| Table | Model | Key Columns & Foreign Keys | Notes |
|---|---|---|---|
| `dataset_fingerprints` | `DatasetFingerprint` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`), `upload_id`, `column_name`, `mean_value`, `std_dev_value`, `cardinality`, `drift_status`, `p_value`, `created_at` | Historical drift monitoring records |
| `anomaly_explanations` | `AnomalyExplanation` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`) | Persisted structured anomaly review records |
| `insights` | `Insight` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`), `upload_id`, `narrative_text`, `source_type`, `created_at` | AI/deterministic narrative insight archive |
| `analyst_chat_sessions` | `AnalystChatSession` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`), `user_id` → `users.id` (`SET NULL`), `session_id`, `dataset_uuid`, `role`, `content`, `created_at` | Scoped multi-turn AI Analyst conversation context |
| `canvas_comments` | `CanvasComment` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`) | Persisted collaborative canvas comments |

### Reports, Integrations & Delivery Audit

| Table | Model | Key Columns & Foreign Keys | Notes |
|---|---|---|---|
| `reports` | `Report` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`), `dataset_uuid`, `report_type`, `title`, `status`, `file_path`, `created_at` | Canonical report archive (`PDF`, `HTML`, `PPTX`, `XLSX`) |
| `executive_reports` | `ExecutiveReport` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`) | Preserved legacy report metadata table (no destructive drop) |
| `report_share_links` | `ReportShareLink` | `id` (PK), `report_id` → `reports.id` (`CASCADE`), `workspace_id` → `workspaces.id` (`CASCADE`), `created_by_id` → `users.id` (`SET NULL`), `token_hash`, `expires_at`, `revoked_at` | Preserved historical table; public sharing endpoints return `410 Gone` |
| `integrations` | `Integration` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`), `type`, `config`, `is_active` | Workspace-scoped email digest settings (secrets masked in API) |
| `digest_delivery_logs` | `DigestDeliveryLog` | `id` (PK), `workspace_id` → `workspaces.id` (`CASCADE`), `triggered_by_id` → `users.id` (`SET NULL`), `recipient`, `status`, `created_at` | Tracks manual email digest sends & enforces 10-minute duplicate guard |

## Workspace Isolation Model

- Every tenant-owned table includes a `workspace_id` foreign key with `ON DELETE CASCADE` on the workspace root.
- User references on historical records (`datasets.uploaded_by_id`, `analyst_chat_sessions.user_id`, `digest_delivery_logs.triggered_by_id`) use `ON DELETE SET NULL` to avoid unintended data loss when a user is removed.
- All API lookups filter strictly by both the resource identifier **and** the server-verified `access.workspace_id`.

## Alembic Migration History (`backend/alembic/versions/`)

| Revision | Description |
|---|---|
| `0001_baseline_and_membership` | Safe baseline schema and `workspace_memberships` / invitation foundation |
| `0002_phase_2_2_persistence` | Persistence enhancements for widgets, datasets, reports, and indexes |
| `0003_phase_3_3_chat_context` | Conversation context fields on `analyst_chat_sessions` |
| `0004_phase_3_4_sharing_and_digests` | Adds `report_share_links` and `digest_delivery_logs` tables |

Run migrations safely from `backend/`:

```bash
alembic upgrade head
```

> The legacy destructive `backend/run_migration.py` script has been permanently retired and exits with status `1` if executed, directing users to `alembic upgrade head`. Startup initialization (`backend/app/database_init.py`) is strictly non-destructive and idempotent.
