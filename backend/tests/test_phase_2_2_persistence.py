import io
import os
import subprocess
import sys
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.future import select

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import settings
from app.core.database import get_db, normalize_database_url
from app.core.rate_limit import rate_limiter
from app.core.storage import (
    ensure_within_dir,
    get_workspace_dir,
    resolve_stored_path,
    sanitize_filename,
    to_portable_path,
)
from app.main import app
from app.migrations.v001_workspace_membership import run_v001_migration
from app.migrations.v002_persistence import run_v002_migration
from app.models.base import Base
from app.models.dataset import Dataset
from app.models.insight import Insight, Report
from app.models.template import Template
from app.models.user import User
from app.models.workspace import Workspace


@pytest_asyncio.fixture
async def persist_env(tmp_path, monkeypatch):
    rate_limiter.reset()
    db_path = tmp_path / "persist.db"
    storage_dir = tmp_path / "storage"
    (storage_dir / "templates").mkdir(parents=True, exist_ok=True)
    sample_csv = storage_dir / "templates" / "retail_sales_demo.csv"
    sample_csv.write_text("Item,Amount\nA,10\nB,20\nC,30\n", encoding="utf-8")

    eng = create_async_engine(
        f"sqlite+aiosqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    sm = async_sessionmaker(bind=eng, class_=AsyncSession, expire_on_commit=False)

    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    async def override_get_db():
        async with sm() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield {"engine": eng, "sm": sm, "storage_dir": storage_dir, "db_path": db_path}
    finally:
        app.dependency_overrides.clear()
        rate_limiter.reset()
        await eng.dispose()


async def _signup_login(client: AsyncClient, email: str, ws_name: str):
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword1!", "workspace_name": ws_name},
    )
    assert r.status_code == 201, r.text
    l = await client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "StrongPassword1!"},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert l.status_code == 200, l.text
    token = l.json()["access_token"]
    ws_id = (await client.get("/api/v1/workspaces/", headers={"Authorization": f"Bearer {token}"})).json()[0]["id"]
    return r.json(), token, ws_id


def test_database_url_normalization():
    assert normalize_database_url("postgres://u:p@h:5432/db") == "postgresql+asyncpg://u:p@h:5432/db"
    assert normalize_database_url("postgresql://u:p@h:5432/db") == "postgresql+asyncpg://u:p@h:5432/db"
    assert normalize_database_url("postgresql+asyncpg://u:p@h:5432/db") == "postgresql+asyncpg://u:p@h:5432/db"
    assert normalize_database_url("sqlite:///./datalyze.db") == "sqlite+aiosqlite:///./datalyze.db"
    with pytest.raises(RuntimeError):
        normalize_database_url("")


def test_storage_path_safety_and_portability(tmp_path, monkeypatch):
    storage_dir = tmp_path / "storage"
    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename(r"C:\evil\path\data file.csv") == "data_file.csv"
    with pytest.raises(ValueError):
        sanitize_filename("..")
    with pytest.raises(ValueError):
        ensure_within_dir(storage_dir, tmp_path / "outside.csv")
    with pytest.raises(ValueError):
        resolve_stored_path("../../etc/passwd")

    ws_dir = get_workspace_dir(7, "datasets")
    sample = ws_dir / "abc_test.csv"
    sample.write_text("x\n1\n", encoding="utf-8")
    portable = to_portable_path(sample)
    assert "\\" not in portable
    assert portable == "storage/workspaces/7/datasets/abc_test.csv"
    assert resolve_stored_path(portable) == sample.resolve()


@pytest.mark.asyncio
async def test_v002_migration_preserves_data_and_consolidates_reports(tmp_path):
    db_path = tmp_path / "upgrade.db"
    eng = create_async_engine(
        f"sqlite+aiosqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(text("INSERT INTO users (id, email, hashed_password, role, is_active, workspace_id, created_at) VALUES (1, 'a@ex.com', 'h', 'analyst', 1, 1, '2026-01-01')"))
            await conn.execute(text("INSERT INTO workspaces (id, name, owner_id, created_at) VALUES (1, 'WS1', 1, '2026-01-01')"))
            await conn.execute(text("INSERT INTO templates (id, name, description, sample_csv_path, default_config_json) VALUES (1, 'Demo', 'd', 'storage/templates\\retail_sales_demo.csv', '{}')"))
            await conn.execute(text("INSERT INTO executive_reports (workspace_id, file_path, created_at) VALUES (1, 'storage\\exports\\legacy.pptx', '2026-01-02')"))
            await conn.execute(text("INSERT INTO insights (workspace_id, narrative_text, source_type, created_at) VALUES (1, 'Keep me', 'TEST', '2026-01-02')"))

        assert await run_v001_migration(eng) is True
        assert await run_v002_migration(eng) is True
        assert await run_v002_migration(eng) is False  # idempotent

        async with eng.begin() as conn:
            # Legacy table kept intact
            assert (await conn.execute(text("SELECT COUNT(*) FROM executive_reports;"))).scalar() == 1
            # Migrated to canonical reports with normalized slashes
            rep_rows = (await conn.execute(text("SELECT workspace_id, report_type, file_path FROM reports;"))).all()
            assert rep_rows == [(1, "PPTX", "storage/exports/legacy.pptx")]
            # Template path normalized
            tpl_path = (await conn.execute(text("SELECT sample_csv_path FROM templates WHERE id=1;"))).scalar()
            assert tpl_path == "storage/templates/retail_sales_demo.csv"
            # Insights preserved
            assert (await conn.execute(text("SELECT narrative_text FROM insights;"))).scalar() == "Keep me"
    finally:
        await eng.dispose()


@pytest.mark.asyncio
async def test_widgets_datasets_templates_reports_persistence_and_isolation(persist_env):
    # Seed a sample template row
    async with persist_env["sm"]() as db:
        tpl = Template(
            name="Retail Sales (Sample Dataset)",
            description="Sample CSV",
            sample_csv_path="storage/templates/retail_sales_demo.csv",
            default_config_json='{"isSample": true}',
        )
        db.add(tpl)
        await db.commit()
        await db.refresh(tpl)
        tpl_id = tpl.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        u1, tok1, ws1 = await _signup_login(client, "p1@example.com", "WS One")
        _, tok2, ws2 = await _signup_login(client, "p2@example.com", "WS Two")

        # 1. Clone template -> persists dataset + template_id + template_key in DB
        clone_res = await client.post(
            f"/api/v1/templates/{tpl_id}/clone",
            headers={"Authorization": f"Bearer {tok1}", "X-Workspace-ID": str(ws1)},
        )
        assert clone_res.status_code == 200, clone_res.text
        cloned_uuid = clone_res.json()["dataset_uuid"]

        ds_detail = (await client.get(
            f"/api/v1/datasets/{cloned_uuid}",
            headers={"Authorization": f"Bearer {tok1}", "X-Workspace-ID": str(ws1)},
        )).json()
        assert ds_detail["template_id"] == tpl_id
        assert ds_detail["template_key"] == "commercial_revenue"
        assert "\\" not in ds_detail["storage_path"]

        # 2. Upload real dataset -> isolated under ws1 storage
        upload_res = await client.post(
            "/api/v1/datasets/upload",
            files={"file": ("my_data.csv", io.BytesIO(b"Item,Price\nX,5\nY,15\n"), "text/csv")},
            data={"template_key": "custom_key"},
            headers={"Authorization": f"Bearer {tok1}", "X-Workspace-ID": str(ws1)},
        )
        assert upload_res.status_code == 201, upload_res.text
        up_uuid = upload_res.json()["uuid"]
        assert upload_res.json()["template_key"] == "custom_key"
        assert f"workspaces/{ws1}/datasets/" in upload_res.json()["storage_path"]

        # 3. Widget persistence + workspace isolation
        w_res = await client.post(
            "/api/v1/widgets/",
            json={
                "title": "Persisted Bar",
                "type": "bar",
                "xAxisColumn": "Item",
                "yAxisColumn": "Price",
                "dataset_uuid": up_uuid,
                "filters_json": '{"Item":"X"}',
                "position_x": 10,
                "position_y": 20,
                "width": 6,
                "height": 4,
                "layout_order": 2,
            },
            headers={"Authorization": f"Bearer {tok1}", "X-Workspace-ID": str(ws1)},
        )
        assert w_res.status_code == 201, w_res.text
        w_uuid = w_res.json()["uuid"]

        # WS2 cannot read or delete WS1's widget
        assert (await client.get(f"/api/v1/widgets/{w_uuid}", headers={"Authorization": f"Bearer {tok2}", "X-Workspace-ID": str(ws2)})).status_code == 404
        assert (await client.delete(f"/api/v1/widgets/{w_uuid}", headers={"Authorization": f"Bearer {tok2}", "X-Workspace-ID": str(ws2)})).status_code == 404

        # Simulate restart by querying with fresh DB session
        list_w = (await client.get(
            f"/api/v1/widgets/?dataset_uuid={up_uuid}",
            headers={"Authorization": f"Bearer {tok1}", "X-Workspace-ID": str(ws1)},
        )).json()
        assert len(list_w) == 1
        assert list_w[0]["title"] == "Persisted Bar"
        assert list_w[0]["filters_json"] == '{"Item":"X"}'
        assert list_w[0]["position_x"] == 10

        # 4. Canonical PDF/HTML report persisted in reports table
        rep_res = await client.post(
            "/api/v1/reports/generate",
            json={"dataset_uuid": up_uuid, "title": "Audit Rpt"},
            headers={"Authorization": f"Bearer {tok1}", "X-Workspace-ID": str(ws1)},
        )
        assert rep_res.status_code == 200, rep_res.text
        reports_list = (await client.get(
            "/api/v1/insights/reports",
            headers={"Authorization": f"Bearer {tok1}", "X-Workspace-ID": str(ws1)},
        )).json()
        assert len(reports_list) == 1
        assert reports_list[0]["dataset_uuid"] == up_uuid
        assert reports_list[0]["title"] == "Audit Rpt"
        assert "\\" not in reports_list[0]["file_path"]


@pytest.mark.asyncio
async def test_get_digest_is_read_only_and_login_updates_timestamp(persist_env):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        _, tok, ws_id = await _signup_login(client, "digest@example.com", "Digest WS")

        async with persist_env["sm"]() as db:
            ts_before = (await db.execute(select(User.last_login_at).where(User.email == "digest@example.com"))).scalar()
            assert ts_before is not None

        # Calling GET /digest/ twice must NOT mutate last_login_at
        for _ in range(2):
            d = await client.get(
                "/api/v1/digest/",
                headers={"Authorization": f"Bearer {tok}", "X-Workspace-ID": str(ws_id)},
            )
            assert d.status_code == 200

        async with persist_env["sm"]() as db:
            ts_after = (await db.execute(select(User.last_login_at).where(User.email == "digest@example.com"))).scalar()
            assert ts_after == ts_before


def test_retired_run_migration_script_refuses_execution():
    proc = subprocess.run(
        [sys.executable, os.path.join(BACKEND_DIR, "run_migration.py")],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "retired" in proc.stderr.lower()
