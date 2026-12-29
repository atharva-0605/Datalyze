import os
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status, Form, Response, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List, Dict, Any, Optional

from app.core.config import settings
from app.core.database import get_db
from app.core.storage import resolve_stored_path, to_portable_path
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
    # 1. Stream & validate file into workspace-isolated storage
    ingested = await ingestion_service.save_uploaded_file(file, workspace_id)
    src_path = ingested["abs_path"]

    # Validate optional template_id against templates table
    valid_template_id = None
    if template_id is not None:
        tpl_res = await db.execute(select(Template).where(Template.id == template_id))
        if tpl_res.scalars().first():
            valid_template_id = template_id

    # Apply explicit user-approved column mappings on a clean load (if requested)
    try:
        df, meta = doctor_service.load_dataframe_with_meta(src_path, sheet_name=sheet_name)
    except ValueError as val_err:
        if os.path.exists(src_path):
            os.remove(src_path)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(val_err))
    except Exception:
        if os.path.exists(src_path):
            os.remove(src_path)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unable to parse the uploaded dataset file.")

    if df.shape[0] == 0 or df.shape[1] == 0:
        if os.path.exists(src_path):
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
            import logging
            logging.getLogger("app.api.v1.datasets").warning(f"Ignored invalid column mappings: {map_err}")

    # 2. Profile original dataset cleanly (single parse, vectorized operations)
    profile = doctor_service.profile_dataframe(df, meta=meta)

    # 3. Persist original untouched Dataset record
    db_dataset = Dataset(
        uuid=ingested["uuid"],
        filename=ingested["filename"],
        storage_path=ingested["storage_path"],
        file_size=ingested["file_size"],
        content_type=ingested["content_type"],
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
    await db.commit()
    await db.refresh(db_dataset)

    # 4. Trigger statistical drift evaluation
    try:
        from app.services.drift_monitor import drift_monitor_service
        await drift_monitor_service.evaluate_dataset_drift(
            workspace_id=workspace_id,
            upload_id=db_dataset.uuid,
            df=df,
            db=db
        )
    except Exception as drift_err:
        import logging
        logging.getLogger("app.api.v1.datasets").error(f"Error evaluating dataset drift during upload: {drift_err}")

    # 5. Only create a separate cleaned copy on upload if user opted into structural cleaning (drop_duplicates / fill_missing)
    if drop_duplicates or fill_missing:
        try:
            healed_path, changes, healed_profile = doctor_service.heal_dataset(
                storage_path=db_dataset.storage_path,
                drop_duplicates=drop_duplicates,
                fill_missing=fill_missing,
                trim_whitespace=trim_whitespace,
                coerce_types=True,
                workspace_id=workspace_id,
                sheet_name=sheet_name,
            )
            healed_profile["original_dataset_uuid"] = db_dataset.uuid
            healed_profile["cleaning_changes"] = changes
            resolved_healed = resolve_stored_path(healed_path)
            base_clean_name = db_dataset.filename
            if base_clean_name.lower().startswith("healed_"):
                base_clean_name = base_clean_name[7:]
            cleaned_ds = Dataset(
                filename=f"healed_{base_clean_name}",
                storage_path=to_portable_path(resolved_healed),
                file_size=resolved_healed.stat().st_size if resolved_healed.exists() else 0,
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
            import logging
            logging.getLogger("app.api.v1.datasets").error(f"Upload-time cleaning failed; original preserved: {clean_err}")

    return db_dataset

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

    resolved_healed = resolve_stored_path(healed_path)
    healed_dataset = Dataset(
        filename=healed_filename,
        storage_path=to_portable_path(resolved_healed),
        file_size=resolved_healed.stat().st_size if resolved_healed.exists() else 0,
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
    await db.commit()
    await db.refresh(healed_dataset)
    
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
        df = doctor_service.load_dataframe(dataset.storage_path)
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
        df = doctor_service.load_dataframe(dataset.storage_path)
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
        resolved_path = resolve_stored_path(dataset.storage_path)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset storage file not found.")
    if not resolved_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset storage file not found."
        )
        
    try:
        df = doctor_service.load_dataframe(str(resolved_path))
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
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to load records from dataset file: {str(e)}"
        )

@router.get("/{dataset_id}/download-healed")
async def download_healed_dataset(
    dataset_id: str,
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db)
):
    """Fetches the dataset entry from SQLite database and streams the cleaned document back to the client."""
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

    try:
        resolved_dl = resolve_stored_path(dataset.storage_path)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cleaned dataset file not found in storage.")
    if not resolved_dl.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cleaned dataset file not found in storage."
        )

    _, ext = os.path.splitext(resolved_dl.name.lower())
    media_type_map = {
        ".csv": "text/csv",
        ".json": "application/json",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xls": "application/vnd.ms-excel",
    }
    media_type = media_type_map.get(ext, "application/octet-stream")
    download_name = dataset.filename if dataset.filename.lower().startswith("healed_") else f"healed_{dataset.filename}"
    return FileResponse(
        path=str(resolved_dl),
        media_type=media_type,
        filename=download_name,
        headers={"Content-Disposition": f"attachment; filename={download_name}"}
    )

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
    try:
        resolved_dl = resolve_stored_path(dataset.storage_path)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset file not found in storage.")
    if not resolved_dl.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset file not found in storage.")

    _, ext = os.path.splitext(resolved_dl.name.lower())
    media_type_map = {
        ".csv": "text/csv",
        ".json": "application/json",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xls": "application/vnd.ms-excel",
    }
    media_type = media_type_map.get(ext, "application/octet-stream")
    return FileResponse(
        path=str(resolved_dl),
        media_type=media_type,
        filename=dataset.filename,
        headers={"Content-Disposition": f"attachment; filename={dataset.filename}"}
    )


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
        df = doctor_service.load_dataframe(dataset.storage_path)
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
