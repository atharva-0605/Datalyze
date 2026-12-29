import os
import ssl
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.api.analytics import _load_dataset_df
from app.core.config import settings
from app.core.database import normalize_database_url, parse_database_url
from app.migrations.v001_workspace_membership import run_v001_migration
from app.migrations.v002_persistence import run_v002_migration
from app.models.base import Base
from app.models.dataset import Dataset
from app.models.insight import Insight, Report  # noqa: F401 - register mappers for standalone runs
from app.models.report import ExecutiveReport  # noqa: F401 - register mapper for standalone runs
from app.models.template import Template  # noqa: F401 - register mapper for standalone runs
from app.models.widget import Widget  # noqa: F401 - register mapper for standalone runs
from app.models.workspace import Workspace  # noqa: F401 - register mapper for standalone runs
from app.models.user import User  # noqa: F401 - register mapper for standalone runs
from app.services.ml_engine import ml_engine_service


def test_postgres_url_normalization_ssl_and_prod_sqlite_guard():
    # Neon-style URL with sslmode + channel_binding
    clean_url, cargs = parse_database_url(
        "postgresql://user:pass@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require",
        env="production",
    )
    assert clean_url == "postgresql+asyncpg://user:pass@ep-demo.us-east-2.aws.neon.tech/neondb"
    assert "sslmode" not in clean_url
    assert "channel_binding" not in clean_url
    assert isinstance(cargs["ssl"], ssl.SSLContext)
    assert cargs["ssl"].verify_mode == ssl.CERT_REQUIRED

    # Legacy postgres:// scheme
    clean_url2, cargs2 = parse_database_url("postgres://u:p@host:5432/db?sslmode=verify-full", env="production")
    assert clean_url2.startswith("postgresql+asyncpg://")
    assert isinstance(cargs2["ssl"], ssl.SSLContext)
    assert cargs2["ssl"].check_hostname is True

    # Production rejects SQLite and sslmode=disable
    with pytest.raises(RuntimeError, match="SQLite is disallowed"):
        parse_database_url("sqlite+aiosqlite:///./datalyze.db", env="production")
    with pytest.raises(RuntimeError, match="sslmode=disable"):
        parse_database_url("postgresql://u:p@h:5432/db?sslmode=disable", env="production")

    # Unsupported scheme rejected
    with pytest.raises(RuntimeError, match="Unsupported DATABASE_URL"):
        normalize_database_url("mysql://u:p@h/db")

    # Local dev SQLite remains allowed
    dev_url, dev_args = parse_database_url("sqlite:///./local.db", env="development")
    assert dev_url == "sqlite+aiosqlite:///./local.db"
    assert dev_args == {"check_same_thread": False}


def test_alembic_env_imports_all_models():
    import importlib.util
    env_path = os.path.join(BACKEND_DIR, "alembic", "env.py")
    src = open(env_path, "r", encoding="utf-8").read()
    assert "ReportShareLink" in src
    assert "DigestDeliveryLog" in src
    assert "parse_database_url" in src


def test_silhouette_sampling_reproducibility_and_small_dataset():
    rng = np.random.default_rng(7)
    df_large = pd.DataFrame({
        "a": np.concatenate([rng.normal(0, 1, 800), rng.normal(6, 1, 800)]),
        "b": np.concatenate([rng.normal(0, 1, 800), rng.normal(6, 1, 800)]),
    })
    res1 = ml_engine_service.kmeans_multivariate(df_large, ["a", "b"], k=2, random_state=42)
    res2 = ml_engine_service.kmeans_multivariate(df_large, ["a", "b"], k=2, random_state=42)

    assert res1["silhouette_sampled"] is True
    assert res1["silhouette_sample_size"] == 1000
    assert res1["silhouette_score"] == res2["silhouette_score"]
    assert "sample of 1000 of 1600" in res1["evaluation_note"]

    # Small dataset uses full exact silhouette evaluation
    df_small = df_large.iloc[:60].reset_index(drop=True)
    res_small = ml_engine_service.kmeans_multivariate(df_small, ["a", "b"], k=2, random_state=42)
    assert res_small["silhouette_sampled"] is False
    assert res_small["silhouette_sample_size"] == 60


def test_oversized_analytics_dataset_rejected(monkeypatch):
    monkeypatch.setattr(settings, "MAX_ANALYTICS_ROWS", 100)
    oversized = Dataset(
        uuid="big-1",
        filename="big.csv",
        content_type="text/csv",
        file_size=1024,
        storage_path="storage/workspaces/1/datasets/big.csv",
        row_count=500,
        workspace_id=1,
    )
    with pytest.raises(HTTPException) as exc:
        _load_dataset_df(oversized)
    assert exc.value.status_code == 413


@pytest.mark.asyncio
async def test_startup_migrations_with_isolated_sqlite(tmp_path):
    db_path = tmp_path / "compat_mig.db"
    eng = create_async_engine(
        f"sqlite+aiosqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    try:
        async with eng.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(text("INSERT INTO users (id, email, hashed_password, role, is_active, workspace_id, created_at) VALUES (1, 'pg@ex.com', 'h', 'analyst', 1, 1, '2026-01-01T00:00:00+00:00')"))
            await conn.execute(text("INSERT INTO workspaces (id, name, owner_id, created_at) VALUES (1, 'WS1', 1, '2026-01-01T00:00:00+00:00')"))
            await conn.execute(text("INSERT INTO executive_reports (workspace_id, file_path, created_at) VALUES (1, 'storage/exports/a.pptx', '2026-01-02T00:00:00+00:00')"))

        assert await run_v001_migration(eng) is True
        assert await run_v001_migration(eng) is False
        assert await run_v002_migration(eng) is True
        assert await run_v002_migration(eng) is False

        async with eng.begin() as conn:
            wm = (await conn.execute(text("SELECT role FROM workspace_memberships WHERE workspace_id=1 AND user_id=1;"))).scalar()
            rep = (await conn.execute(text("SELECT report_type FROM reports WHERE workspace_id=1;"))).scalar()
        assert wm == "owner"
        assert rep == "PPTX"
    finally:
        await eng.dispose()
