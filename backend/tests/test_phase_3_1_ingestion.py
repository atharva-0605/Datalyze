import io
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
from app.core.ai_engine import AIServiceError, CloudAIEngine
from app.core.config import settings
from app.core.database import get_db
from app.core.storage import resolve_stored_path
from app.main import app
from app.models.base import Base
from app.models.dataset import Dataset
from app.models.monitor import DatasetFingerprint
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMembership


@pytest_asyncio.fixture
async def phase31_env(tmp_path, monkeypatch):
    """Isolated SQLite DB, storage directory, two workspaces, analyst & viewer users."""
    db_path = tmp_path / "phase31.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"

    engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    async with session_maker() as db:
        ws1 = Workspace(name="Lab WS 1")
        ws2 = Workspace(name="Other WS 2")
        db.add_all([ws1, ws2])
        await db.commit()
        await db.refresh(ws1)
        await db.refresh(ws2)

        analyst = User(email="analyst@example.com", hashed_password="x", role="analyst", workspace_id=ws1.id)
        viewer = User(email="viewer@example.com", hashed_password="x", role="viewer", workspace_id=ws1.id)
        outsider = User(email="outsider@example.com", hashed_password="x", role="analyst", workspace_id=ws2.id)
        db.add_all([analyst, viewer, outsider])
        await db.commit()
        await db.refresh(analyst)
        await db.refresh(viewer)
        await db.refresh(outsider)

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
            "storage_dir": storage_dir,
            "ws1": ws1,
            "ws2": ws2,
            "analyst": analyst,
            "viewer": viewer,
            "outsider": outsider,
        }
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def _make_xlsx_bytes(sheets: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)
    buf.seek(0)
    return buf.getvalue()


def test_groq_model_defaults_to_verified_active_model():
    engine = CloudAIEngine(api_key="dummy-key")
    assert settings.GROQ_MODEL == "openai/gpt-oss-20b"
    assert engine.model == settings.GROQ_MODEL


@pytest.mark.asyncio
async def test_config_and_csv_encoding_delimiter_and_non_retail_outliers(phase31_env):
    headers = {"X-Workspace-ID": str(phase31_env["ws1"].id)}

    # Semicolon-delimited cp1252 CSV with non-retail columns, negatives, and statistical outliers
    csv_text = (
        "sensor_id;temp_c;status;notes\n"
        "S-1;-12.5;ok;caf\xe9\n"
        "S-2;-10.0;ok;normal\n"
        "S-3;-11.2;ok;normal\n"
        "S-4;-10.8;ok;normal\n"
        "S-5;-11.5;ok;normal\n"
        "S-6;-10.1;ok;normal\n"
        "S-7;-11.0;ok;normal\n"
        "S-8;-10.4;ok;normal\n"
        "S-9;95.0;spike;valid extreme\n"
    )
    csv_bytes = csv_text.encode("cp1252")

    with patch(
        "app.core.ai_engine.cloud_ai_engine.generate_insight",
        new=AsyncMock(side_effect=AIServiceError("offline", code="network_error")),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            cfg = await client.get("/api/v1/datasets/config", headers=headers)
            assert cfg.status_code == 200
            assert cfg.json()["max_upload_size_mb"] == settings.MAX_UPLOAD_SIZE_MB

            up = await client.post(
                "/api/v1/datasets/upload",
                headers=headers,
                files={"file": ("sensors.csv", csv_bytes, "text/csv")},
            )
            assert up.status_code == 201, up.text
            ds = up.json()

    hr = ds["health_report"]
    assert hr["ingestion_meta"]["delimiter"] == ";"
    assert hr["ingestion_meta"]["encoding"] == "cp1252"
    # Arbitrary columns preserved without forced retail renaming
    assert list(hr["columns"].keys()) == ["sensor_id", "temp_c", "status", "notes"]
    assert hr["columns"]["temp_c"]["inferred_type"] == "numeric"
    assert hr["columns"]["temp_c"]["negative_count"] == 8
    # Outlier detected as informational only — NOT penalized
    assert hr["columns"]["temp_c"]["outliers"]["count"] == 1
    assert any(a["kind"] == "statistical_outliers" and a["severity"] == "info" for a in hr["anomalies"])
    assert hr["health_score"] == 100.0
    assert hr["score_breakdown"]["completeness_score"] == 100.0
    assert hr["score_breakdown"]["uniqueness_score"] == 100.0
    assert hr["score_breakdown"]["consistency_score"] == 100.0

    # Verify drift monitor recorded numeric mean/std even on raw-loaded CSV upload
    async with phase31_env["session_maker"]() as db:
        fps = (
            await db.execute(
                select(DatasetFingerprint).where(
                    DatasetFingerprint.upload_id == ds["uuid"],
                    DatasetFingerprint.column_name == "temp_c",
                )
            )
        ).scalars().all()
        assert len(fps) == 1
        assert fps[0].mean_value is not None


@pytest.mark.asyncio
async def test_multi_sheet_excel_and_download_integrity(phase31_env):
    headers = {"X-Workspace-ID": str(phase31_env["ws1"].id)}
    sheet1 = pd.DataFrame({"ignore_col": [1, 2]})
    sheet2 = pd.DataFrame({"lab_sample": ["A", "B", "C"], "ph_level": [6.8, 7.1, 7.4]})
    xlsx_bytes = _make_xlsx_bytes({"Summary": sheet1, "Measurements": sheet2})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Preview headers exposes sheet list
        prev = await client.post(
            "/api/v1/schema/preview-headers",
            headers=headers,
            files={"file": ("lab.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert prev.status_code == 200, prev.text
        prev_body = prev.json()
        assert prev_body["available_sheets"] == ["Summary", "Measurements"]

        up = await client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            data={"sheet_name": "Measurements"},
            files={"file": ("lab.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert up.status_code == 201, up.text
        ds = up.json()
        assert ds["health_report"]["ingestion_meta"]["selected_sheet"] == "Measurements"
        assert ds["row_count"] == 3
        assert list(ds["health_report"]["columns"].keys()) == ["lab_sample", "ph_level"]

        # Heal xlsx and verify download MIME types & extensions
        heal = await client.post(
            f"/api/v1/datasets/{ds['uuid']}/heal",
            headers=headers,
            json={"drop_duplicates": False, "fill_missing": True, "trim_whitespace": True},
        )
        assert heal.status_code == 200, heal.text
        healed_uuid = heal.json()["dataset_uuid"]

        dl_orig = await client.get(f"/api/v1/datasets/{ds['uuid']}/download", headers=headers)
        assert dl_orig.status_code == 200
        assert dl_orig.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert dl_orig.content[:2] == b"PK"

        dl_healed = await client.get(f"/api/v1/datasets/{healed_uuid}/download-healed", headers=headers)
        assert dl_healed.status_code == 200
        assert dl_healed.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert dl_healed.content[:2] == b"PK"


@pytest.mark.asyncio
async def test_rejects_empty_header_only_malformed_unsupported_and_oversized(phase31_env, monkeypatch):
    headers = {"X-Workspace-ID": str(phase31_env["ws1"].id)}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 0-byte file
        r_empty = await client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            files={"file": ("empty.csv", b"", "text/csv")},
        )
        assert r_empty.status_code == 400

        # Header-only CSV (0 data rows)
        r_hdr = await client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            files={"file": ("headers_only.csv", b"col_a,col_b\n", "text/csv")},
        )
        assert r_hdr.status_code == 400

        # Fake binary disguised as .xlsx
        r_fake_xlsx = await client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            files={"file": ("fake.xlsx", b"not-a-zip-file-at-all", "application/octet-stream")},
        )
        assert r_fake_xlsx.status_code == 400

        # Unsupported extension
        r_ext = await client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            files={"file": ("payload.exe", b"MZ123", "application/octet-stream")},
        )
        assert r_ext.status_code == 400

        # Oversized file (>1 MB when patched)
        monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)
        big_csv = b"a,b\n" + (b"1,2\n" * 300_000)  # ~1.2 MB
        r_big = await client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            files={"file": ("huge.csv", big_csv, "text/csv")},
        )
        assert r_big.status_code == 413

    # No orphan DB rows or leftover files in storage
    async with phase31_env["session_maker"]() as db:
        rows = (await db.execute(select(Dataset))).scalars().all()
        assert len(rows) == 0
    ds_dir = phase31_env["storage_dir"] / "workspaces" / str(phase31_env["ws1"].id) / "datasets"
    if ds_dir.exists():
        assert list(ds_dir.iterdir()) == []


@pytest.mark.asyncio
async def test_duplicate_unnamed_headers_mixed_types_cleaning_and_idempotency(phase31_env):
    headers = {"X-Workspace-ID": str(phase31_env["ws1"].id)}
    raw_csv = (
        "val,val,,region,empty_col\n"
        "10, 100 ,x,North,\n"
        "20, 200 ,y,North,\n"
        "30, 300 ,z,South,\n"
        "40, bad ,w,North,\n"
        ", 500 ,v,North,\n"
        "10, 100 ,x,North,\n"
    ).encode("utf-8")

    with patch(
        "app.core.ai_engine.cloud_ai_engine.generate_insight",
        new=AsyncMock(side_effect=AIServiceError("quota exceeded", code="rate_limit")),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            up = await client.post(
                "/api/v1/datasets/upload",
                headers=headers,
                files={"file": ("messy.csv", raw_csv, "text/csv")},
            )
            assert up.status_code == 201, up.text
            ds = up.json()

            hr = ds["health_report"]
            cols = list(hr["columns"].keys())
            assert "val" in cols and "val_dup1" in cols and "column_3" in cols
            assert len(hr["ingestion_meta"]["warnings"]) >= 2
            assert hr["columns"]["val_dup1"]["inferred_type"] == "mixed_numeric"
            assert hr["columns"]["val_dup1"]["mismatch_count"] == 1
            assert hr["columns"]["empty_col"]["inferred_type"] == "empty"
            assert hr["summary"]["duplicate_rows"] == 1

            orig_path = resolve_stored_path(ds["storage_path"])
            orig_bytes_before = orig_path.read_bytes()

            # Heal with drop_duplicates=False, fill_missing=True, numeric_strategy="median", trim_whitespace=True
            heal1 = await client.post(
                f"/api/v1/datasets/{ds['uuid']}/heal",
                headers=headers,
                json={
                    "drop_duplicates": False,
                    "fill_missing": True,
                    "trim_whitespace": True,
                    "coerce_types": True,
                    "numeric_strategy": "median",
                    "categorical_strategy": "mode",
                },
            )
            assert heal1.status_code == 200, heal1.text
            h1 = heal1.json()
            c1 = h1["changes_made"]

            # Honored user options
            assert c1["duplicates_removed"] == 0
            assert c1["rows_before"] == 6 and c1["rows_after"] == 6
            assert c1["whitespace_trimmed_cells"] > 0
            assert c1["columns_imputed"]["val"]["strategy"] == "median"
            assert any("empty_col" in msg for msg in c1["unresolved_issues"])
            # Score < 100 because empty_col and duplicate row remain unresolved
            assert h1["new_health_score"] < 100.0
            assert h1["healed_profile"]["original_dataset_uuid"] == ds["uuid"]

            # Original file untouched byte-for-byte
            assert orig_path.read_bytes() == orig_bytes_before

            # Repeated heal avoids healed_healed_ bloat and preserves row count
            heal2 = await client.post(
                f"/api/v1/datasets/{h1['dataset_uuid']}/heal",
                headers=headers,
                json={"drop_duplicates": False, "fill_missing": True, "trim_whitespace": True},
            )
            assert heal2.status_code == 200, heal2.text
            h2 = heal2.json()
            assert not h2["healed_filename"].lower().startswith("healed_healed_")
            assert h2["changes_made"]["rows_after"] == 6

            # Structured anomaly explanation works deterministically when AI is unavailable
            exp = await client.get(
                f"/api/v1/datasets/{ds['uuid']}/anomaly-explanations",
                headers=headers,
                params={"column_name": "val", "anomaly_kind": "missing_values"},
            )
            assert exp.status_code == 200, exp.text
            exp_body = exp.json()
            assert "Verified finding:" in exp_body["explanation_text"]
            assert "missing values" in exp_body["explanation_text"].lower()
            assert "unavailable" in exp_body["explanation_text"].lower()
            # 'val' has only 1 missing row, so misleading single-bar concentration chart is suppressed
            assert exp_body["chart_data"] == []
            assert "no concentration pattern" in exp_body["explanation_text"].lower()

            # CSV download MIME type
            dl_csv = await client.get(f"/api/v1/datasets/{h1['dataset_uuid']}/download-healed", headers=headers)
            assert dl_csv.status_code == 200
            assert dl_csv.headers["content-type"].startswith("text/csv")


@pytest.mark.asyncio
async def test_rbac_viewer_blocked_and_workspace_isolation(phase31_env):
    ws1_headers = {"X-Workspace-ID": str(phase31_env["ws1"].id)}
    ws2_headers = {"X-Workspace-ID": str(phase31_env["ws2"].id)}
    csv_bytes = b"item,qty\nbolt,10\nnut,20\n"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Analyst uploads into ws1
        up = await client.post(
            "/api/v1/datasets/upload",
            headers=ws1_headers,
            files={"file": ("parts.csv", csv_bytes, "text/csv")},
        )
        assert up.status_code == 201
        ds_uuid = up.json()["uuid"]

        # Switch to Viewer in ws1
        app.dependency_overrides[get_current_user] = lambda: phase31_env["viewer"]
        v_up = await client.post(
            "/api/v1/datasets/upload",
            headers=ws1_headers,
            files={"file": ("blocked.csv", csv_bytes, "text/csv")},
        )
        assert v_up.status_code == 403
        v_heal = await client.post(f"/api/v1/datasets/{ds_uuid}/heal", headers=ws1_headers, json={})
        assert v_heal.status_code == 403
        v_dl = await client.get(f"/api/v1/datasets/{ds_uuid}/download", headers=ws1_headers)
        assert v_dl.status_code == 200

        # Switch to Outsider in ws2 — strict tenant isolation
        app.dependency_overrides[get_current_user] = lambda: phase31_env["outsider"]
        o_get = await client.get(f"/api/v1/datasets/{ds_uuid}", headers=ws2_headers)
        assert o_get.status_code == 404
        o_dl = await client.get(f"/api/v1/datasets/{ds_uuid}/download", headers=ws2_headers)
        assert o_dl.status_code == 404
        o_heal = await client.post(f"/api/v1/datasets/{ds_uuid}/heal", headers=ws2_headers, json={})
        assert o_heal.status_code == 404
        o_exp = await client.get(
            f"/api/v1/datasets/{ds_uuid}/anomaly-explanations",
            headers=ws2_headers,
            params={"column_name": "qty", "anomaly_kind": "missing_values"},
        )
        assert o_exp.status_code == 404
