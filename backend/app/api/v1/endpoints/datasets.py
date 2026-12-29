import logging
import os
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status, Form, Response, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List, Dict, Any, Optional

from app.core.config import settings
from app.core.database import get_db
from app.core.object_storage import (
    StorageError,
    StorageNotFoundError,
    check_workspace_storage_quota,
    get_object_storage,
    map_storage_error_to_http,
    record_pending_cleanup_db,
)
from app.api.deps import (
    ANALYST_AND_ABOVE,
    WorkspaceAccess,
    get_current_workspace_id,
    require_workspace_roles,
)
from app.models.user import User
from app.models.dataset import Dataset
from app.models.template import Template
from app.schemas.dataset import DatasetRead, DatasetHealResponse, NLPQueryRequest, NLPQueryResponse, AISummaryResponse, AnomalyExplanationRead
from app.services.ingestion import ingestion_service
from app.services.doctor import doctor_service
from app.services.nlp_querying import nlp_querying_service

logger = logging.getLogger("app.api.v1.datasets")
router = APIRouter()

class HealOptionsRequest(BaseModel):
    drop_duplicates: bool = True
    fill_missing: bool = True
    trim_whitespace: bool = True
    coerce_types: bool = True
    numeric_strategy: str = "median"
    categorical_strategy: str = "mode"


@router.get("/config")
async def get_ingestion_config(
    workspace_id: int = Depends(get_current_workspace_id),
):
    """Returns backend-enforced ingestion limits and supported formats."""
    return {
        "max_upload_size_mb": settings.MAX_UPLOAD_SIZE_MB,
        "supported_extensions": sorted(ingestion_service.ALLOWED_EXTENSIONS),
    }


@router.post("/upload", response_model=DatasetRead, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    file: UploadFile = File(...),
    drop_duplicates: bool = False,
    fill_missing: bool = False,
    trim_whitespace: bool = False,
    mappings: Optional[str] = Form(None),
    template_id: Optional[int] = Form(None),
    template_key: Optional[str] = Form(None),
    sheet_name: Optional[str] = Form(None),
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """Validates, profiles, and stores an uploaded dataset while always preserving the original file."""
    workspace_id = access.workspace_id
    current_user = access.user
    # 1. Stage & validate file locally first (avoids wasting cloud upload on bad/empty/over-quota files)
    staged = await ingestion_service.stage_uploaded_file(file, workspace_id)
    src_path = staged["abs_path"]
    storage = get_object_storage()
    uploaded_to_cloud = False

    try:
        # Enforce per-workspace storage quota before persisting to cloud/DB
        await check_workspace_storage_quota(db, workspace_id, staged["file_size"])

        # Validate optional template_id against templates table
        valid_template_id = None
        if template_id is not None:
            tpl_res = await db.execute(select(Template).where(Template.id == template_id))
            if tpl_res.scalars().first():
                valid_template_id = template_id

        # Parse & profile locally from staged path (zero extra cloud round-trip)
        try:
            df, meta = doctor_service.load_dataframe_with_meta(src_path, sheet_name=sheet_name)
        except ValueError as val_err:
            if not staged["is_temp"] and os.path.exists(src_path):
                os.remove(src_path)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(val_err))
        except Exception:
            if not staged["is_temp"] and os.path.exists(src_path):
                os.remove(src_path)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unable to parse the uploaded dataset file.")

        if df.shape[0] == 0 or df.shape[1] == 0:
            if not staged["is_temp"] and os.path.exists(src_path):
                os.remove(src_path)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded dataset contains no data rows or columns.")

        if mappings:
            try:
                import json
                mapping_dict = json.loads(mappings)
                if isinstance(mapping_dict, dict) and mapping_dict:
                    rename_map = {k: v for k, v in mapping_dict.items() if k in df.columns and isinstance(v, str) and v.strip()}
                    if rename_map:
                        df = df.rename(columns=rename_map)
            except Exception as map_err:
                logger.warning(f"Ignored invalid column mappings: {map_err}")

        # 2. Profile original dataset cleanly (single parse, vectorized operations)
        profile = doctor_service.profile_dataframe(df, meta=meta)

        # 3. Upload staged file to cloud storage if enabled
        stored_ref = await ingestion_service.commit_staged_file(staged, workspace_id)
        uploaded_to_cloud = storage.is_cloud

        # 4. Persist original untouched Dataset record
        db_dataset = Dataset(
            uuid=staged["uuid"],
            filename=staged["filename"],
            storage_path=stored_ref,
            file_size=staged["file_size"],
            content_type=staged["content_type"],
            row_count=profile["summary"].get("total_rows"),
            column_count=profile["summary"].get("total_columns"),
            health_score=profile["health_score"],
            health_report=profile,
            workspace_id=workspace_id,
            uploaded_by_id=current_user.id,
            template_id=valid_template_id,
            template_key=(template_key.strip()[:100] if template_key else None),
        )

        db.add(db_dataset)
        try:
            await db.commit()
            await db.refresh(db_dataset)
        except Exception:
            await db.rollback()
            if uploaded_to_cloud:
                try:
                    await storage.adelete(stored_ref, workspace_id=workspace_id)
                except StorageError as clean_exc:
                    await record_pending_cleanup_db(db, stored_ref, workspace_id, str(clean_exc))
            elif os.path.exists(src_path):
                try:
                    os.remove(src_path)
                except OSError:
                    pass
            raise

        # 5. Trigger statistical drift evaluation
        try:
            from app.services.drift_monitor import drift_monitor_service
            await drift_monitor_service.evaluate_dataset_drift(
                workspace_id=workspace_id,
                upload_id=db_dataset.uuid,
                df=df,
                db=db
            )
        except Exception as drift_err:
            logger.error(f"Error evaluating dataset drift during upload: {drift_err}")

        # 6. Only create a separate cleaned copy on upload if user opted into structural cleaning (drop_duplicates / fill_missing)
        if drop_duplicates or fill_missing:
            healed_path = None
            try:
                healed_path, changes, healed_profile = doctor_service.heal_dataset(
                    storage_path=src_path,
                    drop_duplicates=drop_duplicates,
                    fill_missing=fill_missing,
                    trim_whitespace=trim_whitespace,
                    coerce_types=True,
                    workspace_id=workspace_id,
                    sheet_name=sheet_name,
                    source_filename=db_dataset.filename,
                )
                healed_size = int(changes.get("healed_file_size") or 0)
                healed_profile["original_dataset_uuid"] = db_dataset.uuid
                healed_profile["cleaning_changes"] = changes
                base_clean_name = db_dataset.filename
                if base_clean_name.lower().startswith("healed_"):
                    base_clean_name = base_clean_name[7:]
                cleaned_ds = Dataset(
                    filename=f"healed_{base_clean_name}",
                    storage_path=healed_path,
                    file_size=healed_size,
                    content_type=db_dataset.content_type,
                    row_count=healed_profile["summary"].get("total_rows"),
                    column_count=healed_profile["summary"].get("total_columns"),
                    health_score=healed_profile["health_score"],
                    health_report=healed_profile,
                    workspace_id=workspace_id,
                    uploaded_by_id=current_user.id,
                    template_id=valid_template_id,
                    template_key=db_dataset.template_key,
                )
                db.add(cleaned_ds)
                await db.commit()
                await db.refresh(cleaned_ds)
                return cleaned_ds
            except Exception as clean_err:
                await db.rollback()
                if healed_path:
                    try:
                        await storage.adelete(healed_path, workspace_id=workspace_id)
                    except StorageError as clean_exc:
                        await record_pending_cleanup_db(db, healed_path, workspace_id, str(clean_exc))
                logger.error(f"Upload-time cleaning failed; original preserved: {type(clean_err).__name__}")

        return db_dataset
    except HTTPException:
        if staged["is_temp"]:
            ingestion_service.cleanup_staged_file(staged)
        else:
            if not uploaded_to_cloud and os.path.exists(src_path) and "db_dataset" not in locals():
                try:
                    os.remove(src_path)
                except OSError:
                    pass
        raise
    finally:
        if staged["is_temp"]:
            ingestion_service.cleanup_staged_file(staged)

@router.get("/", response_model=List[DatasetRead])
async def list_datasets(
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db)
):
    """Retrieves all registered datasets within user's workspace context."""
    result = await db.execute(
        select(Dataset).where(Dataset.workspace_id == workspace_id)
    )
    return result.scalars().all()

@router.get("/{dataset_uuid}", response_model=DatasetRead)
async def get_dataset(
    dataset_uuid: str,
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db)
):
    """Gets metadata and full profiling diagnostics report of a specific dataset."""
    result = await db.execute(
        select(Dataset).where(
            Dataset.uuid == dataset_uuid,
            Dataset.workspace_id == workspace_id
        )
    )
    dataset = result.scalars().first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="Dataset not found in this workspace context."
        )
    return dataset

@router.post("/{dataset_uuid}/heal", response_model=DatasetHealResponse)
async def heal_dataset(
    dataset_uuid: str,
    options: Optional[HealOptionsRequest] = None,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """Runs safe, configurable cleaning on a separate copy, preserving the original file."""
    workspace_id = access.workspace_id
    current_user = access.user
    opts = options or HealOptionsRequest()
    result = await db.execute(
        select(Dataset).where(
            Dataset.uuid == dataset_uuid,
            Dataset.workspace_id == workspace_id
        )
    )
    dataset = result.scalars().first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="Dataset not found."
        )
        
    await check_workspace_storage_quota(db, workspace_id, int(dataset.file_size or 0))
    storage = get_object_storage()
    try:
        sheet_name = (dataset.health_report or {}).get("ingestion_meta", {}).get("selected_sheet")
        healed_path, changes, new_profile = doctor_service.heal_dataset(
            dataset.storage_path,
            drop_duplicates=opts.drop_duplicates,
            fill_missing=opts.fill_missing,
            trim_whitespace=opts.trim_whitespace,
            coerce_types=opts.coerce_types,
            numeric_strategy=opts.numeric_strategy,
            categorical_strategy=opts.categorical_strategy,
            workspace_id=workspace_id,
            sheet_name=sheet_name,
        )
    except StorageError as exc:
        raise map_storage_error_to_http(exc)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to clean dataset safely."
        )

    # Write healed copy metadata to DB (preserves template linkage & original reference)
    base_name = dataset.filename
    healed_filename = base_name if base_name.lower().startswith("healed_") else f"healed_{base_name}"
    if healed_path.lower().endswith(".xlsx") and healed_filename.lower().endswith(".xls"):
        healed_filename = healed_filename[:-4] + ".xlsx"
    new_profile["original_dataset_uuid"] = dataset.uuid
    new_profile["cleaning_changes"] = changes

    healed_size = int(changes.get("healed_file_size") or 0)
    healed_dataset = Dataset(
        filename=healed_filename,
        storage_path=healed_path,
        file_size=healed_size,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if healed_filename.lower().endswith(".xlsx") else dataset.content_type,
        row_count=new_profile["summary"].get("total_rows"),
        column_count=new_profile["summary"].get("total_columns"),
        health_score=new_profile["health_score"],
        health_report=new_profile,
        workspace_id=workspace_id,
        uploaded_by_id=current_user.id,
        template_id=dataset.template_id,
        template_key=dataset.template_key,
    )

    db.add(healed_dataset)
    try:
        await db.commit()
        await db.refresh(healed_dataset)
    except Exception:
        await db.rollback()
        try:
            await storage.adelete(healed_path, workspace_id=workspace_id)
        except StorageError as clean_exc:
            await record_pending_cleanup_db(db, healed_path, workspace_id, str(clean_exc))
        raise
    
    return DatasetHealResponse(
        dataset_uuid=healed_dataset.uuid,
        original_health_score=dataset.health_score,
        new_health_score=healed_dataset.health_score,
        changes_made=changes,
        healed_filename=healed_filename,
        healed_profile=new_profile,
    )

@router.get("/{dataset_uuid}/ai-summary", response_model=AISummaryResponse)
async def get_dataset_ai_summary(
    dataset_uuid: str,
    force_refresh: bool = Query(default=False),
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """
    Generates a rich, grounded executive summary from actual dataset statistics on explicit request.
    Uses deterministic analytics as factual truth and falls back seamlessly when Groq is unavailable.
    """
    from app.core.ai_engine import AIServiceError
    from app.models.insight import Insight
    from app.services.analytics_engine import analytics_engine_service
    from app.services.insights import (
        ai_insight_narrator,
        build_deterministic_summary,
        build_structured_insight_data,
    )

    workspace_id = access.workspace_id
    dataset = (
        await db.execute(
            select(Dataset).where(
                Dataset.uuid == dataset_uuid,
                Dataset.workspace_id == workspace_id,
            )
        )
    ).scalars().first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found in this workspace context.",
        )

    if not dataset.health_report:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dataset profile is missing. Please run diagnostics first.",
        )

    # Always compute fresh deterministic structured insights from actual dataset file
    stats = None
    try:
        df = doctor_service.load_dataframe(dataset.storage_path, workspace_id=workspace_id)
        stats = analytics_engine_service.compute_stats(df)
    except Exception:
        stats = None
    structured = build_structured_insight_data(dataset.health_report, stats=stats)

    if not force_refresh:
        cached_ins = (
            await db.execute(
                select(Insight)
                .where(
                    Insight.workspace_id == workspace_id,
                    Insight.upload_id == dataset.uuid,
                    Insight.source_type == "DATASET_SUMMARY",
                )
                .order_by(Insight.created_at.desc())
                .limit(1)
            )
        ).scalars().first()
        if cached_ins:
            return {
                "summary": cached_ins.narrative_text,
                "source": "ai",
                "dataset_uuid": dataset.uuid,
                "cached": True,
                "limitations": structured.get("limitations", []),
                "structured_insights": structured,
            }

    try:
        summary_prose = await ai_insight_narrator.generate_data_narrative(
            columns_metadata=dataset.health_report.get("columns", {}),
            dataset_profile=dataset.health_report,
            structured_insights=structured,
        )
        dup = (
            await db.execute(
                select(Insight.id).where(
                    Insight.workspace_id == workspace_id,
                    Insight.upload_id == dataset.uuid,
                    Insight.source_type == "DATASET_SUMMARY",
                    Insight.narrative_text == summary_prose,
                )
            )
        ).scalars().first()
        if dup is None:
            db.add(
                Insight(
                    workspace_id=workspace_id,
                    upload_id=dataset.uuid,
                    narrative_text=summary_prose,
                    source_type="DATASET_SUMMARY",
                )
            )
            await db.commit()
        return {
            "summary": summary_prose,
            "source": "ai",
            "dataset_uuid": dataset.uuid,
            "cached": False,
            "limitations": structured.get("limitations", []),
            "structured_insights": structured,
        }
    except AIServiceError as e:
        det_summary = build_deterministic_summary(dataset.health_report, stats=stats)
        lims = list(structured.get("limitations", []))
        lims.append(f"AI narrative unavailable ({e.code}); showing deterministic statistical summary.")
        return {
            "summary": det_summary,
            "source": "deterministic",
            "dataset_uuid": dataset.uuid,
            "cached": False,
            "limitations": lims,
            "structured_insights": structured,
        }

@router.post("/{dataset_uuid}/nlp-query", response_model=NLPQueryResponse)
async def query_dataset_nlp(
    dataset_uuid: str,
    payload: NLPQueryRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """Translates user plain-English questions into structured query intents (Analyst+)."""
    workspace_id = access.workspace_id
    result = await db.execute(
        select(Dataset).where(
            Dataset.uuid == dataset_uuid,
            Dataset.workspace_id == workspace_id
        )
    )
    dataset = result.scalars().first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found in this workspace context."
        )
        
    if not dataset.health_report or "columns" not in dataset.health_report:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dataset columns metadata is missing. Cannot translate query."
        )
        
    try:
        df = doctor_service.load_dataframe(dataset.storage_path, workspace_id=workspace_id)
        nlp_response = await nlp_querying_service.process_chat_query(
            user_question=payload.question,
            df=df,
            dataset_metadata=dataset.health_report
        )
        return nlp_response
    except Exception:
        return {
            "target_column": None,
            "aggregation": "NONE",
            "filters": [],
            "status": "error",
            "calculated_value": None,
            "matched_rows_count": 0,
            "error_message": "NLP query execution failed. Verify the question and dataset columns.",
        }

@router.get("/{dataset_uuid}/records", response_model=List[Dict[str, Any]])
async def get_dataset_records(
    dataset_uuid: str,
    response: Response,
    limit: Optional[int] = Query(default=None, ge=1, le=50000),
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db)
):
    """Retrieves full dataset rows by default, or an explicit preview slice when limit is specified."""
    result = await db.execute(
        select(Dataset).where(
            Dataset.uuid == dataset_uuid,
            Dataset.workspace_id == workspace_id
        )
    )
    dataset = result.scalars().first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found in this workspace context."
        )
        
    try:
        df = doctor_service.load_dataframe(dataset.storage_path, workspace_id=workspace_id)
        import pandas as pd
        import numpy as np
        total_rows = len(df)
        df_slice = df.head(limit) if limit is not None else df
        # Convert NaN/NaT to None for standard JSON serialization
        df_clean = df_slice.replace({np.nan: None, pd.NA: None, pd.NaT: None})
        records = df_clean.to_dict(orient="records")
        is_truncated = len(records) < total_rows
        response.headers["X-Total-Rows"] = str(total_rows)
        response.headers["X-Returned-Rows"] = str(len(records))
        response.headers["X-Is-Truncated"] = "true" if is_truncated else "false"
        response.headers["Access-Control-Expose-Headers"] = "X-Total-Rows, X-Returned-Rows, X-Is-Truncated"
        return records
    except (FileNotFoundError, StorageNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset storage file not found."
        )
    except StorageError as exc:
        raise map_storage_error_to_http(exc)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to load records from dataset file."
        )

@router.get("/{dataset_id}/download-healed")
async def download_healed_dataset(
    dataset_id: str,
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db)
):
    """Fetches the dataset entry and streams the cleaned document back to the client."""
    result = await db.execute(
        select(Dataset).where(
            Dataset.uuid == dataset_id,
            Dataset.workspace_id == workspace_id
        )
    )
    dataset = result.scalars().first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found or unauthorized access."
        )

    _, ext = os.path.splitext(dataset.storage_path.lower())
    media_type_map = {
        ".csv": "text/csv",
        ".json": "application/json",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xls": "application/vnd.ms-excel",
    }
    media_type = media_type_map.get(ext, "application/octet-stream")
    download_name = dataset.filename if dataset.filename.lower().startswith("healed_") else f"healed_{dataset.filename}"
    try:
        return await get_object_storage().abuild_download_response(
            dataset.storage_path,
            filename=download_name,
            media_type=media_type,
            workspace_id=workspace_id,
        )
    except StorageError as exc:
        raise map_storage_error_to_http(exc)

@router.get("/{dataset_id}/download")
async def download_dataset_file(
    dataset_id: str,
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db)
):
    """Downloads a workspace-authorized dataset (original or cleaned) with its actual MIME type."""
    result = await db.execute(
        select(Dataset).where(
            Dataset.uuid == dataset_id,
            Dataset.workspace_id == workspace_id
        )
    )
    dataset = result.scalars().first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found or unauthorized access."
        )

    _, ext = os.path.splitext(dataset.storage_path.lower())
    media_type_map = {
        ".csv": "text/csv",
        ".json": "application/json",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xls": "application/vnd.ms-excel",
    }
    media_type = media_type_map.get(ext, "application/octet-stream")
    try:
        return await get_object_storage().abuild_download_response(
            dataset.storage_path,
            filename=dataset.filename,
            media_type=media_type,
            workspace_id=workspace_id,
        )
    except StorageError as exc:
        raise map_storage_error_to_http(exc)


@router.get("/{dataset_uuid}/anomaly-explanations", response_model=AnomalyExplanationRead)
async def get_anomaly_explanation(
    dataset_uuid: str,
    column_name: str,
    anomaly_kind: Optional[str] = Query(default=None),
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """
    Retrieves verified statistical correlation findings for structured anomalies in a column (Analyst+).
    """
    workspace_id = access.workspace_id
    # 1. Fetch dataset, validating workspace ownership
    result = await db.execute(
        select(Dataset).where(
            Dataset.uuid == dataset_uuid,
            Dataset.workspace_id == workspace_id
        )
    )
    dataset = result.scalars().first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found or access unauthorized."
        )

    from app.services.root_cause_engine import root_cause_engine_service

    try:
        df = doctor_service.load_dataframe(dataset.storage_path, workspace_id=workspace_id)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to load dataset for anomaly analysis."
        )

    try:
        explanation = await root_cause_engine_service.analyze_anomaly_root_cause(
            df=df,
            workspace_id=workspace_id,
            upload_id=dataset_uuid,
            column_name=column_name,
            db=db,
            anomaly_kind=anomaly_kind,
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process root-cause analysis."
        )

    return explanation
