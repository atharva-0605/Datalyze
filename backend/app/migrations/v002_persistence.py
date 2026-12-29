"""Non-destructive, idempotent v002 persistence migration helper for app startup and tests."""
import logging
from datetime import datetime, timezone
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine

logger = logging.getLogger("app.migrations.v002")

MIGRATION_VERSION = "002_phase_2_2_persistence"


def _apply_sync(sync_conn) -> bool:
    tables = set(inspect(sync_conn).get_table_names())

    def cols(table: str) -> set[str]:
        return {c["name"] for c in inspect(sync_conn).get_columns(table)}

    def idxs(table: str) -> set[str]:
        return {i["name"] for i in inspect(sync_conn).get_indexes(table)}

    def add_col(table: str, name: str, ddl: str) -> None:
        if table in tables and name not in cols(table):
            sync_conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl};"))

    def add_idx(table: str, name: str, cols_sql: str) -> None:
        if table in tables and name not in idxs(table):
            sync_conn.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols_sql});"))

    add_col("datasets", "template_id", "INTEGER")
    add_col("datasets", "template_key", "VARCHAR(100)")
    add_idx("datasets", "ix_datasets_template_id", "template_id")
    add_idx("datasets", "ix_datasets_created_at", "created_at")

    add_col("widgets", "dataset_uuid", "VARCHAR(36)")
    add_col("widgets", "filters_json", "VARCHAR(2000)")
    add_col("widgets", "position_x", "INTEGER")
    add_col("widgets", "position_y", "INTEGER")
    add_col("widgets", "width", "INTEGER")
    add_col("widgets", "height", "INTEGER")
    add_col("widgets", "layout_order", "INTEGER NOT NULL DEFAULT 0")
    add_idx("widgets", "ix_widgets_dataset_uuid", "dataset_uuid")

    add_col("reports", "dataset_uuid", "VARCHAR(36)")
    add_col("reports", "report_type", "VARCHAR(32) NOT NULL DEFAULT 'PDF'")
    add_col("reports", "title", "VARCHAR(255)")
    add_col("reports", "status", "VARCHAR(32) NOT NULL DEFAULT 'completed'")
    add_idx("reports", "ix_reports_dataset_uuid", "dataset_uuid")
    add_idx("reports", "ix_reports_created_at", "created_at")

    if "reports" in tables and "executive_reports" in tables:
        legacy_rows = sync_conn.execute(
            text("SELECT workspace_id, file_path, created_at FROM executive_reports;")
        ).all()
        for ws_id, fp, created_at in legacy_rows:
            norm_fp = str(fp or "").replace("\\", "/")
            if isinstance(created_at, str):
                try:
                    parsed_ts = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                    if parsed_ts.tzinfo is None:
                        parsed_ts = parsed_ts.replace(tzinfo=timezone.utc)
                except ValueError:
                    parsed_ts = datetime.now(timezone.utc)
            elif isinstance(created_at, datetime):
                parsed_ts = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
            else:
                parsed_ts = datetime.now(timezone.utc)
            ts_param = parsed_ts.isoformat() if sync_conn.dialect.name == "sqlite" else parsed_ts
            exists = sync_conn.execute(
                text("SELECT 1 FROM reports WHERE workspace_id = :w AND file_path = :fp;"),
                {"w": ws_id, "fp": norm_fp},
            ).first()
            if exists is None:
                sync_conn.execute(
                    text(
                        "INSERT INTO reports (workspace_id, report_type, title, status, file_path, created_at) "
                        "VALUES (:w, 'PPTX', 'Migrated Executive Report', 'completed', :fp, :ts);"
                    ),
                    {"w": ws_id, "fp": norm_fp, "ts": ts_param},
                )

    if "templates" in tables:
        for tid, sp in sync_conn.execute(text("SELECT id, sample_csv_path FROM templates;")).all():
            if sp and "\\" in sp:
                sync_conn.execute(
                    text("UPDATE templates SET sample_csv_path = :p WHERE id = :id;"),
                    {"p": sp.replace("\\", "/"), "id": tid},
                )

    sync_conn.execute(
        text(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version TEXT PRIMARY KEY, "
            "applied_at TEXT NOT NULL"
            ");"
        )
    )
    if sync_conn.execute(
        text("SELECT 1 FROM schema_migrations WHERE version = :v;"),
        {"v": MIGRATION_VERSION},
    ).first() is None:
        sync_conn.execute(
            text("INSERT INTO schema_migrations (version, applied_at) VALUES (:v, :ts);"),
            {"v": MIGRATION_VERSION, "ts": datetime.now(timezone.utc).isoformat()},
        )
        logger.info(f"Applied non-destructive migration {MIGRATION_VERSION}.")
        return True
    return False


async def run_v002_migration(engine: AsyncEngine) -> bool:
    async with engine.begin() as conn:
        return await conn.run_sync(_apply_sync)
