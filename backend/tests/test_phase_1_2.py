import os
import sys
import uuid
import pytest
import pytest_asyncio
import pandas as pd
from unittest.mock import AsyncMock, patch
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from httpx import AsyncClient, ASGITransport

# Ensure backend root is importable
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.models.base import Base
from app.models.workspace import Workspace, WorkspaceMembership
from app.models.user import User
from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.chat_session import AnalystChatSession
from app.core.ai_engine import CloudAIEngine, AIServiceError
from app.core.config import settings
from app.core.database import get_db
from app.api.deps import get_current_user, get_current_workspace_id
from app.services.chat_copilot import chat_copilot_service
from app.services.doctor import doctor_service
from app.services.report_generator import report_generator_service
from app.main import app


@pytest_asyncio.fixture
async def isolated_env(tmp_path, monkeypatch):
    """Provides an isolated temporary SQLite DB and storage directory."""
    db_path = tmp_path / "test_datalyze.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"

    test_engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
    test_session_maker = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    async def override_get_db():
        async with test_session_maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield {
            "engine": test_engine,
            "session_maker": test_session_maker,
            "storage_dir": storage_dir,
            "db_path": db_path,
        }
    finally:
        app.dependency_overrides.clear()
        await test_engine.dispose()


@pytest.mark.asyncio
async def test_init_db_is_non_destructive_and_idempotent(isolated_env, monkeypatch):
    import app.database_init as db_init

    monkeypatch.setattr(db_init, "engine", isolated_env["engine"])
    sm = isolated_env["session_maker"]

    # Seed existing workspace, insight, and upload artifact
    async with sm() as db:
        ws = Workspace(name="Preserved WS")
        db.add(ws)
        await db.commit()
        await db.refresh(ws)
        ins = Insight(workspace_id=ws.id, narrative_text="Real insight", source_type="TEST")
        db.add(ins)
        await db.commit()

    # Run init_db twice
    await db_init.init_db()
    await db_init.init_db()

    async with sm() as db:
        res = await db.execute(text("SELECT narrative_text FROM insights;"))
        rows = res.fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "Real insight"


def test_database_module_does_not_silently_fallback(monkeypatch):
    import importlib
    import app.core.database as db_mod

    monkeypatch.setattr(settings, "DATABASE_URL", "not-a-valid-url://bad")
    with pytest.raises(RuntimeError, match="Database initialization failed"):
        importlib.reload(db_mod)

    # Restore valid URL and reload cleanly
    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite:///./datalyze.db")
    importlib.reload(db_mod)


@pytest.mark.asyncio
async def test_ai_engine_truthful_unconfigured_and_cached_health():
    unconf = CloudAIEngine(api_key="PASTE_YOUR_GROQ_KEY_HERE")
    info = await unconf.check_health(force=True)
    assert info["status"] == "unconfigured"
    assert info["healthy"] is False

    with pytest.raises(AIServiceError) as exc:
        await unconf.generate_insight("hello")
    assert exc.value.code == "not_configured"

    # Cached 429 check hits provider only once within TTL
    engine = CloudAIEngine(api_key="dummy-test-key", health_cache_ttl=60.0)
    fake_resp = AsyncMock()
    fake_resp.status_code = 429
    with patch("app.core.ai_engine.httpx.AsyncClient") as mock_client_cls:
        client = AsyncMock()
        client.get.return_value = fake_resp
        mock_client_cls.return_value.__aenter__.return_value = client

        first = await engine.check_health(force=True)
        second = await engine.check_health(force=False)
        assert first["status"] == "rate_limited"
        assert second["status"] == "rate_limited"
        assert client.get.await_count == 1


@pytest.mark.asyncio
async def test_health_endpoint_reports_degraded_when_ai_offline(isolated_env, monkeypatch):
    from app.api.v1.endpoints import health as health_ep

    async def fake_check_health():
        return {"status": "offline", "healthy": False, "checked_at": "2026-01-01T00:00:00Z", "detail": "Timeout"}

    monkeypatch.setattr(health_ep.cloud_ai_engine, "check_health", fake_check_health)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["application"] == "online"
    assert body["database"] == "healthy"
    assert body["storage"] == "healthy"
    assert body["ai_engine"] == "offline"


@pytest.mark.asyncio
async def test_copilot_rejects_failures_without_count_fallback_or_persisting_errors(isolated_env):
    sm = isolated_env["session_maker"]
    csv_path = isolated_env["storage_dir"] / "sales_150.csv"
    df = pd.DataFrame({"Category": ["A", "B"] * 75, "Amount": [10.0] * 150})
    df.to_csv(csv_path, index=False)

    async with sm() as db:
        ws = Workspace(name="Copilot WS")
        db.add(ws)
        await db.commit()
        await db.refresh(ws)
        ds = Dataset(
            uuid=str(uuid.uuid4()),
            filename="sales_150.csv",
            storage_path=str(csv_path),
            file_size=csv_path.stat().st_size,
            content_type="text/csv",
            row_count=150,
            column_count=2,
            health_score=100.0,
            health_report=doctor_service.profile_dataset(str(csv_path)),
            workspace_id=ws.id,
        )
        db.add(ds)
        await db.commit()

        # 1. AI service error on non-deterministic query -> error status, no DB rows persisted
        with patch("app.services.chat_copilot.cloud_ai_engine.generate_insight", side_effect=AIServiceError("quota exceeded", code="rate_limited")):
            res = await chat_copilot_service.process_query("s1", ws.id, "compare category seasonality and anomalies", db)
        assert res["status"] == "error"
        assert res["error_code"] == "rate_limited"
        assert res["data"] == []

        # 2. Malformed JSON on non-deterministic query -> NO silent COUNT fallback
        with patch("app.services.chat_copilot.cloud_ai_engine.generate_insight", new=AsyncMock(return_value="not json at all")):
            res = await chat_copilot_service.process_query("s1", ws.id, "compare category seasonality and anomalies", db)
        assert res["status"] == "error"
        assert res["error_code"] == "invalid_intent_json"
        assert res["data"] == []

        # 3. Unknown column -> explicit rejection
        bad_intent = '{"metric_column":"NonExistent","group_by_column":null,"aggregation":"SUM","filters":[]}'
        with patch("app.services.chat_copilot.cloud_ai_engine.generate_insight", new=AsyncMock(return_value=bad_intent)):
            res = await chat_copilot_service.process_query("s1", ws.id, "sum missing", db)
        assert res["status"] == "error"
        assert res["error_code"] == "invalid_intent"

        # Verify zero error messages persisted
        hist = await db.execute(text("SELECT COUNT(*) FROM analyst_chat_sessions;"))
        assert hist.scalar() == 0

        # 4. Valid SUM across all 150 rows -> exact 1500.0
        good_intent = '{"metric_column":"Amount","group_by_column":null,"aggregation":"SUM","filters":[]}'
        with patch("app.services.chat_copilot.cloud_ai_engine.generate_insight", new=AsyncMock(side_effect=[good_intent, "Total Amount is 1500.0."])):
            res = await chat_copilot_service.process_query("s1", ws.id, "total amount", db)
        assert res["status"] == "ok"
        assert res["data"] == [{"category": "Result", "value": 1500.0}]


@pytest.mark.asyncio
async def test_records_full_dataset_vs_preview_and_real_heal_profile(isolated_env):
    sm = isolated_env["session_maker"]
    csv_path = isolated_env["storage_dir"] / "dirty_150.csv"
    rows = [{"Revenue": 10.0 if i % 10 != 0 else None, "City": "NY"} for i in range(150)]
    rows.append({"Revenue": 10.0, "City": "NY"})  # 1 duplicate
    pd.DataFrame(rows).to_csv(csv_path, index=False)

    # Confirm Revenue header is NOT renamed to Gross_Income
    loaded = doctor_service.load_dataframe(str(csv_path))
    assert "Revenue" in loaded.columns
    assert "Gross_Income" not in loaded.columns

    async with sm() as db:
        ws = Workspace(name="Records WS")
        db.add(ws)
        await db.commit()
        await db.refresh(ws)
        user = User(email="tester@example.com", hashed_password="x", role="analyst", workspace_id=ws.id)
        db.add(user)
        await db.commit()
        await db.refresh(user)
        db.add(WorkspaceMembership(workspace_id=ws.id, user_id=user.id, role="analyst"))
        await db.commit()
        ds = Dataset(
            uuid=str(uuid.uuid4()),
            filename="dirty_150.csv",
            storage_path=str(csv_path),
            file_size=csv_path.stat().st_size,
            content_type="text/csv",
            row_count=len(loaded),
            column_count=2,
            health_score=doctor_service.profile_dataset(str(csv_path))["health_score"],
            health_report=doctor_service.profile_dataset(str(csv_path)),
            workspace_id=ws.id,
            uploaded_by_id=user.id,
        )
        db.add(ds)
        await db.commit()
        await db.refresh(ds)

    app.dependency_overrides[get_current_user] = lambda: user

    headers = {"X-Workspace-ID": str(ws.id)}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Full dataset by default (>100 rows)
        full_resp = await client.get(f"/api/v1/datasets/{ds.uuid}/records", headers=headers)
        assert full_resp.status_code == 200
        assert len(full_resp.json()) == 151
        assert full_resp.headers["x-total-rows"] == "151"
        assert full_resp.headers["x-is-truncated"] == "false"

        # Explicit preview limit
        prev_resp = await client.get(f"/api/v1/datasets/{ds.uuid}/records?limit=25", headers=headers)
        assert prev_resp.status_code == 200
        assert len(prev_resp.json()) == 25
        assert prev_resp.headers["x-total-rows"] == "151"
        assert prev_resp.headers["x-is-truncated"] == "true"

        # Heal returns real before/after profile
        heal_resp = await client.post(f"/api/v1/datasets/{ds.uuid}/heal", headers=headers)
        assert heal_resp.status_code == 200
        heal_body = heal_resp.json()
        assert heal_body["healed_profile"] is not None
        assert heal_body["healed_profile"]["columns"]["Revenue"]["missing_count"] == 0

        # Download CSV returns text/csv MIME type
        dl_resp = await client.get(f"/api/v1/datasets/{heal_body['dataset_uuid']}/download-healed", headers=headers)
        assert dl_resp.status_code == 200
        assert dl_resp.headers["content-type"].startswith("text/csv")


@pytest.mark.asyncio
async def test_insecure_digest_trigger_is_disabled(isolated_env):
    # Unauthenticated digest triggering MUST be rejected (401 Unauthorized)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/api/v1/integrations/trigger-digest", json={"frequency": "Weekly"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_report_generator_uses_real_data_only(isolated_env):
    sm = isolated_env["session_maker"]
    csv_path = isolated_env["storage_dir"] / "real_metrics.csv"
    pd.DataFrame({"Score": [10, 20, 30, 40, 50, 60]}).to_csv(csv_path, index=False)

    async with sm() as db:
        ws = Workspace(name="Report WS")
        db.add(ws)
        await db.commit()
        await db.refresh(ws)
        ds = Dataset(
            uuid=str(uuid.uuid4()),
            filename="real_metrics.csv",
            storage_path=str(csv_path),
            file_size=csv_path.stat().st_size,
            content_type="text/csv",
            row_count=6,
            column_count=1,
            health_score=100.0,
            health_report=doctor_service.profile_dataset(str(csv_path)),
            workspace_id=ws.id,
        )
        db.add(ds)
        await db.commit()

        with patch("app.services.report_generator.cloud_ai_engine.generate_insight", side_effect=AIServiceError("offline")):
            out_path = await report_generator_service.generate_executive_presentation(
                workspace_id=ws.id,
                selected_sections=["Data Health Scorecard", "What-If Simulation Projections", "Customer Segmentation Badges"],
                db=db,
            )
        assert os.path.exists(out_path)
        from pptx import Presentation
        prs = Presentation(out_path)
        assert len(prs.slides) == 4  # Title + 3 real slides
        os.remove(out_path)
