import os
import sys
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import numpy as np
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
from app.core.ai_engine import AIServiceError
from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.base import Base
from app.models.monitor import DatasetFingerprint
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMembership


@pytest_asyncio.fixture
async def phase32_env(tmp_path, monkeypatch):
    db_path = tmp_path / "phase32.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"

    engine = create_async_engine(db_url, connect_args={"check_same_thread": False})
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(settings, "STORAGE_DIR", str(storage_dir))

    async with session_maker() as db:
        ws1 = Workspace(name="Science WS")
        ws2 = Workspace(name="Isolated WS")
        db.add_all([ws1, ws2])
        await db.commit()
        await db.refresh(ws1)
        await db.refresh(ws2)

        analyst = User(email="analyst32@example.com", hashed_password="x", role="analyst", workspace_id=ws1.id)
        viewer = User(email="viewer32@example.com", hashed_password="x", role="viewer", workspace_id=ws1.id)
        outsider = User(email="outsider32@example.com", hashed_password="x", role="analyst", workspace_id=ws2.id)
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
            "ws1": ws1,
            "ws2": ws2,
            "analyst": analyst,
            "viewer": viewer,
            "outsider": outsider,
        }
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def _upload_df(client: AsyncClient, headers: dict, filename: str, df: pd.DataFrame) -> dict:
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    resp = await client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": (filename, csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_stats_kpis_grouping_filters_correlations_and_full_dataset(phase32_env):
    headers = {"X-Workspace-ID": str(phase32_env["ws1"].id)}
    # 150-row non-retail telemetry dataset (>100 rows to verify NO preview truncation!)
    rows = []
    base = datetime(2025, 1, 1)
    for i in range(150):
        rows.append({
            "recorded_at": (base + timedelta(days=i)).strftime("%Y-%m-%d"),
            "zone": "North" if i % 2 == 0 else "South",
            "temp_c": float(10 + i * 0.5) if i != 0 else np.nan,  # 1 missing
            "humidity_pct": float(80 - i * 0.2),
            "constant_flag": 1.0,
        })
    df = pd.DataFrame(rows)

    with patch(
        "app.core.ai_engine.cloud_ai_engine.generate_insight",
        new=AsyncMock(side_effect=AIServiceError("offline", code="network_error")),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            ds = await _upload_df(client, headers, "telemetry.csv", df)

            # Full-dataset stats (all 150 rows, 1 missing in temp_c -> count=149)
            resp = await client.post(
                "/api/v1/analytics/stats",
                headers=headers,
                json={
                    "dataset_uuid": ds["uuid"],
                    "group_by": "zone",
                    "metric_column": "temp_c",
                    "aggregation": "mean",
                },
            )
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["total_rows"] == 150
            assert body["filtered_rows"] == 150
            assert body["kpis"]["temp_c"]["count"] == 149
            expected_mean = float(df["temp_c"].dropna().mean())
            assert abs(body["kpis"]["temp_c"]["mean"] - expected_mean) < 1e-2
            assert abs(body["kpis"]["temp_c"]["median"] - float(df["temp_c"].dropna().median())) < 1e-2
            assert abs(body["kpis"]["temp_c"]["min"] - float(df["temp_c"].dropna().min())) < 1e-2
            assert abs(body["kpis"]["temp_c"]["max"] - float(df["temp_c"].dropna().max())) < 1e-2
            assert abs(body["kpis"]["temp_c"]["std"] - float(df["temp_c"].dropna().std(ddof=1))) < 1e-2
            assert body["grouped"]["total_groups"] == 2
            assert "does not imply causation" in body["correlations"]["note"].lower()
            # Constant column excluded from correlation matrix
            assert "constant_flag" not in body["correlations"]["columns"]

            # Categorical + numeric range filter applied consistently to KPIs & grouping
            filt_resp = await client.post(
                "/api/v1/analytics/stats",
                headers=headers,
                json={
                    "dataset_uuid": ds["uuid"],
                    "filters": [
                        {"column": "zone", "operator": "eq", "value": "South"},
                        {"column": "humidity_pct", "operator": "range", "min_value": 60, "max_value": 75},
                    ],
                    "group_by": "recorded_at",
                    "metric_column": "temp_c",
                    "aggregation": "sum",
                    "time_granularity": "month",
                },
            )
            assert filt_resp.status_code == 200, filt_resp.text
            fb = filt_resp.json()
            expected_df = df[(df["zone"] == "South") & (df["humidity_pct"] >= 60) & (df["humidity_pct"] <= 75)]
            assert fb["filtered_rows"] == len(expected_df)
            assert abs(fb["kpis"]["temp_c"]["sum"] - float(expected_df["temp_c"].sum())) < 1e-2
            assert fb["grouped"]["time_granularity"] == "month"

            # Incompatible aggregation on categorical column rejected explicitly (400)
            bad = await client.post(
                "/api/v1/analytics/stats",
                headers=headers,
                json={
                    "dataset_uuid": ds["uuid"],
                    "group_by": "zone",
                    "metric_column": "zone",
                    "aggregation": "mean",
                },
            )
            assert bad.status_code == 400

            # All-missing group returns None, NOT 0
            all_null_df = pd.DataFrame({"grp": ["A", "A", "B", "B"], "val": [10.0, 20.0, np.nan, np.nan]})
            null_ds = await _upload_df(client, headers, "null_grp.csv", all_null_df)
            null_resp = await client.post(
                "/api/v1/analytics/stats",
                headers=headers,
                json={
                    "dataset_uuid": null_ds["uuid"],
                    "group_by": "grp",
                    "metric_column": "val",
                    "aggregation": "sum",
                },
            )
            assert null_resp.status_code == 200
            series_map = {s["group"]: s["value"] for s in null_resp.json()["grouped"]["series"]}
            assert series_map["A"] == 30.0
            assert series_map["B"] is None

            # Distribution histogram
            dist = await client.post(
                "/api/v1/analytics/distribution",
                headers=headers,
                json={"dataset_uuid": ds["uuid"], "column": "temp_c", "bins": 8},
            )
            assert dist.status_code == 200
            assert dist.json()["count"] == 149
            assert dist.json()["missing_count"] == 1
            assert len(dist.json()["bins"]) == 8


@pytest.mark.asyncio
async def test_time_series_forecasting_chronological_eval_and_rejection(phase32_env):
    headers = {"X-Workspace-ID": str(phase32_env["ws1"].id)}
    base = datetime(2025, 1, 1)
    # Linear trend with mild noise + one zero value (verifies MAPE omitted when 0 present!)
    dates = [(base + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(25)]
    vals = [float(i * 2.0 + (i % 3) * 0.5) for i in range(25)]
    df = pd.DataFrame({"obs_date": dates[::-1], "metric": vals[::-1]})  # intentionally unsorted!
    # Also append duplicate timestamp row
    df = pd.concat([df, pd.DataFrame({"obs_date": [dates[5]], "metric": [12.0]})], ignore_index=True)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ds = await _upload_df(client, headers, "ts_series.csv", df)

        fc = await client.post(
            "/api/v1/analytics/forecast",
            headers=headers,
            json={
                "dataset_uuid": ds["uuid"],
                "date_column": "obs_date",
                "target_column": "metric",
                "horizon_days": 5,
                "what_if_growth": 10.0,
            },
        )
        assert fc.status_code == 200, fc.text
        fb = fc.json()
        assert fb["observations_used"] == 25
        assert fb["duplicate_timestamps_aggregated"] == 1
        assert fb["cadence"] == "daily"
        assert fb["evaluation"] is not None
        assert fb["evaluation"]["train_size"] == 20
        assert fb["evaluation"]["test_size"] == 5
        assert fb["evaluation"]["model_metrics"]["mae"] is not None
        assert fb["evaluation"]["model_metrics"]["rmse"] is not None
        # Test holdout values [20..24] are strictly positive, so MAPE is mathematically valid
        assert fb["evaluation"]["model_metrics"]["mape"] is not None
        assert fb["evaluation"]["model_metrics"]["mape"] < 5.0
        assert fb["evaluation"]["beats_naive_baseline"] is True
        assert fb["interval_valid"] is True
        assert len(fb["forecast"]) == 5
        assert fb["forecast"][0]["lower_95"] < fb["forecast"][0]["predicted"] < fb["forecast"][0]["upper_95"]

        # Series with a zero inside the chronological test window -> MAPE MUST be omitted (None)
        zero_test_vals = [float(i + 5) for i in range(12)]
        zero_test_vals[-1] = 0.0
        zero_ds = await _upload_df(
            client,
            headers,
            "zero_test_ts.csv",
            pd.DataFrame({"obs_date": [(base + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(12)], "metric": zero_test_vals}),
        )
        zero_fc = await client.post(
            "/api/v1/analytics/forecast",
            headers=headers,
            json={"dataset_uuid": zero_ds["uuid"], "date_column": "obs_date", "target_column": "metric", "horizon_days": 3},
        )
        assert zero_fc.status_code == 200
        assert zero_fc.json()["evaluation"]["model_metrics"]["mape"] is None
        assert zero_fc.json()["evaluation"]["model_metrics"]["mape_note"] is not None

        # Insufficient dataset (< 5 observations) rejected truthfully
        tiny_ds = await _upload_df(
            client,
            headers,
            "tiny_ts.csv",
            pd.DataFrame({"obs_date": ["2025-01-01", "2025-01-02", "2025-01-03"], "metric": [1.0, 2.0, 3.0]}),
        )
        bad_fc = await client.post(
            "/api/v1/analytics/forecast",
            headers=headers,
            json={"dataset_uuid": tiny_ds["uuid"], "date_column": "obs_date", "target_column": "metric", "horizon_days": 3},
        )
        assert bad_fc.status_code == 400


@pytest.mark.asyncio
async def test_multivariate_clustering_reproducible_and_neutral_labels(phase32_env):
    headers = {"X-Workspace-ID": str(phase32_env["ws1"].id)}
    rng = np.random.default_rng(7)
    g1 = rng.normal(loc=[0, 0], scale=0.3, size=(12, 2))
    g2 = rng.normal(loc=[10, 10], scale=0.3, size=(12, 2))
    pts = np.vstack([g1, g2])
    df = pd.DataFrame({"feat_a": pts[:, 0], "feat_b": pts[:, 1], "const_col": 5.0})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ds = await _upload_df(client, headers, "clusters.csv", df)

        c1 = await client.post(
            "/api/v1/analytics/cluster",
            headers=headers,
            json={"dataset_uuid": ds["uuid"], "feature_columns": ["feat_a", "feat_b"], "k": 2},
        )
        assert c1.status_code == 200, c1.text
        b1 = c1.json()
        assert b1["samples_used"] == 24
        assert b1["silhouette_score"] > 0.85
        assert b1["pca_used"] is True
        assert set(b1["labels"].values()) == {"Cluster 0", "Cluster 1"}
        assert "not prediction accuracy" in b1["evaluation_note"].lower()

        # Reproducibility check
        c2 = await client.post(
            "/api/v1/analytics/cluster",
            headers=headers,
            json={"dataset_uuid": ds["uuid"], "feature_columns": ["feat_a", "feat_b"], "k": 2},
        )
        assert c2.status_code == 200
        assert [a["cluster_id"] for a in c1.json()["assignments"]] == [a["cluster_id"] for a in c2.json()["assignments"]]

        # Zero-variance feature rejected
        bad_const = await client.post(
            "/api/v1/analytics/cluster",
            headers=headers,
            json={"dataset_uuid": ds["uuid"], "feature_columns": ["const_col"], "k": 2},
        )
        assert bad_const.status_code == 400


@pytest.mark.asyncio
async def test_drift_baseline_comparison_incompatible_and_insufficient(phase32_env):
    headers = {"X-Workspace-ID": str(phase32_env["ws1"].id)}
    base_df = pd.DataFrame({
        "reading": [10.0, 10.2, 9.8, 10.1, 10.3, 9.9, 10.0, 10.2, 9.7, 10.1],
        "mode": ["A", "A", "A", "A", "A", "B", "B", "B", "B", "B"],
    })
    shifted_df = pd.DataFrame({
        "reading": [50.0, 52.0, 49.0, 51.0, 53.0, 48.0, 50.5, 51.5, 49.5, 52.5],
        "mode": ["C", "C", "C", "C", "C", "C", "C", "C", "C", "C"],
    })
    disjoint_df = pd.DataFrame({"x1": [1, 2, 3, 4, 5, 6], "y1": [7, 8, 9, 10, 11, 12]})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ds_base = await _upload_df(client, headers, "base.csv", base_df)
        # First upload MUST be marked BASELINE (never falsely STABLE/DRIFTED)
        async with phase32_env["session_maker"]() as db:
            fps = (
                await db.execute(select(DatasetFingerprint).where(DatasetFingerprint.upload_id == ds_base["uuid"]))
            ).scalars().all()
            assert len(fps) == 2
            assert all(fp.drift_status == "BASELINE" for fp in fps)

        ds_shift = await _upload_df(client, headers, "shifted.csv", shifted_df)
        cmp_resp = await client.post(
            "/api/v1/analytics/drift/compare",
            headers=headers,
            json={"baseline_dataset_uuid": ds_base["uuid"], "current_dataset_uuid": ds_shift["uuid"]},
        )
        assert cmp_resp.status_code == 200, cmp_resp.text
        cb = cmp_resp.json()
        assert cb["compatible"] is True
        assert cb["status"] == "DRIFTED"
        col_map = {c["column_name"]: c for c in cb["columns"]}
        assert col_map["reading"]["test_used"] == "ks_2samp"
        assert col_map["reading"]["drift_status"] == "DRIFTED"
        assert col_map["mode"]["drift_status"] == "DRIFTED"

        # Disjoint schemas reported as INCOMPATIBLE
        ds_disjoint = await _upload_df(client, headers, "disjoint.csv", disjoint_df)
        incomp = await client.post(
            "/api/v1/analytics/drift/compare",
            headers=headers,
            json={"baseline_dataset_uuid": ds_base["uuid"], "current_dataset_uuid": ds_disjoint["uuid"]},
        )
        assert incomp.status_code == 200
        assert incomp.json()["compatible"] is False
        assert incomp.json()["status"] == "INCOMPATIBLE"


@pytest.mark.asyncio
async def test_widget_dataset_isolation_viewer_rbac_and_cross_tenant(phase32_env):
    ws1_headers = {"X-Workspace-ID": str(phase32_env["ws1"].id)}
    ws2_headers = {"X-Workspace-ID": str(phase32_env["ws2"].id)}
    df = pd.DataFrame({
        "dt": [(datetime(2025, 1, 1) + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(10)],
        "m1": [float(i + 1) for i in range(10)],
        "m2": [float((i + 1) * 2) for i in range(10)],
    })

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ds1 = await _upload_df(client, ws1_headers, "ws1_data.csv", df)

        # Persist widget bound to ds1
        w = await client.post(
            "/api/v1/widgets/",
            headers=ws1_headers,
            json={
                "title": "Metric Over Time",
                "type": "line",
                "xAxisColumn": "dt",
                "yAxisColumn": "m1",
                "dataset_uuid": ds1["uuid"],
            },
        )
        assert w.status_code == 201, w.text

        # Outsider in ws2 cannot bind widget to ws1 dataset UUID or read ws1 stats/ML
        app.dependency_overrides[get_current_user] = lambda: phase32_env["outsider"]
        w_bad = await client.post(
            "/api/v1/widgets/",
            headers=ws2_headers,
            json={"title": "Steal", "type": "bar", "dataset_uuid": ds1["uuid"]},
        )
        assert w_bad.status_code == 404
        s_bad = await client.post("/api/v1/analytics/stats", headers=ws2_headers, json={"dataset_uuid": ds1["uuid"]})
        assert s_bad.status_code == 404

        # Viewer in ws1 can read stats & list widgets, CANNOT create widget or run ML write/compute
        app.dependency_overrides[get_current_user] = lambda: phase32_env["viewer"]
        v_stats = await client.post("/api/v1/analytics/stats", headers=ws1_headers, json={"dataset_uuid": ds1["uuid"]})
        assert v_stats.status_code == 200
        v_widgets = await client.get("/api/v1/widgets/", headers=ws1_headers, params={"dataset_uuid": ds1["uuid"]})
        assert v_widgets.status_code == 200 and len(v_widgets.json()) == 1
        v_create = await client.post(
            "/api/v1/widgets/",
            headers=ws1_headers,
            json={"title": "Nope", "type": "bar", "dataset_uuid": ds1["uuid"]},
        )
        assert v_create.status_code == 403
        v_fc = await client.post(
            "/api/v1/analytics/forecast",
            headers=ws1_headers,
            json={"dataset_uuid": ds1["uuid"], "date_column": "dt", "target_column": "m1"},
        )
        assert v_fc.status_code == 403
        v_cl = await client.post(
            "/api/v1/analytics/cluster",
            headers=ws1_headers,
            json={"dataset_uuid": ds1["uuid"], "feature_columns": ["m1", "m2"], "k": 2},
        )
        assert v_cl.status_code == 403
