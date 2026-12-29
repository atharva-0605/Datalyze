"""Phase 6.1.6.1 exact report file_size and durable pending_storage_cleanups table.

Revision ID: 0005_phase_6_1_6_storage_and_cleanup
Revises: 0004_phase_3_4_sharing_and_digests
Create Date: 2026-12-29
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0005_phase_6_1_6_storage_and_cleanup"
down_revision = "0004_phase_3_4_sharing_and_digests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = inspect(conn)
    tables = set(inspector.get_table_names())

    if "reports" in tables:
        report_cols = {c["name"] for c in inspector.get_columns("reports")}
        if "file_size" not in report_cols:
            op.add_column("reports", sa.Column("file_size", sa.Integer(), nullable=True))

    if "pending_storage_cleanups" not in tables:
        op.create_table(
            "pending_storage_cleanups",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("workspace_id", sa.Integer(), nullable=True),
            sa.Column("object_key", sa.String(length=512), nullable=False, unique=True),
            sa.Column("is_prefix", sa.Boolean(), nullable=False, server_default=sa.text("false") if conn.dialect.name == "postgresql" else sa.text("0")),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_pending_storage_cleanups_workspace_id", "pending_storage_cleanups", ["workspace_id"])
        op.create_index("ix_pending_storage_cleanups_object_key", "pending_storage_cleanups", ["object_key"], unique=True)
        op.create_index("ix_pending_storage_cleanups_status", "pending_storage_cleanups", ["status"])


def downgrade() -> None:
    # Non-destructive policy: retain storage size metadata and cleanup audit records.
    pass
