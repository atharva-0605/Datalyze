"""Minimal versioned, non-destructive migration runner for workspace memberships & invitations."""
import logging
from datetime import datetime, timezone
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models.base import Base
from app.models.user import User  # noqa: F401
from app.models.workspace import WorkspaceMembership, WorkspaceInvitation  # noqa: F401

logger = logging.getLogger("app.migrations.v001")

MIGRATION_VERSION = "001_workspace_membership_and_invitations"

LEGACY_ROLE_MAP = {
    "owner": "owner",
    "admin": "admin",
    "manager": "analyst",
    "analyst": "analyst",
    "viewer": "viewer",
}


async def run_v001_migration(engine: AsyncEngine) -> bool:
    """
    Applies v001 idempotently without deleting or resetting any existing user data.
    Backfills verified workspace memberships only where relationships are explicit.
    Returns True if applied now, False if already recorded.
    """
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version TEXT PRIMARY KEY, "
                "applied_at TEXT NOT NULL"
                ");"
            )
        )
        # Ensure new tables exist regardless of version record
        await conn.run_sync(
            lambda sync_conn: Base.metadata.create_all(
                sync_conn,
                tables=[WorkspaceMembership.__table__, WorkspaceInvitation.__table__],
                checkfirst=True,
            )
        )

        existing = await conn.execute(
            text("SELECT 1 FROM schema_migrations WHERE version = :v;"),
            {"v": MIGRATION_VERSION},
        )
        if existing.first() is not None:
            return False

        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        ts_param = now_iso if conn.dialect.name == "sqlite" else now_dt

        # 1. Verified owners: workspace.owner_id points to an existing user
        owner_rows = await conn.execute(
            text(
                "SELECT w.id, w.owner_id FROM workspaces w "
                "INNER JOIN users u ON u.id = w.owner_id "
                "WHERE w.owner_id IS NOT NULL;"
            )
        )
        owner_pairs = set()
        for ws_id, owner_id in owner_rows.all():
            owner_pairs.add((ws_id, owner_id))
            exists = await conn.execute(
                text(
                    "SELECT 1 FROM workspace_memberships "
                    "WHERE workspace_id = :w AND user_id = :u;"
                ),
                {"w": ws_id, "u": owner_id},
            )
            if exists.first() is None:
                await conn.execute(
                    text(
                        "INSERT INTO workspace_memberships (workspace_id, user_id, role, created_at) "
                        "VALUES (:w, :u, 'owner', :ts);"
                    ),
                    {"w": ws_id, "u": owner_id, "ts": ts_param},
                )

        # 2. Existing non-owner workspace associations (NEVER grant owner implicitly)
        member_rows = await conn.execute(
            text(
                "SELECT u.workspace_id, u.id, u.role FROM users u "
                "INNER JOIN workspaces w ON w.id = u.workspace_id "
                "WHERE u.workspace_id IS NOT NULL;"
            )
        )
        for ws_id, user_id, legacy_role in member_rows.all():
            if (ws_id, user_id) in owner_pairs:
                continue
            mapped_role = LEGACY_ROLE_MAP.get(str(legacy_role or "").lower(), "viewer")
            if mapped_role == "owner":
                mapped_role = "viewer"
            exists = await conn.execute(
                text(
                    "SELECT 1 FROM workspace_memberships "
                    "WHERE workspace_id = :w AND user_id = :u;"
                ),
                {"w": ws_id, "u": user_id},
            )
            if exists.first() is None:
                await conn.execute(
                    text(
                        "INSERT INTO workspace_memberships (workspace_id, user_id, role, created_at) "
                        "VALUES (:w, :u, :r, :ts);"
                    ),
                    {"w": ws_id, "u": user_id, "r": mapped_role, "ts": ts_param},
                )

        await conn.execute(
            text("INSERT INTO schema_migrations (version, applied_at) VALUES (:v, :ts);"),
            {"v": MIGRATION_VERSION, "ts": now_iso},
        )
        logger.info(f"Applied non-destructive migration {MIGRATION_VERSION}.")
        return True
