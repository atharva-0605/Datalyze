"""Focused regression tests for Phase 6.2.1: Brevo HTTPS email, templates, and Insights & Reports workflow."""
import os
import sys
import uuid

import httpx
import pandas as pd
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import settings
from app.core.database import get_db
from app.core.logging_config import redact_secrets
from app.core.security import get_password_hash
from app.database_init import TEMPLATES_METADATA
from app.main import app
from app.models.base import Base
from app.models.dataset import Dataset
from app.models.insight import Insight, Report
from app.models.report_share import DigestDeliveryLog
from app.models.template import Template
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMembership, WorkspaceRole
from app.services.doctor import doctor_service
from app.services.email_service import (
    SmtpDeliveryError,
    check_email_send_quotas,
    get_active_email_provider,
    is_authorized_recipient,
    send_brevo_email,
    smtp_status_summary,
)
from app.services.interactive_dashboard_export import build_interactive_dashboard_payload


@pytest_asyncio.fixture
async def p621_env(tmp_path, monkeypatch):
    db_path = tmp_path / "p621.db"
    storage_dir = tmp_path / "storage"
    # Copy bundled read-only templates into isolated temp storage so tests never touch real storage
    tpl_dst = storage_dir / "templates"
    tpl_dst.mkdir(parents=True, exist_ok=True)
    src_tpl = os.path.join(BACKEND_DIR, "storage", "templates")
    import shutil
    for fname in os.listdir(src_tpl):
        shutil.copy2(os.path.join(src_tpl, fname), tpl_dst / fname)

    monkeypatch.setattr(settings, "ENV", "test")
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    eng = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    Session = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)

    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def _override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = _override_get_db
    try:
        async with Session() as db:
            owner = User(email="owner621@example.com", hashed_password=get_password_hash("Pass!2026"), role="analyst", is_active=True)
            other = User(email="other621@example.com", hashed_password=get_password_hash("Pass!2026"), role="analyst", is_active=True)
            db.add_all([owner, other])
            await db.flush()
            ws1 = Workspace(name="WS One", owner_id=owner.id)
            ws2 = Workspace(name="WS Two", owner_id=other.id)
            db.add_all([ws1, ws2])
            await db.flush()
            owner.workspace_id = ws1.id
            other.workspace_id = ws2.id
            db.add_all([
                WorkspaceMembership(workspace_id=ws1.id, user_id=owner.id, role=WorkspaceRole.OWNER.value),
                WorkspaceMembership(workspace_id=ws2.id, user_id=other.id, role=WorkspaceRole.OWNER.value),
            ])
            await db.commit()

        from app.core.security import create_access_token
        tok_owner = create_access_token("owner621@example.com")
        tok_other = create_access_token("other621@example.com")
        yield {
            "session_maker": Session,
            "ws1": ws1.id,
            "ws2": ws2.id,
            "owner_id": owner.id,
            "hdr1": {"Authorization": f"Bearer {tok_owner}", "X-Workspace-ID": str(ws1.id)},
            "hdr2": {"Authorization": f"Bearer {tok_other}", "X-Workspace-ID": str(ws2.id)},
            "storage_dir": storage_dir,
        }
    finally:
        app.dependency_overrides.clear()
        await eng.dispose()


@pytest.mark.asyncio
async def test_brevo_https_provider_errors_and_redaction(monkeypatch):
    fake_key = "xkeysib-dummytestkey1234567890abcdef"
    monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(settings, "BREVO_API_KEY", fake_key)
    monkeypatch.setattr(settings, "EMAIL_FROM_ADDRESS", "sender@example.com")
    monkeypatch.setattr(settings, "EMAIL_FROM_NAME", "Datalyze AI")

    assert get_active_email_provider() == "brevo"
    summary = smtp_status_summary()
    assert summary["enabled"] is True
    assert summary["provider"] == "brevo"
    assert summary["configured"] is True
    assert fake_key not in str(summary)
    assert fake_key not in redact_secrets(f"leak {fake_key}")
    assert "[REDACTED_BREVO_KEY]" in redact_secrets(f"leak {fake_key}")

    captured = {}

    class _FakeResp:
        def __init__(self, code, data, text=""):
            self.status_code = code
            self._data = data
            self.text = text
        def json(self):
            return self._data

    def _make_client(code, data, text=""):
        class _C:
            def __init__(self, *a, **kw): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            async def post(self, url, headers=None, json=None):
                captured["url"] = url
                captured["headers"] = headers
                captured["json"] = json
                return _FakeResp(code, data, text)
        return _C

    # 201 Created success
    monkeypatch.setattr(httpx, "AsyncClient", _make_client(201, {"messageId": "<msg-1@brevo>"}))
    res = await send_brevo_email("dest@example.com", "Digest", "plain", "<p>html</p>")
    assert res == {"provider": "brevo", "message_id": "<msg-1@brevo>"}
    assert captured["url"] == "https://api.brevo.com/v3/smtp/email"
    assert captured["headers"]["api-key"] == fake_key
    assert "Authorization" not in captured["headers"]
    assert captured["json"]["sender"]["email"] == "sender@example.com"

    # 401 auth failure
    monkeypatch.setattr(httpx, "AsyncClient", _make_client(401, {}, f"bad key {fake_key}"))
    with pytest.raises(SmtpDeliveryError) as exc401:
        await send_brevo_email("dest@example.com", "S", "t", "<p>h</p>")
    assert exc401.value.state == "auth_failed"
    assert fake_key not in str(exc401.value)

    # 429 rate limited
    monkeypatch.setattr(httpx, "AsyncClient", _make_client(429, {}, "quota"))
    with pytest.raises(SmtpDeliveryError) as exc429:
        await send_brevo_email("dest@example.com", "S", "t", "<p>h</p>")
    assert exc429.value.state == "rate_limited"

    # Disabled mode refuses immediately
    monkeypatch.setattr(settings, "EMAIL_ENABLED", False)
    assert get_active_email_provider() == "disabled"


@pytest.mark.asyncio
async def test_email_recipient_authorization_and_persistent_quotas(p621_env, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(settings, "BREVO_API_KEY", "xkeysib-dummytestkey1234567890abcdef")
    monkeypatch.setattr(settings, "EMAIL_FROM_ADDRESS", "sender@example.com")
    monkeypatch.setattr(settings, "EMAIL_ALLOWED_RECIPIENTS", "approved@external.org,owner621@example.com")
    monkeypatch.setattr(settings, "EMAIL_LIMIT_USER_PER_DAY", 1)
    monkeypatch.setattr(settings, "EMAIL_LIMIT_WORKSPACE_PER_DAY", 5)
    monkeypatch.setattr(settings, "EMAIL_LIMIT_GLOBAL_PER_DAY", 10)

    async with p621_env["session_maker"]() as db:
        assert await is_authorized_recipient(db, p621_env["ws1"], "owner621@example.com") is True
        assert await is_authorized_recipient(db, p621_env["ws1"], "approved@external.org") is True
        assert await is_authorized_recipient(db, p621_env["ws1"], "stranger@random.com") is False
        assert await is_authorized_recipient(db, p621_env["ws1"], "other621@example.com") is False

    # Even if a user self-registers with an arbitrary victim email and owns a workspace,
    # unverified membership MUST NOT authorize outbound digest delivery.
    sent_calls = []

    async def _fake_send(recipient, subj, text_b, html_b):
        sent_calls.append(recipient)
        return {"provider": "brevo", "message_id": "<ok@brevo>"}

    monkeypatch.setattr("app.api.v1.endpoints.integrations.send_email_digest", _fake_send)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "victim@unverified.example",
                "password": "StrongPassword!2026",
                "workspace_name": "Attacker WS",
            },
        )
        assert reg.status_code == 201, reg.text
        victim_ws_id = reg.json()["workspace_id"]
        login = await client.post(
            "/api/v1/auth/login",
            data={"username": "victim@unverified.example", "password": "StrongPassword!2026"},
        )
        assert login.status_code == 200
        attacker_hdr = {
            "Authorization": f"Bearer {login.json()['access_token']}",
            "X-Workspace-ID": str(victim_ws_id),
        }
        r_bypass = await client.post(
            "/api/v1/integrations/trigger-digest",
            headers=attacker_hdr,
            json={"frequency": "Weekly", "recipient_email": "victim@unverified.example"},
        )
        assert r_bypass.status_code == 403
        assert len(sent_calls) == 0

        # Unauthorized external recipient -> 403 (prevents open relay)
        r_bad = await client.post(
            "/api/v1/integrations/trigger-digest",
            headers=p621_env["hdr1"],
            json={"frequency": "Weekly", "recipient_email": "stranger@random.com"},
        )
        assert r_bad.status_code == 403
        assert len(sent_calls) == 0

        # Explicitly allowlisted recipient -> accepted
        r_ok = await client.post(
            "/api/v1/integrations/trigger-digest",
            headers=p621_env["hdr1"],
            json={"frequency": "Weekly", "recipient_email": "owner621@example.com"},
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["status"] == "accepted"
        assert body["provider"] == "brevo"
        assert "not guaranteed" in body["note"].lower()

        # Persistent per-user limit (1/day) blocks second send with 429
        r_lim = await client.post(
            "/api/v1/integrations/trigger-digest",
            headers=p621_env["hdr1"],
            json={"frequency": "Daily", "recipient_email": "approved@external.org"},
        )
        assert r_lim.status_code == 429

    async with p621_env["session_maker"]() as db:
        q = await check_email_send_quotas(db, p621_env["ws1"], p621_env["owner_id"])
        assert q["user_used"] == 1
        assert q["exceeded"] == "user"


@pytest.mark.asyncio
async def test_email_concurrency_safe_quotas_and_duplicate_guard(p621_env, monkeypatch):
    import asyncio

    monkeypatch.setattr(settings, "EMAIL_ENABLED", True)
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(settings, "BREVO_API_KEY", "xkeysib-dummytestkey1234567890abcdef")
    monkeypatch.setattr(settings, "EMAIL_FROM_ADDRESS", "sender@example.com")
    monkeypatch.setattr(settings, "EMAIL_ALLOWED_RECIPIENTS", "a@ext.org,b@ext.org,c@ext.org,d@ext.org")
    monkeypatch.setattr(settings, "EMAIL_LIMIT_USER_PER_DAY", 10)
    monkeypatch.setattr(settings, "EMAIL_LIMIT_WORKSPACE_PER_DAY", 10)
    monkeypatch.setattr(settings, "EMAIL_LIMIT_GLOBAL_PER_DAY", 10)

    sent_calls = []

    async def _slow_send(recipient, subj, text_b, html_b):
        await asyncio.sleep(0.05)
        sent_calls.append(recipient)
        return {"provider": "brevo", "message_id": f"<{len(sent_calls)}@brevo>"}

    monkeypatch.setattr("app.api.v1.endpoints.integrations.send_email_digest", _slow_send)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Concurrent identical sends (case-insensitive) -> exactly 1 accepted, 3 blocked with 409
        dup_res = await asyncio.gather(
            *[
                client.post(
                    "/api/v1/integrations/trigger-digest",
                    headers=p621_env["hdr1"],
                    json={"frequency": "Weekly", "recipient_email": rcpt},
                )
                for rcpt in ("a@ext.org", "A@EXT.ORG", "a@ext.org", "A@ext.org")
            ]
        )
        dup_codes = sorted(r.status_code for r in dup_res)
        assert dup_codes == [200, 409, 409, 409], dup_codes
        assert len(sent_calls) == 1

        # 2. Concurrent distinct sends with quota=2 (1 already used) -> exactly 1 more accepted, 2 blocked with 429
        monkeypatch.setattr(settings, "EMAIL_LIMIT_USER_PER_DAY", 2)
        q_res = await asyncio.gather(
            *[
                client.post(
                    "/api/v1/integrations/trigger-digest",
                    headers=p621_env["hdr1"],
                    json={"frequency": "Daily", "recipient_email": rcpt},
                )
                for rcpt in ("b@ext.org", "c@ext.org", "d@ext.org")
            ]
        )
        q_codes = sorted(r.status_code for r in q_res)
        assert q_codes == [200, 429, 429], q_codes
        assert len(sent_calls) == 2


@pytest.mark.asyncio
async def test_all_four_templates_clone_and_export_at_least_five_charts(p621_env):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # List templates twice (idempotent metadata refresh)
        r1 = await client.get("/api/v1/templates/", headers=p621_env["hdr1"])
        r2 = await client.get("/api/v1/templates/", headers=p621_env["hdr1"])
        assert r1.status_code == 200 and r2.status_code == 200
        tpls = r2.json()
        assert len(tpls) == len(r1.json())

        expected_files = {
            "food_delivery.csv",
            "retail_sales_demo.csv",
            "security_auditor.csv",
            "student_productivity.csv",
        }
        visible = [t for t in tpls if os.path.basename(t["sample_csv_path"]) in expected_files]
        assert len(visible) == 4

        for tpl in visible:
            cl = await client.post(f"/api/v1/templates/{tpl['id']}/clone", headers=p621_env["hdr1"])
            assert cl.status_code == 200, cl.text
            ds_uuid = cl.json()["dataset_uuid"]

            ds_res = await client.get(f"/api/v1/datasets/{ds_uuid}", headers=p621_env["hdr1"])
            assert ds_res.status_code == 200
            ds = ds_res.json()
            assert ds["row_count"] >= 30
            assert ds["health_score"] == 100.0

            df = doctor_service.load_dataframe(ds["storage_path"], workspace_id=p621_env["ws1"])
            payload = build_interactive_dashboard_payload(
                dataset_name=ds["filename"],
                version_label="Original upload",
                df=df,
                profile_report=ds["health_report"],
                saved_widgets=[],
            )
            assert len(payload["charts"]) >= 5, f"{tpl['name']} produced only {len(payload['charts'])} charts"
            chart_types = {c["type"] for c in payload["charts"]}
            assert len(chart_types) >= 4, f"{tpl['name']} lacks chart variety: {chart_types}"


@pytest.mark.asyncio
async def test_insights_direct_report_generation_archive_and_isolation(p621_env):
    csv_bytes = (
        "date,category,amount\n"
        "2026-01-01,Alpha,100\n"
        "2026-01-02,Beta,200\n"
        "2026-01-03,Alpha,150\n"
        "2026-01-04,Gamma,300\n"
        "2026-01-05,Beta,250\n"
    ).encode("utf-8")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        up = await client.post(
            "/api/v1/datasets/upload",
            headers=p621_env["hdr1"],
            files={"file": ("ops_test.csv", csv_bytes, "text/csv")},
        )
        assert up.status_code == 201
        ds_uuid = up.json()["uuid"]

        # Direct PDF/HTML report generation
        rep = await client.post(
            "/api/v1/reports/generate",
            headers=p621_env["hdr1"],
            json={"dataset_uuid": ds_uuid, "title": "Direct Insights Report", "custom_notes": "Verified"},
        )
        assert rep.status_code == 200
        rep_id = int(rep.headers["X-Report-Id"])
        assert rep.headers["X-Report-Format"] in ("PDF", "HTML")

        # Direct PPTX generation for explicit dataset_uuid
        pptx = await client.post(
            "/api/v1/reports/generate-presentation",
            headers=p621_env["hdr1"],
            json={"dataset_uuid": ds_uuid, "selected_sections": ["Data Health Scorecard", "Customer Segmentation Badges"]},
        )
        assert pptx.status_code == 200
        pptx_id = int(pptx.headers["X-Report-Id"])
        assert pptx.headers["X-Report-Format"] == "PPTX"

        # Cross-workspace dataset rejected for PPTX
        cross = await client.post(
            "/api/v1/reports/generate-presentation",
            headers=p621_env["hdr2"],
            json={"dataset_uuid": ds_uuid, "selected_sections": ["Data Health Scorecard"]},
        )
        assert cross.status_code == 400

        # Archive contains both reports with exact file_size
        arch = await client.get("/api/v1/reports/", headers=p621_env["hdr1"])
        assert arch.status_code == 200
        items = arch.json()
        assert {i["id"] for i in items} == {rep_id, pptx_id}
        assert all((i["file_size"] or 0) > 0 for i in items)

        # Other workspace sees empty archive
        arch2 = await client.get("/api/v1/reports/", headers=p621_env["hdr2"])
        assert arch2.status_code == 200 and arch2.json() == []

        # Download matches bytes; delete removes cleanly
        dl = await client.get(f"/api/v1/reports/{rep_id}/download", headers=p621_env["hdr1"])
        assert dl.status_code == 200 and dl.content == rep.content
        assert (await client.delete(f"/api/v1/reports/{rep_id}", headers=p621_env["hdr1"])).status_code == 204
        assert (await client.get(f"/api/v1/reports/{rep_id}/download", headers=p621_env["hdr1"])).status_code == 404
