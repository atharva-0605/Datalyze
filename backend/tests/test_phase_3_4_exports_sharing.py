import hashlib
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import openpyxl
import pandas as pd
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pptx import Presentation
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.api.deps import get_current_user
from app.core.ai_engine import AIServiceError
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import rate_limiter
from app.main import app
from app.models.base import Base
from app.models.insight import Insight, Report
from app.models.report_share import DigestDeliveryLog, ReportShareLink
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMembership


@pytest_asyncio.fixture
async def phase34_env(tmp_path, monkeypatch):
    rate_limiter.reset()
    db_path = tmp_path / "phase34.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"

    engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    async with session_maker() as db:
        ws1 = Workspace(name="BioLab WS")
        ws2 = Workspace(name="External WS")
        db.add_all([ws1, ws2])
        await db.commit()
        await db.refresh(ws1)
        await db.refresh(ws2)

        owner = User(email="owner34@example.com", hashed_password="x", role="owner", workspace_id=ws1.id)
        analyst = User(email="analyst34@example.com", hashed_password="x", role="analyst", workspace_id=ws1.id)
        viewer = User(email="viewer34@example.com", hashed_password="x", role="viewer", workspace_id=ws1.id)
        outsider = User(email="outsider34@example.com", hashed_password="x", role="owner", workspace_id=ws2.id)
        db.add_all([owner, analyst, viewer, outsider])
        await db.commit()
        for u in (owner, analyst, viewer, outsider):
            await db.refresh(u)

        db.add_all([
            WorkspaceMembership(workspace_id=ws1.id, user_id=owner.id, role="owner"),
            WorkspaceMembership(workspace_id=ws1.id, user_id=analyst.id, role="analyst"),
            WorkspaceMembership(workspace_id=ws1.id, user_id=viewer.id, role="viewer"),
            WorkspaceMembership(workspace_id=ws2.id, user_id=outsider.id, role="owner"),
        ])
        db.add(
            Insight(
                workspace_id=ws1.id,
                narrative_text="Verified lab temperature mean is 22.5 C.",
                source_type="DATASET_SUMMARY",
            )
        )
        await db.commit()

    async def override_get_db():
        async with session_maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: owner

    try:
        yield {
            "session_maker": session_maker,
            "ws1": ws1,
            "ws2": ws2,
            "owner": owner,
            "analyst": analyst,
            "viewer": viewer,
            "outsider": outsider,
        }
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def _upload_df(client: AsyncClient, headers: dict, filename: str, df: pd.DataFrame) -> dict:
    resp = await client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": (filename, df.to_csv(index=False).encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_reports_exports_formula_injection_and_archive(phase34_env):
    headers = {"X-Workspace-ID": str(phase34_env["ws1"].id)}
    df = pd.DataFrame({
        "sample_id": ["S1", "S2", "S3", "S4"],
        "voltage_mv": [10.0, 20.0, 30.0, 40.0],
        "notes": ["=SUM(1+1)", "+cmd|' /C calc'!A0", "@malicious", "normal"],
    })

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ds = await _upload_df(client, headers, "lab_voltage.csv", df)

        # 1. Domain-independent Excel export with formula injection protection
        xl = await client.get("/api/v1/dashboard/export-excel", headers=headers, params={"dataset_uuid": ds["uuid"]})
        assert xl.status_code == 200
        assert xl.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        wb = openpyxl.load_workbook(io.BytesIO(xl.content))
        assert set(wb.sheetnames) == {"Summary_KPIs", "Metadata", "Data"}
        # Exact KPI mean & sum
        ws_kpi = wb["Summary_KPIs"]
        kpi_row = [ws_kpi.cell(2, c).value for c in range(1, 10)]
        assert kpi_row[0] == "voltage_mv"
        assert kpi_row[3] == 100.0  # sum
        assert kpi_row[4] == 25.0   # mean
        # Formula-injection payloads neutralized while numeric values stay numeric
        ws_data = wb["Data"]
        assert ws_data.cell(2, 3).value == "'=SUM(1+1)"
        assert ws_data.cell(3, 3).value == "'+cmd|' /C calc'!A0"
        assert ws_data.cell(4, 3).value == "'@malicious"
        assert ws_data.cell(5, 3).value == "normal"
        assert isinstance(ws_data.cell(2, 2).value, (int, float))

        # 2. Generate report (PDF or HTML fallback) offline without Groq
        rep = await client.post(
            "/api/v1/reports/generate",
            headers=headers,
            json={"dataset_uuid": ds["uuid"], "title": "BioLab Audit", "custom_notes": "Phase 3.4 test"},
        )
        assert rep.status_code == 200, rep.text
        rep_id = int(rep.headers["x-report-id"])
        assert rep.headers["x-report-format"] in ("PDF", "HTML")

        # 3. Generate PPTX presentation offline without Groq
        with patch("app.core.ai_engine.cloud_ai_engine.generate_insight", side_effect=AIServiceError("offline")):
            pptx_resp = await client.post(
                "/api/v1/reports/generate-presentation",
                headers=headers,
                json={"selected_sections": ["health", "simulation", "segmentation"]},
            )
        assert pptx_resp.status_code == 200, pptx_resp.text
        prs = Presentation(io.BytesIO(pptx_resp.content))
        assert len(prs.slides) == 4

        # 4. Archive listing & download
        arch = await client.get("/api/v1/reports/", headers=headers)
        assert arch.status_code == 200
        assert len(arch.json()) == 2

        dl = await client.get(f"/api/v1/reports/{rep_id}/download", headers=headers)
        assert dl.status_code == 200 and len(dl.content) > 50

        # 5. Delete report removes record cleanly
        del_r = await client.delete(f"/api/v1/reports/{rep_id}", headers=headers)
        assert del_r.status_code == 204
        arch_after = await client.get("/api/v1/reports/", headers=headers)
        assert len(arch_after.json()) == 1


@pytest.mark.asyncio
async def test_public_sharing_disabled_and_report_isolation_preserved(phase34_env):
    ws1_headers = {"X-Workspace-ID": str(phase34_env["ws1"].id)}
    ws2_headers = {"X-Workspace-ID": str(phase34_env["ws2"].id)}
    df = pd.DataFrame({"sample": ["A", "B"], "score": [88.0, 92.0], "private_email": ["a@secret.example", "b@secret.example"]})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ds = await _upload_df(client, ws1_headers, "share_src.csv", df)
        rep = await client.post(
            "/api/v1/reports/generate",
            headers=ws1_headers,
            json={"dataset_uuid": ds["uuid"], "title": "Private Report", "custom_notes": ""},
        )
        rep_id = int(rep.headers["x-report-id"])

        # Seed a legacy persisted share link row to prove previously generated links cannot expose reports
        legacy_raw_token = "legacy_token_should_never_work_1234567890"
        legacy_hash = hashlib.sha256(legacy_raw_token.encode("utf-8")).hexdigest()
        async with phase34_env["session_maker"]() as db:
            db.add(
                ReportShareLink(
                    report_id=rep_id,
                    workspace_id=phase34_env["ws1"].id,
                    created_by_id=phase34_env["owner"].id,
                    token_hash=legacy_hash,
                    token_prefix=legacy_raw_token[:8],
                    expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
                )
            )
            await db.commit()

        # Public sharing endpoints are permanently disabled (410 Gone)
        assert (await client.post(f"/api/v1/reports/{rep_id}/share", headers=ws1_headers, json={"expires_hours": 24})).status_code == 410
        assert (await client.get(f"/api/v1/reports/{rep_id}/shares", headers=ws1_headers)).status_code == 410
        assert (await client.delete(f"/api/v1/reports/{rep_id}/shares/1", headers=ws1_headers)).status_code == 410
        assert (await client.get(f"/api/v1/reports/public/{legacy_raw_token}")).status_code == 410
        assert (await client.get(f"/api/v1/reports/public/{legacy_raw_token}/download")).status_code == 410
        assert (await client.get("/api/v1/reports/public/nonexistent_token_12345")).status_code == 410

        # Legacy DB row is preserved (no destructive deletion)
        async with phase34_env["session_maker"]() as db:
            rows = (await db.execute(select(ReportShareLink).where(ReportShareLink.report_id == rep_id))).scalars().all()
            assert len(rows) == 1

        # Authenticated owner download still works
        dl_ok = await client.get(f"/api/v1/reports/{rep_id}/download", headers=ws1_headers)
        assert dl_ok.status_code == 200 and len(dl_ok.content) > 50

        # Cross-workspace cannot download or delete ws1 report
        app.dependency_overrides[get_current_user] = lambda: phase34_env["outsider"]
        assert (await client.get(f"/api/v1/reports/{rep_id}/download", headers=ws2_headers)).status_code == 404
        assert (await client.delete(f"/api/v1/reports/{rep_id}", headers=ws2_headers)).status_code == 404

        # Viewer can download but cannot delete or invoke write sharing endpoints
        app.dependency_overrides[get_current_user] = lambda: phase34_env["viewer"]
        assert (await client.get(f"/api/v1/reports/{rep_id}/download", headers=ws1_headers)).status_code == 200
        assert (await client.post(f"/api/v1/reports/{rep_id}/share", headers=ws1_headers, json={"expires_hours": 1})).status_code == 403
        assert (await client.delete(f"/api/v1/reports/{rep_id}/shares/1", headers=ws1_headers)).status_code == 403
        assert (await client.delete(f"/api/v1/reports/{rep_id}", headers=ws1_headers)).status_code == 403

        # Restore owner and verify authenticated deletion still works
        app.dependency_overrides[get_current_user] = lambda: phase34_env["owner"]
        del_ok = await client.delete(f"/api/v1/reports/{rep_id}", headers=ws1_headers)
        assert del_ok.status_code == 204
        assert (await client.get(f"/api/v1/reports/{rep_id}/download", headers=ws1_headers)).status_code == 404


@pytest.mark.asyncio
async def test_smtp_digest_delivery_duplicate_guard_and_ssrf_integrations(phase34_env, monkeypatch):
    headers = {"X-Workspace-ID": str(phase34_env["ws1"].id)}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. SSRF rejection for Slack webhook URLs
        for bad_url in ("http://hooks.slack.com/x", "https://localhost/hook", "https://127.0.0.1/hook", "https://169.254.169.254/latest"):
            r = await client.post(
                "/api/v1/integrations/",
                headers=headers,
                json={"type": "SLACK", "config_json": json.dumps({"webhook_url": bad_url})},
            )
            assert r.status_code == 400, f"Should reject {bad_url}"

        # Valid Slack webhook stored & MASKED on read
        good_slack = await client.post(
            "/api/v1/integrations/",
            headers=headers,
            json={"type": "SLACK", "config_json": json.dumps({"webhook_url": "https://hooks.slack.com/services/T123/B456/SECRET9999"})},
        )
        assert good_slack.status_code == 200
        assert "SECRET9999" not in good_slack.json()["config_json"]
        assert "***" in good_slack.json()["config_json"]

        # 2. RBAC: Analyst/Viewer cannot save integrations or trigger digest
        app.dependency_overrides[get_current_user] = lambda: phase34_env["analyst"]
        assert (await client.post("/api/v1/integrations/trigger-digest", headers=headers, json={"frequency": "Weekly", "recipient_email": "x@example.com"})).status_code == 403
        app.dependency_overrides[get_current_user] = lambda: phase34_env["owner"]

        # 3. Missing SMTP config returns 503 honestly
        monkeypatch.setattr(settings, "SMTP_HOST", "")
        monkeypatch.setattr(settings, "SMTP_FROM", "")
        r_unconf = await client.post("/api/v1/integrations/trigger-digest", headers=headers, json={"frequency": "Weekly", "recipient_email": "user@example.com"})
        assert r_unconf.status_code == 503

        # 4. Mocked SMTP acceptance -> 200, second identical send within 10 min -> 409 Conflict
        from unittest.mock import AsyncMock
        monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
        monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")
        monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
        monkeypatch.setattr(settings, "SMTP_FROM", "noreply@example.com")
        monkeypatch.setattr(settings, "EMAIL_ALLOWED_RECIPIENTS", "user@example.com,other@example.com")
        with patch("app.api.v1.endpoints.integrations.send_email_digest", new_callable=AsyncMock, return_value={"provider": "smtp", "message_id": None}) as mock_send:
            ok1 = await client.post("/api/v1/integrations/trigger-digest", headers=headers, json={"frequency": "Weekly", "recipient_email": "user@example.com"})
            assert ok1.status_code == 200, ok1.text
            assert ok1.json()["status"] == "accepted"
            assert "not guaranteed" in ok1.json()["note"].lower()
            assert mock_send.call_count == 1

            dup = await client.post("/api/v1/integrations/trigger-digest", headers=headers, json={"frequency": "Weekly", "recipient_email": "user@example.com"})
            assert dup.status_code == 409
            assert mock_send.call_count == 1

        # 5. SMTP failure -> 502 and persisted as failed (never fake success)
        with patch("app.api.v1.endpoints.integrations.send_email_digest", new_callable=AsyncMock, side_effect=RuntimeError("SMTP auth failed")):
            fail = await client.post("/api/v1/integrations/trigger-digest", headers=headers, json={"frequency": "Daily", "recipient_email": "other@example.com"})
            assert fail.status_code == 502

        async with phase34_env["session_maker"]() as db:
            logs = (await db.execute(select(DigestDeliveryLog))).scalars().all()
            statuses = {l.status for l in logs}
            assert statuses == {"accepted", "failed"}
