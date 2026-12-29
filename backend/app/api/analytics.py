import asyncio
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import (
    ALL_WORKSPACE_ROLES,
    ANALYST_AND_ABOVE,
    WorkspaceAccess,
    require_workspace_roles,
)
from app.core.ai_engine import AIServiceError
from app.core.config import settings
from app.core.database import get_db
from app.models.dataset import Dataset
from app.services.analytics_engine import analytics_engine_service
from app.services.doctor import doctor_service
from app.services.drift_monitor import drift_monitor_service
from app.services.insights import ai_insight_narrator
from app.services.ml_engine import ml_engine_service

logger = logging.getLogger("app.api.analytics")
router = APIRouter()

_heavy_task_semaphore = asyncio.Semaphore(max(1, int(settings.MAX_CONCURRENT_HEAVY_TASKS)))


async def _acquire_heavy_slot(timeout_seconds: float = 5.0) -> None:
    try:
        await asyncio.wait_for(_heavy_task_semaphore.acquire(), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Analytics engine is currently busy with other jobs. Please retry in a few seconds.",
        )


async def _get_workspace_dataset(db: AsyncSession, workspace_id: int, dataset_uuid: str) -> Dataset:
    result = await db.execute(
        select(Dataset).where(
            Dataset.uuid == dataset_uuid,
            Dataset.workspace_id == workspace_id,
        )
    )
    dataset = result.scalars().first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found in this workspace context.",
        )
    return dataset


def _load_dataset_df(dataset: Dataset):
    max_rows = max(100, int(settings.MAX_ANALYTICS_ROWS))
    if dataset.row_count is not None and dataset.row_count > max_rows:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=(
                f"Dataset has {dataset.row_count:,} rows, exceeding the configured "
                f"analytics limit of {max_rows:,} rows."
            ),
        )
    try:
        df = doctor_service.load_dataframe(dataset.storage_path, workspace_id=dataset.workspace_id)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset storage file not found.",
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to load dataset file for analytics.",
        )
    if len(df) > max_rows:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=(
                f"Dataset has {len(df):,} rows, exceeding the configured "
                f"analytics limit of {max_rows:,} rows."
            ),
        )
    return df


class AnalyticsFilter(BaseModel):
    column: str
    operator: str = "eq"  # eq, in, range, date_range
    value: Optional[Any] = None
    min_value: Optional[Any] = None
    max_value: Optional[Any] = None


class StatsRequest(BaseModel):
    dataset_uuid: str
    filters: Optional[List[AnalyticsFilter]] = None
    group_by: Optional[str] = None
    metric_column: Optional[str] = None
    aggregation: str = "mean"
    time_granularity: Optional[str] = None
    max_groups: int = Field(default=50, ge=1, le=200)


class DistributionRequest(BaseModel):
    dataset_uuid: str
    column: str
    bins: int = Field(default=12, ge=2, le=50)
    filters: Optional[List[AnalyticsFilter]] = None


class DriftCompareRequest(BaseModel):
    baseline_dataset_uuid: str
    current_dataset_uuid: str


class ForecastRequest(BaseModel):
    dataset_uuid: str
    target_column: str
    date_column: Optional[str] = None
    horizon_days: int = Field(default=14, ge=1, le=365)
    what_if_growth: float = 0.0


class NarrateRequest(BaseModel):
    columns_metadata: Dict[str, Any]
    chart_data: Optional[List[Dict[str, Any]]] = None
    dataset_uuid: Optional[str] = None


class ClusterRequest(BaseModel):
    dataset_uuid: str
    target_column: Optional[str] = None
    feature_columns: Optional[List[str]] = None
    k: int = Field(default=3, ge=2, le=12)


@router.post("/stats", response_model=Dict[str, Any])
async def get_dataset_stats(
    payload: StatsRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Full-dataset, domain-independent statistical analytics, KPIs, filtering, grouping, and correlations."""
    dataset = await _get_workspace_dataset(db, access.workspace_id, payload.dataset_uuid)
    df = _load_dataset_df(dataset)
    filters = [f.model_dump() for f in payload.filters] if payload.filters else None

    try:
        stats = analytics_engine_service.compute_stats(
            df=df,
            filters=filters,
            group_by=payload.group_by,
            metric_column=payload.metric_column,
            aggregation=payload.aggregation,
            time_granularity=payload.time_granularity,
            max_groups=payload.max_groups,
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))

    stats["dataset_uuid"] = dataset.uuid
    stats["dataset_filename"] = dataset.filename
    stats["is_cleaned"] = dataset.filename.lower().startswith("healed_")
    return stats


@router.post("/distribution", response_model=Dict[str, Any])
async def get_column_distribution(
    payload: DistributionRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Full-dataset histogram (numeric) or frequency counts (categorical)."""
    dataset = await _get_workspace_dataset(db, access.workspace_id, payload.dataset_uuid)
    df = _load_dataset_df(dataset)
    filters = [f.model_dump() for f in payload.filters] if payload.filters else None
    try:
        return analytics_engine_service.compute_distribution(
            df=df,
            column=payload.column,
            bins=payload.bins,
            filters=filters,
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))


@router.post("/drift/compare", response_model=Dict[str, Any])
async def compare_dataset_drift(
    payload: DriftCompareRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Compares two explicit, workspace-authorized datasets for numeric & categorical drift."""
    if payload.baseline_dataset_uuid == payload.current_dataset_uuid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Baseline and current datasets must be different versions.",
        )

    baseline_ds = await _get_workspace_dataset(db, access.workspace_id, payload.baseline_dataset_uuid)
    current_ds = await _get_workspace_dataset(db, access.workspace_id, payload.current_dataset_uuid)

    await _acquire_heavy_slot()
    try:
        base_df = _load_dataset_df(baseline_ds)
        curr_df = _load_dataset_df(current_ds)

        return drift_monitor_service.compare_datasets(
            baseline_df=base_df,
            current_df=curr_df,
            baseline_info={
                "uuid": baseline_ds.uuid,
                "filename": baseline_ds.filename,
                "row_count": int(len(base_df)),
                "is_cleaned": baseline_ds.filename.lower().startswith("healed_"),
            },
            current_info={
                "uuid": current_ds.uuid,
                "filename": current_ds.filename,
                "row_count": int(len(curr_df)),
                "is_cleaned": current_ds.filename.lower().startswith("healed_"),
            },
        )
    finally:
        _heavy_task_semaphore.release()


@router.post("/forecast", response_model=Dict[str, Any])
async def get_forecast(
    payload: ForecastRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """Runs chronological time-series forecasting with holdout evaluation and naive baseline comparison."""
    dataset = await _get_workspace_dataset(db, access.workspace_id, payload.dataset_uuid)
    await _acquire_heavy_slot()
    try:
        df = _load_dataset_df(dataset)

        if payload.target_column not in df.columns:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Target column '{payload.target_column}' not found in dataset.",
            )

        if payload.date_column:
            try:
                return ml_engine_service.forecast_time_series(
                    df=df,
                    date_column=payload.date_column,
                    target_column=payload.target_column,
                    horizon_periods=payload.horizon_days,
                    what_if_growth=payload.what_if_growth,
                )
            except ValueError as err:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))

        # Reject row-index forecasting if no datetime column exists unless dataset genuinely has >= 5 numeric values
        import pandas as pd
        series = pd.to_numeric(df[payload.target_column], errors="coerce").dropna().tolist()
        if len(series) < 5:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Select a valid datetime column and target with at least 5 numeric observations (found {len(series)}).",
            )
        try:
            res = ml_engine_service.forecast_trend(
                historical_data=series,
                horizon_days=payload.horizon_days,
                what_if_growth=payload.what_if_growth,
            )
            res["warnings"] = [
                "No datetime column specified; trend was computed over sequential row order without chronological evaluation."
            ]
            res["evaluation"] = None
            return res
        except ValueError as err:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))
    finally:
        _heavy_task_semaphore.release()


@router.post("/narrate", response_model=Dict[str, Any])
async def get_narrative(
    payload: NarrateRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """Receives minimized metadata/aggregates, returns a grounded narrative and deduplicates persistence."""
    workspace_id = access.workspace_id
    ds_profile = None
    linked_uuid = None
    if payload.dataset_uuid:
        ds = await _get_workspace_dataset(db, workspace_id, payload.dataset_uuid)
        linked_uuid = ds.uuid
        ds_profile = ds.health_report

    try:
        narrative = await ai_insight_narrator.generate_data_narrative(
            columns_metadata=payload.columns_metadata,
            chart_data=payload.chart_data,
            dataset_profile=ds_profile,
        )
    except AIServiceError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI narrative service unavailable: {e}",
        )

    try:
        from app.models.insight import Insight
        dup = (
            await db.execute(
                select(Insight.id).where(
                    Insight.workspace_id == workspace_id,
                    Insight.upload_id == linked_uuid,
                    Insight.source_type == "PREDICTIVE_CANVAS",
                    Insight.narrative_text == narrative,
                )
            )
        ).scalars().first()
        if dup is None:
            db.add(Insight(
                workspace_id=workspace_id,
                upload_id=linked_uuid,
                narrative_text=narrative,
                source_type="PREDICTIVE_CANVAS",
            ))
            await db.commit()
    except Exception as save_err:
        logger.error(f"Failed to auto-save generated narrative insight: {save_err}")

    return {"narrative": narrative, "dataset_uuid": linked_uuid}


@router.post("/cluster", response_model=Dict[str, Any])
async def get_clusters(
    payload: ClusterRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """Runs reproducible scaled K-Means clustering on user-selected compatible numeric features."""
    dataset = await _get_workspace_dataset(db, access.workspace_id, payload.dataset_uuid)
    await _acquire_heavy_slot()
    try:
        df = _load_dataset_df(dataset)

        features = payload.feature_columns if payload.feature_columns else (
            [payload.target_column] if payload.target_column else []
        )
        if not features:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one numeric feature column in feature_columns or target_column.",
            )

        try:
            return ml_engine_service.kmeans_multivariate(
                df=df,
                feature_columns=features,
                k=payload.k,
            )
        except ValueError as err:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))
    finally:
        _heavy_task_semaphore.release()
