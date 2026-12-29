"""Focused tests for Phase 6.1.5 persistent object storage abstraction and safeguards."""
import os
import sys
import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import settings
from app.core.logging_config import redact_secrets
from app.core.object_storage import (
    LocalObjectStorage,
    StorageConfigurationError,
    StorageError,
    StorageNotFoundError,
    StorageUnavailableError,
    SupabaseObjectStorage,
    check_workspace_storage_quota,
    get_object_storage,
    is_bundled_template_path,
    make_workspace_object_key,
    map_storage_error_to_http,
    to_object_key,
)
from app.models.base import Base
from app.models.dataset import Dataset
from app.models.template import Template  # noqa: F401
from app.models.user import User
from app.models.widget import Widget  # noqa: F401
from app.models.workspace import Workspace


def test_production_rejects_local_and_missing_supabase_config(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    with pytest.raises(StorageConfigurationError, match="requires STORAGE_BACKEND=supabase"):
        get_object_storage()

    monkeypatch.setattr(settings, "STORAGE_BACKEND", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "")
    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", "sb_secret_test_key_value_1234567890")
    monkeypatch.setattr(settings, "SUPABASE_STORAGE_BUCKET", "datalyze-files")
    with pytest.raises(StorageConfigurationError, match="SUPABASE_URL"):
        get_object_storage()

    # Non-HTTPS rejected in production
    monkeypatch.setattr(settings, "SUPABASE_URL", "http://example.supabase.co")
    with pytest.raises(StorageConfigurationError, match="HTTPS"):
        get_object_storage()

    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", "")
    with pytest.raises(StorageConfigurationError, match="SUPABASE_SECRET_KEY"):
        get_object_storage()

    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", "sb_secret_test_key_value_1234567890")
    monkeypatch.setattr(settings, "SUPABASE_STORAGE_BUCKET", "../bad")
    with pytest.raises(StorageConfigurationError, match="SUPABASE_STORAGE_BUCKET"):
        get_object_storage()

    # Valid production config returns SupabaseObjectStorage
    monkeypatch.setattr(settings, "SUPABASE_STORAGE_BUCKET", "datalyze-files")
    st = get_object_storage()
    assert isinstance(st, SupabaseObjectStorage)
    assert st.is_cloud is True


def test_object_key_validation_and_workspace_isolation():
    assert to_object_key("storage/workspaces/5/datasets/a.csv", workspace_id=5) == "workspaces/5/datasets/a.csv"
    assert to_object_key("workspaces/5/reports/r.pdf", workspace_id=5) == "workspaces/5/reports/r.pdf"
    assert make_workspace_object_key(5, "datasets", "file.csv") == "workspaces/5/datasets/file.csv"

    # Cross-workspace denied
    with pytest.raises(StorageError, match="Cross-workspace"):
        to_object_key("storage/workspaces/5/datasets/a.csv", workspace_id=6)

    # Traversal and invalid shapes denied
    for bad in (
        "../secret.csv",
        "workspaces/5/datasets/../../6/datasets/a.csv",
        "workspaces/5/unknown_cat/a.csv",
        "workspaces/0/datasets/a.csv",
        "workspaces/abc/datasets/a.csv",
        "storage/workspaces/5/datasets/bad\x00.csv",
        "/etc/passwd",
        "C:\\Windows\\System32\\cmd.exe",
    ):
        with pytest.raises(StorageError):
            to_object_key(bad, workspace_id=5)

    # Bundled template recognition
    assert is_bundled_template_path("storage/templates/retail_sales_demo.csv") is True
    assert is_bundled_template_path("templates/food_delivery.csv") is True
    assert is_bundled_template_path("storage/templates/../workspaces/1/datasets/a.csv") is False


def test_supabase_uses_apikey_only_and_redacts_secrets():
    fake_secret = "sb_secret_dummy_test_value_9876543210"
    st = SupabaseObjectStorage("https://demo.supabase.co", fake_secret, "datalyze-files", is_production=True)
    headers = st._auth_headers({"Content-Type": "text/csv"})
    assert headers["apikey"] == fake_secret
    assert "Authorization" not in headers
    assert "authorization" not in headers

    # Secret redaction filter scrubs sb_secret_ tokens
    scrubbed = redact_secrets(f"Request failed using key {fake_secret}")
    assert fake_secret not in scrubbed
    assert "[REDACTED_SUPABASE_SECRET]" in scrubbed

    # HTTP error mapping is truthful and never leaks secret
    assert map_storage_error_to_http(StorageNotFoundError("missing")).status_code == 404
    assert map_storage_error_to_http(StorageConfigurationError("bad cfg")).status_code == 503
    unavail = map_storage_error_to_http(StorageUnavailableError(f"down {fake_secret}"))
    assert unavail.status_code == 503
    assert fake_secret not in unavail.detail


@pytest.mark.asyncio
async def test_local_object_storage_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ENV", "development")
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "storage"))

    st = LocalObjectStorage()
    key = make_workspace_object_key(12, "datasets", "sample.csv")
    data = b"a,b\n1,2\n"
    ref = await st.aupload_bytes(data, key, content_type="text/csv", workspace_id=12)
    assert ref == "storage/workspaces/12/datasets/sample.csv"
    assert await st.aexists(ref, workspace_id=12) is True
    assert await st.ahead_size(ref, workspace_id=12) == len(data)

    # Cross-workspace read returns False / raises
    with pytest.raises(StorageError, match="Cross-workspace"):
        st.download_to_path(ref, tmp_path / "stolen.csv", workspace_id=99)

    dest = tmp_path / "out.csv"
    await st.adownload_to_path(ref, dest, workspace_id=12)
    assert dest.read_bytes() == data

    assert st.list_workspace_keys(12) == ["workspaces/12/datasets/sample.csv"]
    deleted = await st.adelete_workspace_prefix(12)
    assert deleted == 1
    assert await st.aexists(ref, workspace_id=12) is False

    hc = await st.ahealth_check()
    assert hc["status"] == "healthy"
    assert hc["backend"] == "local"


@pytest.mark.asyncio
async def test_supabase_health_rejects_public_bucket_and_handles_outage(monkeypatch):
    fake_secret = "sb_secret_dummy_test_value_1122334455"
    st = SupabaseObjectStorage("https://demo.supabase.co", fake_secret, "datalyze-files", is_production=True)

    # Simulate public bucket response -> unhealthy
    class _FakePublicResp:
        status_code = 200
        def json(self):
            return {"id": "datalyze-files", "public": True}

    class _FakeClientPublic:
        def __init__(self, *args, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def get(self, url, headers=None):
            assert headers and headers.get("apikey") == fake_secret
            assert "Authorization" not in headers
            return _FakePublicResp()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClientPublic)
    hc_pub = await st.ahealth_check()
    assert hc_pub["status"] == "unhealthy"
    assert "private" in hc_pub["detail"].lower()

    # Simulate network failure -> unhealthy without leaking key
    class _FakeClientDown:
        def __init__(self, *args, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def get(self, url, headers=None):
            raise httpx.ConnectError(f"boom {fake_secret}")

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClientDown)
    hc_down = await st.ahealth_check()
    assert hc_down["status"] == "unhealthy"
    assert fake_secret not in hc_down["detail"]


@pytest.mark.asyncio
async def test_workspace_storage_quota_enforcement(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "MAX_WORKSPACE_STORAGE_MB", 1)  # 1 MiB quota
    db_path = tmp_path / "quota.db"
    eng = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}")
    Session = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with Session() as db:
            u = User(email="quota@ex.com", hashed_password="h", role="analyst")
            db.add(u)
            await db.flush()
            ws = Workspace(name="Quota WS", owner_id=u.id)
            db.add(ws)
            await db.flush()
            db.add(Dataset(
                filename="existing.csv",
                storage_path=f"storage/workspaces/{ws.id}/datasets/existing.csv",
                file_size=800_000,
                content_type="text/csv",
                workspace_id=ws.id,
            ))
            await db.commit()

            # Fits within 1 MiB
            await check_workspace_storage_quota(db, ws.id, 100_000)

            # Exceeds 1 MiB -> 413
            with pytest.raises(HTTPException) as exc:
                await check_workspace_storage_quota(db, ws.id, 400_000)
            assert exc.value.status_code == 413
    finally:
        await eng.dispose()
