import io
import os
import sys
from unittest.mock import AsyncMock, patch

import pandas as pd
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.api.deps import get_current_user
from app.core.ai_engine import AIServiceError
from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.base import Base
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMembership
from app.services.query_executor import query_executor_service


@pytest_asyncio.fixture
async def nlp_env(tmp_path, monkeypatch):
    db_path = tmp_path / "nlp_legacy.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    eng = create_async_engine(
        f"sqlite+aiosqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    sm = async_sessionmaker(bind=eng, class_=AsyncSession, expire_on_commit=False)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    async with sm() as db:
        analyst = User(email="analyst_nlp@ex.com", hashed_password="h", role="analyst")
        viewer = User(email="viewer_nlp@ex.com", hashed_password="h", role="analyst")
        outsider = User(email="outsider_nlp@ex.com", hashed_password="h", role="analyst")
        db.add_all([analyst, viewer, outsider])
        await db.flush()

        ws1 = Workspace(name="NLP WS1", owner_id=analyst.id)
        ws2 = Workspace(name="NLP WS2", owner_id=outsider.id)
        db.add_all([ws1, ws2])
        await db.flush()

        db.add_all([
            WorkspaceMembership(workspace_id=ws1.id, user_id=analyst.id, role="analyst"),
            WorkspaceMembership(workspace_id=ws1.id, user_id=viewer.id, role="viewer"),
            WorkspaceMembership(workspace_id=ws2.id, user_id=outsider.id, role="owner"),
        ])
        await db.commit()
        await db.refresh(analyst)
        await db.refresh(viewer)
        await db.refresh(outsider)
        await db.refresh(ws1)
        await db.refresh(ws2)

    async def override_get_db():
        async with sm() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: analyst
    try:
        yield {"analyst": analyst, "viewer": viewer, "outsider": outsider, "ws1": ws1, "ws2": ws2}
    finally:
        app.dependency_overrides.clear()
        await eng.dispose()


def test_query_executor_never_fabricates_zero():
    df = pd.DataFrame({"site": ["A", "B"], "reading": [10.0, 20.0], "empty_num": [None, None]})

    ok_avg = query_executor_service.execute_intent_on_dataframe(
        df, {"target_column": "reading", "aggregation": "AVG", "filters": []}
    )
    assert ok_avg["status"] == "success"
    assert ok_avg["calculated_value"] == 15.0

    # Empty numeric series must fail explicitly, never return 0.0
    err_empty = query_executor_service.execute_intent_on_dataframe(
        df, {"target_column": "empty_num", "aggregation": "AVG", "filters": []}
    )
    assert err_empty["status"] == "error"
    assert err_empty["calculated_value"] is None

    # Unsupported filter operator must fail explicitly
    err_op = query_executor_service.execute_intent_on_dataframe(
        df, {"target_column": "reading", "aggregation": "SUM", "filters": [{"column": "site", "operator": "DROP", "value": "A"}]}
    )
    assert err_op["status"] == "error"
    assert err_op["calculated_value"] is None

    # Invalid column must fail explicitly
    err_col = query_executor_service.execute_intent_on_dataframe(
        df, {"target_column": "nonexistent", "aggregation": "MAX", "filters": []}
    )
    assert err_col["status"] == "error"
    assert err_col["calculated_value"] is None


@pytest.mark.asyncio
async def test_legacy_nlp_endpoint_accuracy_errors_and_isolation(nlp_env):
    ws1_headers = {"X-Workspace-ID": str(nlp_env["ws1"].id)}
    ws2_headers = {"X-Workspace-ID": str(nlp_env["ws2"].id)}

    csv_buf = io.BytesIO(b"machine,kwh,notes\nM1,100,ok\nM2,250,ok\nM3,150,ok\n")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        up = await client.post(
            "/api/v1/datasets/upload",
            headers=ws1_headers,
            files={"file": ("energy.csv", csv_buf, "text/csv")},
        )
        assert up.status_code == 201, up.text
        ds_uuid = up.json()["uuid"]

        # Valid deterministic calculation
        r_sum = await client.post(
            f"/api/v1/datasets/{ds_uuid}/nlp-query",
            headers=ws1_headers,
            json={"question": "What is the total kwh?"},
        )
        assert r_sum.status_code == 200
        assert r_sum.json()["status"] == "success"
        assert float(r_sum.json()["calculated_value"]) == 500.0

        # Non-numeric target for AVG must fail explicitly without returning 0.0
        r_bad = await client.post(
            f"/api/v1/datasets/{ds_uuid}/nlp-query",
            headers=ws1_headers,
            json={"question": "What is the average notes?"},
        )
        assert r_bad.status_code == 200
        assert r_bad.json()["status"] == "error"
        assert r_bad.json()["calculated_value"] is None
        assert r_bad.json()["error_message"]

        # Blank question rejected explicitly
        r_blank = await client.post(
            f"/api/v1/datasets/{ds_uuid}/nlp-query",
            headers=ws1_headers,
            json={"question": "   "},
        )
        assert r_blank.status_code == 200
        assert r_blank.json()["status"] == "error"
        assert r_blank.json()["calculated_value"] is None

        # Groq offline returns explicit error (no fake fallback)
        with patch(
            "app.services.nlp_engine.cloud_ai_engine.generate_insight",
            new=AsyncMock(side_effect=AIServiceError("Groq unavailable", code="network_error")),
        ):
            r_ai = await client.post(
                f"/api/v1/datasets/{ds_uuid}/nlp-query",
                headers=ws1_headers,
                json={"question": "Explain unusual variance"},
            )
        assert r_ai.status_code == 200
        assert r_ai.json()["status"] == "error"
        assert r_ai.json()["calculated_value"] is None
        assert "unavailable" in r_ai.json()["error_message"].lower()

        # Viewer RBAC denied (403)
        app.dependency_overrides[get_current_user] = lambda: nlp_env["viewer"]
        r_viewer = await client.post(
            f"/api/v1/datasets/{ds_uuid}/nlp-query",
            headers=ws1_headers,
            json={"question": "row count"},
        )
        assert r_viewer.status_code == 403

        # Cross-workspace isolation (404)
        app.dependency_overrides[get_current_user] = lambda: nlp_env["outsider"]
        r_out = await client.post(
            f"/api/v1/datasets/{ds_uuid}/nlp-query",
            headers=ws2_headers,
            json={"question": "row count"},
        )
        assert r_out.status_code == 404
