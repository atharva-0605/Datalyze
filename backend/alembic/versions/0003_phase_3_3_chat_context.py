"""Phase 3.3 chat session user/dataset context and grounded metadata persistence.

Revision ID: 0003_phase_3_3_chat_context
Revises: 0002_phase_2_2_persistence
Create Date: 2026-12-27
"""
from alembic import op
from sqlalchemy import inspect, text

revision = "0003_phase_3_3_chat_context"
down_revision = "0002_phase_2_2_persistence"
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
    if "analyst_chat_sessions" in tables:
        _add_column_if_missing(conn, "analyst_chat_sessions", "user_id", "INTEGER")
        _add_column_if_missing(conn, "analyst_chat_sessions", "dataset_uuid", "VARCHAR(36)")
        _add_column_if_missing(conn, "analyst_chat_sessions", "metadata_json", "JSON")
        _add_index_if_missing(conn, "analyst_chat_sessions", "ix_analyst_chat_sessions_user_id", "user_id")
        _add_index_if_missing(conn, "analyst_chat_sessions", "ix_analyst_chat_sessions_dataset_uuid", "dataset_uuid")


def downgrade() -> None:
    # Non-destructive policy: retain chat session columns and history.
    pass
