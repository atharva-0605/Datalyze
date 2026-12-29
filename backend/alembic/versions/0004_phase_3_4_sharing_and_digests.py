"""Phase 3.4 report share links and digest delivery logs tables.

Revision ID: 0004_phase_3_4_sharing_and_digests
Revises: 0003_phase_3_3_chat_context
Create Date: 2026-12-27
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0004_phase_3_4_sharing_and_digests"
down_revision = "0003_phase_3_3_chat_context"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    tables = set(inspect(conn).get_table_names())

    if "report_share_links" not in tables:
        op.create_table(
            "report_share_links",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("report_id", sa.Integer(), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
            sa.Column("token_prefix", sa.String(length=12), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("access_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_report_share_links_report_id", "report_share_links", ["report_id"])
        op.create_index("ix_report_share_links_workspace_id", "report_share_links", ["workspace_id"])
        op.create_index("ix_report_share_links_token_hash", "report_share_links", ["token_hash"], unique=True)
        op.create_index("ix_report_share_links_expires_at", "report_share_links", ["expires_at"])

    if "digest_delivery_logs" not in tables:
        op.create_table(
            "digest_delivery_logs",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
            sa.Column("triggered_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("recipient_email", sa.String(length=255), nullable=False),
            sa.Column("frequency", sa.String(length=32), nullable=False, server_default="Manual"),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("content_hash", sa.String(length=64), nullable=False),
            sa.Column("error_summary", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_digest_delivery_logs_workspace_id", "digest_delivery_logs", ["workspace_id"])
        op.create_index("ix_digest_delivery_logs_content_hash", "digest_delivery_logs", ["content_hash"])
        op.create_index("ix_digest_delivery_logs_created_at", "digest_delivery_logs", ["created_at"])


def downgrade() -> None:
    # Non-destructive policy: retain share history and delivery audit logs.
    pass
