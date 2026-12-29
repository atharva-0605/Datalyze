"""Baseline schema and v001 workspace membership backfill.

Revision ID: 0001_baseline_and_membership
Revises:
Create Date: 2026-12-27
"""
from datetime import datetime, timezone
from alembic import op
from sqlalchemy import text

from app.models.base import Base
import app.models.workspace  # noqa: F401
import app.models.user  # noqa: F401
import app.models.dataset  # noqa: F401
import app.models.widget  # noqa: F401
import app.models.anomaly  # noqa: F401
import app.models.chat_session  # noqa: F401
import app.models.canvas  # noqa: F401
import app.models.report  # noqa: F401
import app.models.monitor  # noqa: F401
import app.models.schema_mapper  # noqa: F401
import app.models.insight  # noqa: F401
import app.models.integration  # noqa: F401
import app.models.template  # noqa: F401

revision = "0001_baseline_and_membership"
down_revision = None
branch_labels = None
depends_on = None

LEGACY_ROLE_MAP = {
    "owner": "owner",
    "admin": "admin",
    "manager": "analyst",
    "analyst": "analyst",
    "viewer": "viewer",
}


def upgrade() -> None:
    conn = op.get_bind()
    # Non-destructive baseline: create only missing tables
    Base.metadata.create_all(bind=conn, checkfirst=True)

    conn.execute(
        text(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version TEXT PRIMARY KEY, "
            "applied_at TEXT NOT NULL"
            ");"
        )
    )

    already = conn.execute(
        text("SELECT 1 FROM schema_migrations WHERE version = '001_workspace_membership_and_invitations';")
    ).first()
    if already is not None:
        return

    now_iso = datetime.now(timezone.utc).isoformat()
    owner_pairs = set()

    for ws_id, owner_id in conn.execute(
        text(
            "SELECT w.id, w.owner_id FROM workspaces w "
            "INNER JOIN users u ON u.id = w.owner_id "
            "WHERE w.owner_id IS NOT NULL;"
        )
    ).all():
        owner_pairs.add((ws_id, owner_id))
        if conn.execute(
            text("SELECT 1 FROM workspace_memberships WHERE workspace_id = :w AND user_id = :u;"),
            {"w": ws_id, "u": owner_id},
        ).first() is None:
            conn.execute(
                text(
                    "INSERT INTO workspace_memberships (workspace_id, user_id, role, created_at) "
                    "VALUES (:w, :u, 'owner', :ts);"
                ),
                {"w": ws_id, "u": owner_id, "ts": now_iso},
            )

    for ws_id, user_id, legacy_role in conn.execute(
        text(
            "SELECT u.workspace_id, u.id, u.role FROM users u "
            "INNER JOIN workspaces w ON w.id = u.workspace_id "
            "WHERE u.workspace_id IS NOT NULL;"
        )
    ).all():
        if (ws_id, user_id) in owner_pairs:
            continue
        mapped_role = LEGACY_ROLE_MAP.get(str(legacy_role or "").lower(), "viewer")
        if mapped_role == "owner":
            mapped_role = "viewer"
        if conn.execute(
            text("SELECT 1 FROM workspace_memberships WHERE workspace_id = :w AND user_id = :u;"),
            {"w": ws_id, "u": user_id},
        ).first() is None:
            conn.execute(
                text(
                    "INSERT INTO workspace_memberships (workspace_id, user_id, role, created_at) "
                    "VALUES (:w, :u, :r, :ts);"
                ),
                {"w": ws_id, "u": user_id, "r": mapped_role, "ts": now_iso},
            )

    conn.execute(
        text(
            "INSERT INTO schema_migrations (version, applied_at) "
            "VALUES ('001_workspace_membership_and_invitations', :ts);"
        ),
        {"ts": now_iso},
    )


def downgrade() -> None:
    # Non-destructive policy: do not drop user tables automatically.
    pass
