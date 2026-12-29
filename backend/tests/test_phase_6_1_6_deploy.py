"""Focused tests for Phase 6.1.6 / 6.1.6.1 deployment config, exact quotas, durable cleanups, and SMTP flag."""
import asyncio
import os
import subprocess
import sys

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import settings
from app.core.object_storage import (
    StorageNotFoundError,
    StorageUnavailableError,
    check_workspace_storage_quota,
    list_pending_cleanups_db,
    record_pending_cleanup_db,
    retry_pending_cleanups_db,
)
from app.models.base import Base
from app.models.dataset import Dataset
from app.models.insight import Report
from app.models.storage_cleanup import PendingStorageCleanup  # noqa: F401
from app.models.template import Template  # noqa: F401
from app.models.user import User
from app.models.widget import Widget  # noqa: F401
from app.models.workspace import Workspace
from app.services.email_service import (
    SmtpDeliveryError,
    is_smtp_configured,
    send_smtp_email,
    smtp_status_summary,
    test_smtp_connection as check_smtp_connection,
)


@pytest.mark.asyncio
async def test_health_live_probe_is_lightweight():
    from app.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/health/live")
    assert resp.status_code == 200
    assert resp.json()["status"] == "online"


def test_smtp_disabled_prevents_connections(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_ENABLED", False)
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 465)
    monkeypatch.setattr(settings, "SMTP_USER", "u@example.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "app-pass")
    monkeypatch.setattr(settings, "SMTP_FROM", "u@example.com")

    assert is_smtp_configured() is False
    summary = smtp_status_summary()
    assert summary["enabled"] is False
    assert summary["configured"] is False
    assert "disabled" in summary["note"].lower()

    test_res = check_smtp_connection()
    assert test_res["ok"] is False
    with pytest.raises(SmtpDeliveryError):
        send_smtp_email("dest@example.com", "Subj", "Text", "<p>Text</p>")


@pytest.mark.asyncio
async def test_exact_report_and_global_quota_plus_concurrency(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "MAX_WORKSPACE_STORAGE_MB", 5)
    monkeypatch.setattr(settings, "MAX_GLOBAL_STORAGE_MB", 6)
    db_path = tmp_path / "exact_quota.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    Session = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with Session() as db:
            u = User(email="eq@ex.com", hashed_password="h", role="analyst")
            db.add(u)
            await db.flush()
            ws1 = Workspace(name="WS1", owner_id=u.id)
            ws2 = Workspace(name="WS2", owner_id=u.id)
            db.add_all([ws1, ws2])
            await db.flush()

            # Exact accounting: 3 MB dataset + 1.5 MB PDF + 0.1 MB HTML = 4.6 MB (NOT 256 KB estimates!)
            db.add(Dataset(
                filename="a.csv", storage_path=f"storage/workspaces/{ws1.id}/datasets/a.csv",
                file_size=3 * 1024 * 1024, content_type="text/csv", workspace_id=ws1.id,
            ))
            db.add_all([
                Report(
                    workspace_id=ws1.id, report_type="PDF",
                    file_path=f"storage/workspaces/{ws1.id}/reports/r1.pdf",
                    file_size=int(1.5 * 1024 * 1024),
                ),
                Report(
                    workspace_id=ws1.id, report_type="HTML",
                    file_path=f"storage/workspaces/{ws1.id}/reports/r2.html",
                    file_size=int(0.1 * 1024 * 1024),
                ),
            ])
            await db.commit()

            # 0.35 MB fits in remaining 0.4 MB of WS1 (5 MB cap)
            await check_workspace_storage_quota(db, ws1.id, int(0.35 * 1024 * 1024))

            # 0.5 MB exceeds WS1 5 MB cap -> 413
            with pytest.raises(HTTPException) as exc_ws:
                await check_workspace_storage_quota(db, ws1.id, int(0.5 * 1024 * 1024))
            assert exc_ws.value.status_code == 413
            assert "workspace storage quota" in exc_ws.value.detail.lower()

            # Global cap is 6 MB -> 4.6 MB used -> 1.5 MB on WS2 exceeds global cap -> 413
            with pytest.raises(HTTPException) as exc_gl:
                await check_workspace_storage_quota(db, ws2.id, int(1.5 * 1024 * 1024))
            assert exc_gl.value.status_code == 413
            assert "service storage capacity" in exc_gl.value.detail.lower()

        # Concurrent checks serialize cleanly via _quota_lock without error
        async def _try_check(size_bytes: int):
            async with Session() as s:
                await check_workspace_storage_quota(s, ws1.id, size_bytes)
                return True

        results = await asyncio.gather(_try_check(100_000), _try_check(100_000), return_exceptions=True)
        assert all(r is True for r in results)
    finally:
        await eng.dispose()


@pytest.mark.asyncio
async def test_durable_pending_cleanup_idempotent_and_safe_retry(tmp_path, monkeypatch):
    fake_secret = "sb_secret_never_persist_1234567890"
    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", fake_secret)
    db_path = tmp_path / "cleanup.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    Session = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with Session() as db:
            # Record twice for same key -> single idempotent row with redacted reason
            await record_pending_cleanup_db(db, "workspaces/9/datasets/a.csv", 9, f"err1 {fake_secret}")
            await record_pending_cleanup_db(db, "workspaces/9/datasets/a.csv", 9, f"err2 {fake_secret}")
            await record_pending_cleanup_db(db, "workspaces/9/reports/b.pdf", 9, "temp outage")
            await record_pending_cleanup_db(db, "workspaces/10/*", 10, "timeout", is_prefix=True)

            rows = await list_pending_cleanups_db(db)
            assert len(rows) == 3
            assert all(fake_secret not in (r["reason"] or "") for r in rows)
            assert any("[REDACTED]" in r["reason"] for r in rows)

            # Retry with fake storage: a.csv succeeds, b.pdf is already gone (idempotent complete), ws 10 fails transiently
            class _FakeStorage:
                async def adelete(self, key, workspace_id=None):
                    if key.endswith("a.csv"):
                        return True
                    raise StorageNotFoundError("already deleted")

                async def adelete_workspace_prefix(self, workspace_id):
                    raise StorageUnavailableError(f"still down {fake_secret}")

            monkeypatch.setattr("app.core.object_storage.get_object_storage", lambda: _FakeStorage())
            summary = await retry_pending_cleanups_db(db)
            assert summary == {"attempted": 3, "completed": 2, "remaining": 1}

            pending = await list_pending_cleanups_db(db)
            assert len(pending) == 1
            assert pending[0]["object_key"] == "workspaces/10/*"
            assert pending[0]["attempts"] == 1
            assert fake_secret not in (pending[0]["last_error"] or "")
            assert "[REDACTED]" in pending[0]["last_error"]

            all_rows = await list_pending_cleanups_db(db, include_completed=True)
            assert len(all_rows) == 3
            done_keys = {r["object_key"] for r in all_rows if r["status"] == "completed"}
            assert done_keys == {"workspaces/9/datasets/a.csv", "workspaces/9/reports/b.pdf"}
    finally:
        await eng.dispose()


def test_alembic_0005_upgrade_and_idempotency(tmp_path):
    db_path = tmp_path / "mig_0005.db"
    env = os.environ.copy()
    env["ENV"] = "test"
    env["STORAGE_BACKEND"] = "local"
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.as_posix()}"

    r1 = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True)
    assert r1.returncode == 0, r1.stderr
    r2 = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True)
    assert r2.returncode == 0, r2.stderr

    import sqlite3
    conn = sqlite3.connect(str(db_path))
    try:
        ver = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert ver == "0005_phase_6_1_6_storage_and_cleanup"
        rep_cols = {row[1] for row in conn.execute("PRAGMA table_info(reports)").fetchall()}
        assert "file_size" in rep_cols
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert "pending_storage_cleanups" in tables
    finally:
        conn.close()


def test_dockerfile_render_and_dockerignore_hygiene():
    repo_root = os.path.dirname(BACKEND_DIR)
    dockerfile = open(os.path.join(repo_root, "Dockerfile"), "r", encoding="utf-8").read()
    assert "FROM node:22-alpine AS frontend-builder" in dockerfile
    assert "FROM python:3.12-slim AS runtime" in dockerfile
    assert "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1" in dockerfile
    cmd_lines = [ln for ln in dockerfile.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    assert not any("--reload" in ln for ln in cmd_lines)
    assert "USER appuser" in dockerfile

    render_yaml = open(os.path.join(repo_root, "render.yaml"), "r", encoding="utf-8").read()
    assert "runtime: docker" in render_yaml
    assert "plan: free" in render_yaml
    assert "healthCheckPath: /api/v1/health/live" in render_yaml
    assert 'SMTP_ENABLED' in render_yaml and '"false"' in render_yaml

    dockerignore = open(os.path.join(repo_root, ".dockerignore"), "r", encoding="utf-8").read()
    for pat in (".env", "*.db", "backend/storage/workspaces/", "backend/storage/logs/", "frontend/node_modules/", "!backend/storage/templates/"):
        assert pat in dockerignore


@pytest.mark.asyncio
async def test_spa_routing_and_api_404_separation(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>DATALYZE_SPA</body></html>", encoding="utf-8")
    (dist / "assets" / "main.js").write_text("console.log('ok');", encoding="utf-8")
    (dist / "robots.txt").write_text("User-agent: *", encoding="utf-8")

    test_app = FastAPI()
    test_app.mount("/assets", StaticFiles(directory=str(dist / "assets")), name="frontend-assets")

    @test_app.get("/")
    async def root():
        return FileResponse(str(dist / "index.html"))

    @test_app.get("/{full_path:path}")
    async def fallback(full_path: str):
        if full_path == "api/v1" or full_path.startswith("api/v1/"):
            return JSONResponse(status_code=404, content={"detail": "Not found."})
        if "\x00" in full_path or ".." in full_path.replace("\\", "/").split("/"):
            return JSONResponse(status_code=400, content={"detail": "Invalid path."})
        cand = (dist / full_path).resolve()
        try:
            cand.relative_to(dist.resolve())
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Invalid path."})
        if cand.is_file():
            return FileResponse(str(cand))
        return FileResponse(str(dist / "index.html"))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=test_app), base_url="http://test") as client:
        assert "DATALYZE_SPA" in (await client.get("/")).text
        assert "DATALYZE_SPA" in (await client.get("/dashboard")).text
        assert "DATALYZE_SPA" in (await client.get("/settings/team")).text
        assert "console.log('ok')" in (await client.get("/assets/main.js")).text
        assert "User-agent: *" in (await client.get("/robots.txt")).text
        api_404 = await client.get("/api/v1/does-not-exist")
        assert api_404.status_code == 404
        assert api_404.json() == {"detail": "Not found."}
