"""Phase 2.2 persistence columns, canonical reports consolidation, template path normalization, and indexes.

Revision ID: 0002_phase_2_2_persistence
Revises: 0001_baseline_and_membership
Create Date: 2026-12-27
"""
from datetime import datetime, timezone
from alembic import op
from sqlalchemy import inspect, text

revision = "0002_phase_2_2_persistence"
down_revision = "0001_baseline_and_membership"
branch_labels = None
depends_on = None


def _col_names(conn, table: str) -> set[str]:
    return {col["name"] for col in inspect(conn).get_columns(table)}


def _idx_names(conn, table: str) -> set[str]:
    return {idx["name"] for idx in inspect(conn).get_indexes(table)}


def _add_column_if_missing(conn, table: str, col_name: str, col_ddl: str) -> None:
    if col_name not in _col_names(conn, table):
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl};"))


def _add_index_if_missing(conn, table: str, idx_name: str, cols_sql: str) -> None:
    if idx_name not in _idx_names(conn, table):
        conn.execute(text(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {table} ({cols_sql});"))


def upgrade() -> None:
    conn = op.get_bind()
    tables = set(inspect(conn).get_table_names())

    # 1. datasets: template association columns
    if "datasets" in tables:
        _add_column_if_missing(conn, "datasets", "template_id", "INTEGER")
        _add_column_if_missing(conn, "datasets", "template_key", "VARCHAR(100)")
        _add_index_if_missing(conn, "datasets", "ix_datasets_template_id", "template_id")
        _add_index_if_missing(conn, "datasets", "ix_datasets_created_at", "created_at")

    # 2. widgets: dataset association, filters, and layout geometry
    if "widgets" in tables:
        _add_column_if_missing(conn, "widgets", "dataset_uuid", "VARCHAR(36)")
        _add_column_if_missing(conn, "widgets", "filters_json", "VARCHAR(2000)")
        _add_column_if_missing(conn, "widgets", "position_x", "INTEGER")
        _add_column_if_missing(conn, "widgets", "position_y", "INTEGER")
        _add_column_if_missing(conn, "widgets", "width", "INTEGER")
        _add_column_if_missing(conn, "widgets", "height", "INTEGER")
        _add_column_if_missing(conn, "widgets", "layout_order", "INTEGER NOT NULL DEFAULT 0")
        _add_index_if_missing(conn, "widgets", "ix_widgets_dataset_uuid", "dataset_uuid")

    # 3. Canonical reports table metadata + non-destructive backfill from executive_reports
    if "reports" in tables:
        _add_column_if_missing(conn, "reports", "dataset_uuid", "VARCHAR(36)")
        _add_column_if_missing(conn, "reports", "report_type", "VARCHAR(32) NOT NULL DEFAULT 'PDF'")
        _add_column_if_missing(conn, "reports", "title", "VARCHAR(255)")
        _add_column_if_missing(conn, "reports", "status", "VARCHAR(32) NOT NULL DEFAULT 'completed'")
        _add_index_if_missing(conn, "reports", "ix_reports_dataset_uuid", "dataset_uuid")
        _add_index_if_missing(conn, "reports", "ix_reports_created_at", "created_at")

        if "executive_reports" in tables:
            legacy_rows = conn.execute(
                text("SELECT workspace_id, file_path, created_at FROM executive_reports;")
            ).all()
            for ws_id, fp, created_at in legacy_rows:
                norm_fp = str(fp or "").replace("\\", "/")
                exists = conn.execute(
                    text("SELECT 1 FROM reports WHERE workspace_id = :w AND file_path = :fp;"),
                    {"w": ws_id, "fp": norm_fp},
                ).first()
                if exists is None:
                    conn.execute(
                        text(
                            "INSERT INTO reports (workspace_id, report_type, title, status, file_path, created_at) "
                            "VALUES (:w, 'PPTX', 'Migrated Executive Report', 'completed', :fp, :ts);"
                        ),
                        {"w": ws_id, "fp": norm_fp, "ts": created_at},
                    )

    # 4. Normalize legacy Windows backslashes in templates.sample_csv_path
    if "templates" in tables:
        for tid, sp in conn.execute(text("SELECT id, sample_csv_path FROM templates;")).all():
            if sp and "\\" in sp:
                conn.execute(
                    text("UPDATE templates SET sample_csv_path = :p WHERE id = :id;"),
                    {"p": sp.replace("\\", "/"), "id": tid},
                )

    # 5. Record migration history marker (never drop executive_reports)
    conn.execute(
        text(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version TEXT PRIMARY KEY, "
            "applied_at TEXT NOT NULL"
            ");"
        )
    )
    if conn.execute(
        text("SELECT 1 FROM schema_migrations WHERE version = '002_phase_2_2_persistence';")
    ).first() is None:
        conn.execute(
            text(
                "INSERT INTO schema_migrations (version, applied_at) "
                "VALUES ('002_phase_2_2_persistence', :ts);"
            ),
            {"ts": datetime.now(timezone.utc).isoformat()},
        )


def downgrade() -> None:
    # Non-destructive policy: retain columns and migrated records.
    pass
