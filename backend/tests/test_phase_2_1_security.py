import hashlib
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import AsyncClient, ASGITransport
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.future import select
from starlette.websockets import WebSocketDisconnect

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import Settings, settings
from app.core.database import get_db
from app.core.rate_limit import rate_limiter
from app.core.security import create_access_token, get_password_hash, verify_token
from app.main import app
from app.migrations.v001_workspace_membership import run_v001_migration
from app.models.base import Base
from app.models.canvas import CanvasComment
from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceInvitation, WorkspaceMembership


@pytest_asyncio.fixture
async def sec_env(tmp_path, monkeypatch):
    """Isolated temporary SQLite DB, storage dir, and reset rate limiter per test."""
    rate_limiter.reset()
    db_path = tmp_path / "sec_test.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"

    test_engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
    sm = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    async def override_get_db():
        async with sm() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    import app.api.v1.websocket as ws_mod
    monkeypatch.setattr(ws_mod, "AsyncSessionLocal", sm)

    try:
        yield {"engine": test_engine, "sm": sm, "storage_dir": storage_dir}
    finally:
        app.dependency_overrides.clear()
        rate_limiter.reset()
        await test_engine.dispose()


async def _register_and_login(client: AsyncClient, email: str, password: str = "StrongPass123!", ws_name: str = "WS"):
    reg = await client.post("/api/v1/auth/register", json={"email": email, "password": password, "workspace_name": ws_name})
    assert reg.status_code == 201, reg.text
    login = await client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": password},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    ws_list = await client.get("/api/v1/workspaces/", headers={"Authorization": f"Bearer {token}"})
    assert ws_list.status_code == 200
    ws_id = ws_list.json()[0]["id"]
    return reg.json(), token, ws_id


def test_settings_rejects_weak_secret_key():
    with pytest.raises(ValidationError):
        Settings(SECRET_KEY="short", _env_file=None)
    with pytest.raises(ValidationError):
        Settings(SECRET_KEY="datalyze_ai_super_secret_jwt_sign_key_do_not_use_in_production", _env_file=None)


def test_jwt_validation_rejects_expired_and_tampered():
    expired = create_access_token("alice@example.com", expires_delta=timedelta(seconds=-5))
    assert verify_token(expired) is None

    valid = create_access_token("alice@example.com")
    assert verify_token(valid)["sub"] == "alice@example.com"
    assert verify_token(valid + "tamper") is None


@pytest.mark.asyncio
async def test_registration_rejects_privilege_escalation_and_is_atomic(sec_env):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Reject client-supplied role
        r1 = await client.post(
            "/api/v1/auth/register",
            json={"email": "evil@example.com", "password": "StrongPass123!", "role": "admin"},
        )
        assert r1.status_code == 422

        # Reject client-supplied workspace_id
        r2 = await client.post(
            "/api/v1/auth/register",
            json={"email": "evil2@example.com", "password": "StrongPass123!", "workspace_id": 1},
        )
        assert r2.status_code == 422

        # Valid registration creates user + owned workspace + owner membership
        user, token, ws_id = await _register_and_login(client, "alice@example.com", ws_name="Alice WS")
        assert user["role"] == "analyst"
        assert user["workspace_id"] == ws_id

        ws_list = (await client.get("/api/v1/workspaces/", headers={"Authorization": f"Bearer {token}"})).json()
        assert ws_list == [{"id": ws_id, "name": "Alice WS", "owner_id": user["id"], "role": "owner"}]

        # Login with wrong password fails generically
        bad_login = await client.post(
            "/api/v1/auth/login",
            data={"username": "alice@example.com", "password": "WrongPassword1!"},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        assert bad_login.status_code == 401

    # Verify no orphan users from rejected attempts
    async with sec_env["sm"]() as db:
        count = (await db.execute(text("SELECT COUNT(*) FROM users;"))).scalar()
        assert count == 1


@pytest.mark.asyncio
async def test_login_does_not_auto_assign_workspace_one(sec_env):
    async with sec_env["sm"]() as db:
        ws1 = Workspace(name="Workspace 1")
        db.add(ws1)
        await db.flush()
        u = User(
            email="orphan@example.com",
            hashed_password=get_password_hash("StrongPass123!"),
            role="analyst",
            workspace_id=None,
        )
        db.add(u)
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        login = await client.post(
            "/api/v1/auth/login",
            data={"username": "orphan@example.com", "password": "StrongPass123!"},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
        me = (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})).json()
        assert me["workspace_id"] is None

        # Cannot access ownerless workspace 1
        denied = await client.get(
            "/api/v1/datasets/",
            headers={"Authorization": f"Bearer {token}", "X-Workspace-ID": "1"},
        )
        assert denied.status_code == 403


@pytest.mark.asyncio
async def test_cross_tenant_isolation_and_missing_header_rejected(sec_env):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        _, tok_a, ws_a = await _register_and_login(client, "owner_a@example.com", ws_name="WS A")
        _, tok_b, ws_b = await _register_and_login(client, "owner_b@example.com", ws_name="WS B")

        # Seed insight in WS B
        async with sec_env["sm"]() as db:
            db.add(Insight(workspace_id=ws_b, narrative_text="Secret B insight", source_type="TEST"))
            await db.commit()

        # Missing X-Workspace-ID rejected (no default workspace 1)
        no_hdr = await client.get("/api/v1/datasets/", headers={"Authorization": f"Bearer {tok_a}"})
        assert no_hdr.status_code == 400

        # User A cannot read WS B datasets, insights (IDOR), drift history, members, or delete WS B
        assert (await client.get("/api/v1/datasets/", headers={"Authorization": f"Bearer {tok_a}", "X-Workspace-ID": str(ws_b)})).status_code == 403
        assert (await client.get(f"/api/v1/insights/?workspace_id={ws_b}", headers={"Authorization": f"Bearer {tok_a}", "X-Workspace-ID": str(ws_a)})).status_code == 403
        assert (await client.get(f"/api/v1/insights/reports?workspace_id={ws_b}", headers={"Authorization": f"Bearer {tok_a}", "X-Workspace-ID": str(ws_a)})).status_code == 403
        assert (await client.get(f"/api/v1/workspace/{ws_b}/drift-history", headers={"Authorization": f"Bearer {tok_a}"})).status_code == 403
        assert (await client.get(f"/api/v1/workspaces/{ws_b}/members", headers={"Authorization": f"Bearer {tok_a}"})).status_code == 403
        assert (await client.put(f"/api/v1/workspaces/{ws_b}", json={"name": "Hacked"}, headers={"Authorization": f"Bearer {tok_a}"})).status_code == 403
        assert (await client.delete(f"/api/v1/workspaces/{ws_b}", headers={"Authorization": f"Bearer {tok_a}"})).status_code == 403


@pytest.mark.asyncio
async def test_invitations_rbac_multi_workspace_and_replay_protection(sec_env):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        owner, tok_owner, ws_a = await _register_and_login(client, "owner@example.com", ws_name="Team A")
        viewer, tok_viewer, _ = await _register_and_login(client, "viewer@example.com", ws_name="Viewer Private")
        other, tok_other, _ = await _register_and_login(client, "other@example.com", ws_name="Other Private")
        admin_u, tok_admin, _ = await _register_and_login(client, "admin@example.com", ws_name="Admin Private")

        # Owner invites viewer as 'viewer' and admin_u as 'admin'
        inv_v = await client.post(
            f"/api/v1/workspaces/{ws_a}/invites",
            json={"email": "viewer@example.com", "role": "viewer"},
            headers={"Authorization": f"Bearer {tok_owner}"},
        )
        assert inv_v.status_code == 201
        raw_v = inv_v.json()["invite_token"]

        # DB stores SHA-256 hash, never plaintext token
        async with sec_env["sm"]() as db:
            row = (await db.execute(select(WorkspaceInvitation).where(WorkspaceInvitation.id == inv_v.json()["id"]))).scalars().first()
            assert row.token_hash == hashlib.sha256(raw_v.encode("utf-8")).hexdigest()
            assert row.token_hash != raw_v

        # Wrong recipient cannot accept
        wrong = await client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token": raw_v},
            headers={"Authorization": f"Bearer {tok_other}"},
        )
        assert wrong.status_code == 403

        # Intended recipient accepts -> multi-workspace membership with independent role
        ok = await client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token": raw_v},
            headers={"Authorization": f"Bearer {tok_viewer}"},
        )
        assert ok.status_code == 200
        assert ok.json()["role"] == "viewer"

        # Replay rejected
        replay = await client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token": raw_v},
            headers={"Authorization": f"Bearer {tok_viewer}"},
        )
        assert replay.status_code == 400

        # Viewer can read but CANNOT mutate Team A
        assert (await client.get("/api/v1/datasets/", headers={"Authorization": f"Bearer {tok_viewer}", "X-Workspace-ID": str(ws_a)})).status_code == 200
        assert (await client.post("/api/v1/widgets/", json={"title": "W", "type": "bar"}, headers={"Authorization": f"Bearer {tok_viewer}", "X-Workspace-ID": str(ws_a)})).status_code == 403
        assert (await client.post("/api/v1/integrations/", json={"type": "EMAIL", "config_json": "{}"}, headers={"Authorization": f"Bearer {tok_viewer}", "X-Workspace-ID": str(ws_a)})).status_code == 403
        assert (await client.put(f"/api/v1/workspaces/{ws_a}", json={"name": "Nope"}, headers={"Authorization": f"Bearer {tok_viewer}"})).status_code == 403
        assert (await client.delete(f"/api/v1/workspaces/{ws_a}", headers={"Authorization": f"Bearer {tok_viewer}"})).status_code == 403

        # Expired invitation rejected
        inv_exp = await client.post(
            f"/api/v1/workspaces/{ws_a}/invites",
            json={"email": "other@example.com", "role": "analyst"},
            headers={"Authorization": f"Bearer {tok_owner}"},
        )
        raw_exp = inv_exp.json()["invite_token"]
        async with sec_env["sm"]() as db:
            row = (await db.execute(select(WorkspaceInvitation).where(WorkspaceInvitation.id == inv_exp.json()["id"]))).scalars().first()
            row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            await db.commit()
        exp_res = await client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token": raw_exp},
            headers={"Authorization": f"Bearer {tok_other}"},
        )
        assert exp_res.status_code == 400

        # Admin joins, can rename workspace, CANNOT invite admin, CANNOT delete workspace, CANNOT remove owner
        inv_a = await client.post(
            f"/api/v1/workspaces/{ws_a}/invites",
            json={"email": "admin@example.com", "role": "admin"},
            headers={"Authorization": f"Bearer {tok_owner}"},
        )
        assert (await client.post("/api/v1/workspaces/invitations/accept", json={"token": inv_a.json()["invite_token"]}, headers={"Authorization": f"Bearer {tok_admin}"})).status_code == 200
        assert (await client.put(f"/api/v1/workspaces/{ws_a}", json={"name": "Team A Renamed"}, headers={"Authorization": f"Bearer {tok_admin}"})).status_code == 200
        assert (await client.post(f"/api/v1/workspaces/{ws_a}/invites", json={"email": "x@example.com", "role": "admin"}, headers={"Authorization": f"Bearer {tok_admin}"})).status_code == 403
        assert (await client.delete(f"/api/v1/workspaces/{ws_a}", headers={"Authorization": f"Bearer {tok_admin}"})).status_code == 403
        assert (await client.delete(f"/api/v1/workspaces/{ws_a}/members/{owner['id']}", headers={"Authorization": f"Bearer {tok_admin}"})).status_code == 403

        # Last owner cannot be removed by self
        assert (await client.delete(f"/api/v1/workspaces/{ws_a}/members/{owner['id']}", headers={"Authorization": f"Bearer {tok_owner}"})).status_code == 400

        # Ownership transfer works cleanly
        tr = await client.post(
            f"/api/v1/workspaces/{ws_a}/transfer-ownership",
            json={"new_owner_user_id": admin_u["id"]},
            headers={"Authorization": f"Bearer {tok_owner}"},
        )
        assert tr.status_code == 200
        assert (await client.delete(f"/api/v1/workspaces/{ws_a}", headers={"Authorization": f"Bearer {tok_owner}"})).status_code == 403
        assert (await client.delete(f"/api/v1/workspaces/{ws_a}", headers={"Authorization": f"Bearer {tok_admin}"})).status_code == 204


@pytest.mark.asyncio
async def test_websocket_auth_origin_membership_and_server_identity(sec_env):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        _, tok_owner, ws_a = await _register_and_login(client, "ws_owner@example.com", ws_name="WS Room")
        _, tok_viewer, _ = await _register_and_login(client, "ws_viewer@example.com", ws_name="WS V")
        _, tok_outsider, _ = await _register_and_login(client, "ws_out@example.com", ws_name="WS O")

        inv = await client.post(
            f"/api/v1/workspaces/{ws_a}/invites",
            json={"email": "ws_viewer@example.com", "role": "viewer"},
            headers={"Authorization": f"Bearer {tok_owner}"},
        )
        await client.post(
            "/api/v1/workspaces/invitations/accept",
            json={"token": inv.json()["invite_token"]},
            headers={"Authorization": f"Bearer {tok_viewer}"},
        )

    tc = TestClient(app)
    # 1. Missing token rejected
    with pytest.raises(WebSocketDisconnect):
        with tc.websocket_connect(f"/api/v1/ws/canvas/{ws_a}"):
            pass

    # 2. Outsider rejected
    with pytest.raises(WebSocketDisconnect):
        with tc.websocket_connect(f"/api/v1/ws/canvas/{ws_a}?token={tok_outsider}"):
            pass

    # 3. Disallowed origin rejected
    with pytest.raises(WebSocketDisconnect):
        with tc.websocket_connect(
            f"/api/v1/ws/canvas/{ws_a}?token={tok_owner}",
            headers={"origin": "https://evil.example.com"},
        ):
            pass

    # 4. Viewer cannot PIN_COMMENT (read-only)
    with tc.websocket_connect(f"/api/v1/ws/canvas/{ws_a}?token={tok_viewer}") as ws:
        ws.send_json({"type": "PIN_COMMENT", "payload": {"comment_text": "unauthorized", "user_email": "spoof@evil.com"}})
        reply = ws.receive_json()
        assert reply["type"] == "ERROR"

    # 5. Owner PIN_COMMENT persists server-derived email, ignoring spoofed user_email
    with tc.websocket_connect(f"/api/v1/ws/canvas/{ws_a}?token={tok_owner}") as ws:
        ws.send_json({"type": "PIN_COMMENT", "payload": {"comment_text": "legit note", "user_email": "spoof@evil.com", "x_pos": 1, "y_pos": 2}})
        # Give event loop chance to flush commit by sending an invalid event ping
        ws.send_json({"type": "UNKNOWN"})
        assert ws.receive_json()["type"] == "ERROR"

    async with sec_env["sm"]() as db:
        comments = (await db.execute(select(CanvasComment))).scalars().all()
        assert len(comments) == 1
        assert comments[0].user_email == "ws_owner@example.com"


@pytest.mark.asyncio
async def test_migration_v001_backfills_verified_relationships_safely(tmp_path):
    db_path = tmp_path / "legacy.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("DROP TABLE IF EXISTS workspace_invitations;"))
        await conn.execute(text("DROP TABLE IF EXISTS workspace_memberships;"))
        await conn.execute(text("INSERT INTO users (id, email, hashed_password, role, is_active, workspace_id, created_at) VALUES (1, 'o@ex.com', 'h', 'analyst', 1, 1, '2026-01-01')"))
        await conn.execute(text("INSERT INTO users (id, email, hashed_password, role, is_active, workspace_id, created_at) VALUES (2, 'm@ex.com', 'h', 'analyst', 1, 1, '2026-01-01')"))
        await conn.execute(text("INSERT INTO workspaces (id, name, owner_id, created_at) VALUES (1, 'Owned WS', 1, '2026-01-01')"))
        await conn.execute(text("INSERT INTO workspaces (id, name, owner_id, created_at) VALUES (2, 'Ownerless WS', NULL, '2026-01-01')"))

    assert await run_v001_migration(eng) is True
    assert await run_v001_migration(eng) is False  # idempotent

    async with eng.begin() as conn:
        rows = (await conn.execute(text("SELECT workspace_id, user_id, role FROM workspace_memberships ORDER BY workspace_id, user_id;"))).all()
        assert rows == [(1, 1, "owner"), (1, 2, "analyst")]  # Ownerless WS gets NO implicit owner
    await eng.dispose()


@pytest.mark.asyncio
async def test_login_rate_limiting(sec_env):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        statuses = []
        for _ in range(16):
            r = await client.post(
                "/api/v1/auth/login",
                data={"username": "nobody@example.com", "password": "wrong"},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            statuses.append(r.status_code)
        assert 429 in statuses
