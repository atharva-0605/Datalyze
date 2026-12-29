import json
import os
import sys
from unittest.mock import AsyncMock, patch

import pandas as pd
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.api.deps import get_current_user
from app.api.v1.websocket import _TicketStore
from app.core.ai_engine import AIServiceError, CloudAIEngine
from app.core.config import settings
from app.core.database import get_db
from app.core.logging_config import redact_secrets
from app.main import app
from app.models.base import Base
from app.models.dataset import Dataset
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMembership
from app.services.insights import build_deterministic_summary, build_structured_insight_data
from app.services.root_cause_engine import root_cause_engine_service


@pytest_asyncio.fixture
async def p511_env(tmp_path, monkeypatch):
    db_path = tmp_path / "p511.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"

    engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    async with session_maker() as db:
        ws = Workspace(name="Ops Workspace")
        ws_other = Workspace(name="Isolated Workspace")
        db.add_all([ws, ws_other])
        await db.commit()
        await db.refresh(ws)
        await db.refresh(ws_other)

        analyst = User(email="analyst511@example.com", hashed_password="x", role="analyst", workspace_id=ws.id)
        viewer = User(email="viewer511@example.com", hashed_password="x", role="viewer", workspace_id=ws.id)
        outsider = User(email="outsider511@example.com", hashed_password="x", role="analyst", workspace_id=ws_other.id)
        db.add_all([analyst, viewer, outsider])
        await db.commit()
        for u in (analyst, viewer, outsider):
            await db.refresh(u)

        db.add_all([
            WorkspaceMembership(workspace_id=ws.id, user_id=analyst.id, role="analyst"),
            WorkspaceMembership(workspace_id=ws.id, user_id=viewer.id, role="viewer"),
            WorkspaceMembership(workspace_id=ws_other.id, user_id=outsider.id, role="analyst"),
        ])
        await db.commit()

    async def override_get_db():
        async with session_maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: analyst

    try:
        yield {
            "session_maker": session_maker,
            "ws": ws,
            "ws_other": ws_other,
            "analyst": analyst,
            "viewer": viewer,
            "outsider": outsider,
        }
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def _manufacturing_fixture_df() -> pd.DataFrame:
    rows = []
    zones = ["East", "West", "North"]
    machines = ["M1", "M2", "M3"]
    for i in range(18):
        rows.append({
            "Record_ID": f"R{i+1:03d}",
            "Date": f"2025-01-{(i % 15) + 1:02d}",
            "Zone": zones[i % 3],
            "Machine": machines[i % 3],
            "Energy_kWh": float(100 + i * 10),
            "Output_Units": float(50 + i * 5),
            "Operating_Hours": float(6 + (i % 6)),
            "Status": "Active" if i % 5 != 0 else "Maintenance",
        })
    # Include one extreme outlier & one negative value to confirm preservation
    rows[0]["Energy_kWh"] = 1800.0
    rows[1]["Output_Units"] = -15.0
    return pd.DataFrame(rows)


def test_secret_redaction_scrubs_jwt_ticket_and_keys():
    sample = (
        "WebSocket /api/v1/ws/2?token=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig123 "
        "ticket=abc_secret_ticket gsk_live1234567890abcdef Bearer eyJabc.def.ghi"
    )
    redacted = redact_secrets(sample)
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "abc_secret_ticket" not in redacted
    assert "gsk_live1234567890abcdef" not in redacted
    assert "Bearer eyJ" not in redacted
    assert "[REDACTED]" in redacted


@pytest.mark.asyncio
async def test_ws_ticket_single_use_and_workspace_scope(p511_env):
    headers = {"X-Workspace-ID": str(p511_env["ws"].id)}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post("/api/v1/ws/ticket", headers=headers, json={"workspace_id": p511_env["ws"].id})
        assert r.status_code == 200, r.text
        ticket = r.json()["ticket"]
        assert len(ticket) >= 20

        # Outsider cannot request ticket for ws
        app.dependency_overrides[get_current_user] = lambda: p511_env["outsider"]
        bad = await client.post("/api/v1/ws/ticket", headers=headers, json={"workspace_id": p511_env["ws"].id})
        assert bad.status_code in (403, 404)

    # Ticket store single-use verification
    store = _TicketStore()
    t = store.issue(user_id=1, user_email="a@b.com", workspace_id=2, role="analyst")
    first = store.consume(t, workspace_id=2)
    second = store.consume(t, workspace_id=2)
    wrong_ws = store.consume(t, workspace_id=99)
    assert first is not None and first["user_email"] == "a@b.com"
    assert second is None
    assert wrong_ws is None


@pytest.mark.asyncio
async def test_ai_engine_retries_empty_content_with_doubled_budget():
    engine = CloudAIEngine(api_key="dummy-key", max_retries=1)
    seen_max_tokens = []

    class _Resp:
        def __init__(self, code, payload):
            self.status_code = code
            self._payload = payload

        def json(self):
            return self._payload

    class _Client:
        def __init__(self, timeout=None):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, headers=None):
            seen_max_tokens.append(json.get("max_tokens"))
            if len(seen_max_tokens) == 1:
                return _Resp(200, {"choices": [{"finish_reason": "length", "message": {"content": ""}}]})
            return _Resp(200, {"choices": [{"finish_reason": "stop", "message": {"content": "Recovered response"}}]})

    with patch("app.core.ai_engine.httpx.AsyncClient", _Client):
        out = await engine.generate_insight("Explain correlation", max_tokens=512)
    assert out == "Recovered response"
    assert len(seen_max_tokens) == 2
    assert seen_max_tokens[1] > seen_max_tokens[0]


@pytest.mark.asyncio
async def test_upload_does_not_auto_create_healed_copy_for_trim_only(p511_env):
    headers = {"X-Workspace-ID": str(p511_env["ws"].id)}
    df = _manufacturing_fixture_df()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r = await client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            files={"file": ("plant_ops.csv", df.to_csv(index=False).encode("utf-8"), "text/csv")},
            data={"drop_duplicates": "false", "fill_missing": "false", "trim_whitespace": "true"},
        )
        assert r.status_code == 201, r.text

    async with p511_env["session_maker"]() as db:
        rows = (await db.execute(select(Dataset).where(Dataset.workspace_id == p511_env["ws"].id))).scalars().all()
        assert len(rows) == 1
        assert not rows[0].filename.lower().startswith("healed_")


@pytest.mark.asyncio
async def test_ai_analyst_correlation_fallback_missing_column_and_chart_guard(p511_env):
    headers = {"X-Workspace-ID": str(p511_env["ws"].id)}
    df = _manufacturing_fixture_df()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        up = await client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            files={"file": ("mfg.csv", df.to_csv(index=False).encode("utf-8"), "text/csv")},
        )
        assert up.status_code == 201
        ds_uuid = up.json()["uuid"]

        # 1. Correlation falls back deterministically when Groq returns empty content
        with patch(
            "app.services.chat_copilot.cloud_ai_engine.generate_insight",
            new=AsyncMock(side_effect=AIServiceError("AI provider returned empty content.", code="empty_response")),
        ):
            r_corr = await client.post(
                "/api/v1/query/chat",
                headers=headers,
                json={"session_id": "s511", "dataset_uuid": ds_uuid, "message": "What is the correlation between Energy_kWh and Output_Units?"},
            )
        assert r_corr.status_code == 200, r_corr.text
        corr_body = r_corr.json()
        assert corr_body["operation"] == "CORRELATION"
        assert corr_body["status"] in ("ok", "partial")
        pair_label = corr_body["verified_results"]["pairs"][0]["pair"]
        assert "Energy_kWh" in pair_label and "Output_Units" in pair_label

        # 2. Nonexistent column ("Revenue") produces helpful clarification naming real numeric columns
        with patch(
            "app.services.chat_copilot.cloud_ai_engine.generate_insight",
            new=AsyncMock(return_value=json.dumps({"ambiguous": True, "reason": "clarify metric"})),
        ):
            r_rev = await client.post(
                "/api/v1/query/chat",
                headers=headers,
                json={"session_id": "s511", "dataset_uuid": ds_uuid, "message": "What is the total Revenue?"},
            )
        assert r_rev.status_code == 200
        rev_body = r_rev.json()
        assert rev_body["status"] == "clarification"
        assert "Revenue" in rev_body["answer_text"]
        assert "Energy_kWh" in rev_body["answer_text"]

        # 3. Single top-1 grouped answer MUST NOT emit a 1-slice pie chart
        top1_intent = json.dumps({
            "metric_column": "Energy_kWh",
            "group_by_column": "Zone",
            "aggregation": "SUM",
            "sort_direction": "desc",
            "limit": 1,
            "filters": [],
        })
        with patch(
            "app.services.chat_copilot.cloud_ai_engine.generate_insight",
            new=AsyncMock(side_effect=[top1_intent, "Top zone calculated."]),
        ):
            r_top1 = await client.post(
                "/api/v1/query/chat",
                headers=headers,
                json={"session_id": "s511", "dataset_uuid": ds_uuid, "message": "Which zone has the highest total Energy_kWh?"},
            )
        assert r_top1.status_code == 200
        assert r_top1.json()["chart_hint"] == "none"


@pytest.mark.asyncio
async def test_structured_insight_summary_and_single_record_anomaly(p511_env):
    headers = {"X-Workspace-ID": str(p511_env["ws"].id)}
    df = _manufacturing_fixture_df()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        up = await client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            files={"file": ("insights_mfg.csv", df.to_csv(index=False).encode("utf-8"), "text/csv")},
        )
        assert up.status_code == 201
        ds_uuid = up.json()["uuid"]

        with patch(
            "app.core.ai_engine.cloud_ai_engine.generate_insight",
            new=AsyncMock(side_effect=AIServiceError("offline", code="unreachable")),
        ):
            res = await client.get(f"/api/v1/datasets/{ds_uuid}/ai-summary", headers=headers, params={"force_refresh": "true"})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["source"] == "deterministic"
        si = body["structured_insights"]
        assert si is not None
        assert si["rows"] == 18
        assert len(si["numeric_highlights"]) >= 2
        assert any("Energy_kWh" == m["column"] for m in si["numeric_highlights"])
        assert any("negative" in u.lower() or "outlier" in u.lower() for u in si["unusual_values"])

    # Single-record anomaly must NOT return a 1-bar chart or concentration claim
    async with p511_env["session_maker"]() as db:
        with patch(
            "app.services.root_cause_engine.cloud_ai_engine.generate_insight",
            new=AsyncMock(side_effect=AIServiceError("offline", code="unreachable")),
        ):
            expl = await root_cause_engine_service.analyze_anomaly_root_cause(
                df=df,
                workspace_id=p511_env["ws"].id,
                upload_id=ds_uuid,
                column_name="Energy_kWh",
                db=db,
                anomaly_kind="statistical_outliers",
            )
        assert expl.chart_data == []
        assert "no concentration pattern" in expl.explanation_text.lower()
