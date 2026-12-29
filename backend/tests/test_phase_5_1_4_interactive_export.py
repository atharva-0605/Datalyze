import json
import os
import re
import sys

import pandas as pd
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.base import Base
from app.models.insight import Insight
from app.models.user import User
from app.models.widget import Widget
from app.models.workspace import Workspace, WorkspaceMembership
from app.services.interactive_dashboard_export import (
    MAX_EXPORT_ROWS,
    build_interactive_dashboard_payload,
    render_portable_html,
)


@pytest_asyncio.fixture
async def p514_env(tmp_path, monkeypatch):
    db_path = tmp_path / "p514.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"

    engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    async with session_maker() as db:
        ws1 = Workspace(name="Export WS 1")
        ws2 = Workspace(name="Isolated WS 2")
        db.add_all([ws1, ws2])
        await db.commit()
        await db.refresh(ws1)
        await db.refresh(ws2)

        analyst = User(email="a514@example.com", hashed_password="x", role="analyst", workspace_id=ws1.id)
        viewer = User(email="v514@example.com", hashed_password="x", role="viewer", workspace_id=ws1.id)
        outsider = User(email="o514@example.com", hashed_password="x", role="analyst", workspace_id=ws2.id)
        db.add_all([analyst, viewer, outsider])
        await db.commit()
        for u in (analyst, viewer, outsider):
            await db.refresh(u)

        db.add_all([
            WorkspaceMembership(workspace_id=ws1.id, user_id=analyst.id, role="analyst"),
            WorkspaceMembership(workspace_id=ws1.id, user_id=viewer.id, role="viewer"),
            WorkspaceMembership(workspace_id=ws2.id, user_id=outsider.id, role="analyst"),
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
            "ws1": ws1,
            "ws2": ws2,
            "analyst": analyst,
            "viewer": viewer,
            "outsider": outsider,
        }
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def _extract_embedded_payload(html_doc: str) -> dict:
    m = re.search(r'<script id="datalyze-payload" type="application/json">(.*?)</script>', html_doc, re.DOTALL)
    assert m is not None, "Missing embedded payload script tag"
    return json.loads(m.group(1))


def test_xss_safety_offline_csp_and_no_external_urls():
    malicious_df = pd.DataFrame({
        "Record_ID": ["R1", "R2", "R3"],
        "Obs_Date": ["2025-01-01", "2025-01-02", "2025-01-03"],
        "Department": ["</script><script>alert(1)</script>", "<img src=x onerror=alert(2)>", "Clinic A"],
        "Metric_Val": [12.5, 40.0, -3.25],
        "Notes": ["=CMD|' /C calc'!A0", "ok\u2028line", "safe"],
    })
    payload = build_interactive_dashboard_payload(
        dataset_name="<script>evil()</script>.csv",
        version_label="Original upload",
        df=malicious_df,
    )
    html_doc = render_portable_html(payload)

    # Zero script breakout or raw injected HTML tags
    assert "<script>alert(1)</script>" not in html_doc
    assert "<img src=x onerror=alert(2)>" not in html_doc
    assert "<script>evil()</script>" not in html_doc

    # Strict offline CSP & zero CDN/font/API references (ignore W3C SVG namespace URI constant)
    assert "Content-Security-Policy" in html_doc
    assert "default-src 'none'" in html_doc
    html_no_svg_ns = html_doc.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in html_no_svg_ns
    assert "http://" not in html_no_svg_ns
    assert "fonts.googleapis.com" not in html_doc
    assert "gsk_" not in html_doc
    assert "Authorization" not in html_doc

    # Embedded JSON parses cleanly back to exact original values
    parsed = _extract_embedded_payload(html_doc)
    assert parsed["meta"]["total_rows"] == 3
    assert parsed["rows"][0][2] == "</script><script>alert(1)</script>"
    assert parsed["rows"][2][3] == -3.25
    # ID column excluded from numeric KPIs and default chart Y-axes
    assert "Record_ID" not in parsed["schema"]["numeric_columns"]
    assert len(parsed["charts"]) >= 1
    assert parsed["charts"][0]["id"] == "auto-trend"

    # Phase 5.1.5 polish invariants present in generated HTML
    assert "getDynamicChartTitle" in html_doc
    assert "span-full" in html_doc
    assert "Cross-Highlighted" in html_doc
    assert "minGapPx" in html_doc
    assert "100%" in html_doc


def test_empty_dataset_and_row_ceiling_rejection():
    empty_df = pd.DataFrame(columns=["Category", "Score"])
    payload = build_interactive_dashboard_payload(
        dataset_name="empty.csv",
        version_label="Original upload",
        df=empty_df,
    )
    assert payload["meta"]["total_rows"] == 0
    assert payload["charts"] == []
    html_doc = render_portable_html(payload)
    assert "No compatible visualizations" in html_doc

    # Verify explicit rejection instead of silent truncation beyond MAX_EXPORT_ROWS
    huge_df = pd.DataFrame({"x": range(MAX_EXPORT_ROWS + 1)})
    with pytest.raises(ValueError, match="exceeding the portable HTML export ceiling"):
        build_interactive_dashboard_payload(
            dataset_name="huge.csv",
            version_label="Original upload",
            df=huge_df,
        )


@pytest.mark.asyncio
async def test_export_endpoint_widgets_insights_and_workspace_isolation(p514_env):
    ws1_headers = {"X-Workspace-ID": str(p514_env["ws1"].id)}
    ws2_headers = {"X-Workspace-ID": str(p514_env["ws2"].id)}

    # Non-retail education/healthcare style schema
    df = pd.DataFrame({
        "Visit_ID": ["V1", "V2", "V3", "V4", "V5", "V6"],
        "Visit_Date": ["2025-03-01", "2025-03-02", "2025-03-03", "2025-03-04", "2025-03-05", "2025-03-06"],
        "Ward": ["Cardio", "Neuro", "Cardio", "Ortho", "Neuro", "Cardio"],
        "Wait_Minutes": [20.5, 35.0, 18.0, 42.5, 30.0, 22.0],
        "Staff_Count": [4, 6, 4, 5, 5, 4],
    })

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        up = await client.post(
            "/api/v1/datasets/upload",
            headers=ws1_headers,
            files={"file": ("clinic_visits.csv", df.to_csv(index=False).encode("utf-8"), "text/csv")},
        )
        assert up.status_code == 201, up.text
        ds_uuid = up.json()["uuid"]

        # Persist a custom widget + AI insight in ws1 (and ensure ws2 cannot see it)
        async with p514_env["session_maker"]() as db:
            db.add(Widget(
                title="Wait Time by Ward",
                type="bar",
                xAxisColumn="Ward",
                yAxisColumn="Wait_Minutes",
                xAxisKey="Ward",
                yAxisKey="Wait_Minutes",
                filters_json=json.dumps({"aggregation": "mean"}),
                colorPalette="teal",
                dataset_uuid=ds_uuid,
                workspace_id=p514_env["ws1"].id,
            ))
            db.add(Widget(
                title="Missing Col Widget",
                type="bar",
                xAxisColumn="Ward",
                yAxisColumn="Ghost_Metric",
                xAxisKey="Ward",
                yAxisKey="Ghost_Metric",
                dataset_uuid=ds_uuid,
                workspace_id=p514_env["ws1"].id,
            ))
            db.add(Insight(
                workspace_id=p514_env["ws1"].id,
                upload_id=ds_uuid,
                source_type="DATASET_SUMMARY",
                narrative_text="Verified clinic summary: 6 visits across Cardio, Neuro, and Ortho.",
            ))
            await db.commit()

        # Analyst exports successfully
        r = await client.post(
            "/api/v1/dashboard/export-interactive-html",
            headers=ws1_headers,
            json={"dataset_uuid": ds_uuid},
        )
        assert r.status_code == 200, r.text
        assert "text/html" in r.headers["content-type"]
        assert "clinic_visits_dashboard_" in r.headers["content-disposition"]
        assert r.headers.get("x-content-type-options") == "nosniff"
        html_doc = r.text
        parsed = _extract_embedded_payload(html_doc)
        assert parsed["meta"]["total_rows"] == 6
        assert parsed["insights"]["summary"] == "Verified clinic summary: 6 visits across Cardio, Neuro, and Ortho."
        assert parsed["charts"][0]["title"] == "Wait Time by Ward"
        assert parsed["charts"][0]["agg"] == "mean"
        # Missing-column widget is marked unsupported rather than fabricated
        assert parsed["charts"][1]["type"] == "unsupported"
        # Never embed user email or workspace secrets
        assert "a514@example.com" not in html_doc

        # Viewer in ws1 can export authorized dataset
        app.dependency_overrides[get_current_user] = lambda: p514_env["viewer"]
        rv = await client.post(
            "/api/v1/dashboard/export-interactive-html",
            headers=ws1_headers,
            json={"dataset_uuid": ds_uuid},
        )
        assert rv.status_code == 200

        # Outsider in ws2 is strictly blocked (404)
        app.dependency_overrides[get_current_user] = lambda: p514_env["outsider"]
        ro = await client.post(
            "/api/v1/dashboard/export-interactive-html",
            headers=ws2_headers,
            json={"dataset_uuid": ds_uuid},
        )
        assert ro.status_code == 404
