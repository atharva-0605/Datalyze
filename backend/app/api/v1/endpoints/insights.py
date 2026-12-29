import os
import logging
import tempfile
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from pydantic import BaseModel, ConfigDict

from app.core.database import get_db
from app.core.object_storage import (
    StorageError,
    check_workspace_storage_quota,
    get_object_storage,
    make_workspace_object_key,
    map_storage_error_to_http,
    record_pending_cleanup_db,
)
from app.api.deps import (
    ANALYST_AND_ABOVE,
    WorkspaceAccess,
    get_current_user,
    get_current_workspace_id,
    get_workspace_access,
    require_workspace_roles,
)
from app.models.user import User
from app.models.insight import Insight, Report
from app.models.dataset import Dataset
from app.services.report_generator import report_generator_service
from app.services.report_engine import report_engine_service

logger = logging.getLogger("app.api.v1.insights")

router = APIRouter()

# --- Pydantic Schemas ---
class InsightRead(BaseModel):
    id: int
    workspace_id: int
    upload_id: Optional[str] = None
    narrative_text: str
    source_type: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class ReportRead(BaseModel):
    id: int
    workspace_id: int
    dataset_uuid: Optional[str] = None
    report_type: str = "PDF"
    title: Optional[str] = None
    status: str = "completed"
    file_path: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class GenerateReportRequest(BaseModel):
    format: str = "PPTX" # "PDF" or "PPTX"
    title: Optional[str] = "Executive Data Summary Report"
    selected_sections: Optional[List[str]] = None

# --- REST Endpoints ---

@router.get("/", response_model=List[InsightRead])
async def list_insights(
    workspace_id: Optional[int] = None,
    access: WorkspaceAccess = Depends(get_workspace_access),
    db: AsyncSession = Depends(get_db)
):
    """Retrieves all AI generated insights strictly scoped to the authorized active workspace."""
    if workspace_id is not None and workspace_id != access.workspace_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Workspace ID query parameter does not match authorized X-Workspace-ID header.",
        )
    stmt = select(Insight).where(Insight.workspace_id == access.workspace_id).order_by(Insight.created_at.desc())
    res = await db.execute(stmt)
    return res.scalars().all()

@router.get("/reports", response_model=List[ReportRead])
async def list_reports(
    workspace_id: Optional[int] = None,
    access: WorkspaceAccess = Depends(get_workspace_access),
    db: AsyncSession = Depends(get_db)
):
    """Retrieves all compiled reports strictly scoped to the authorized active workspace."""
    if workspace_id is not None and workspace_id != access.workspace_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Workspace ID query parameter does not match authorized X-Workspace-ID header.",
        )
    stmt = select(Report).where(Report.workspace_id == access.workspace_id).order_by(Report.created_at.desc())
    res = await db.execute(stmt)
    return res.scalars().all()

@router.get("/{insight_id}", response_model=InsightRead)
async def get_insight_detail(
    insight_id: int,
    current_user: User = Depends(get_current_user),
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db)
):
    """
    Fetches the detail matrix of a single insight record.
    """
    stmt = select(Insight).where(Insight.id == insight_id, Insight.workspace_id == workspace_id)
    res = await db.execute(stmt)
    insight = res.scalars().first()
    if not insight:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Insight not found in this workspace context."
        )
    return insight

@router.post("/generate-report")
async def generate_and_log_report(
    payload: GenerateReportRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """
    Generates a PDF or PPTX slide deck, saves the details in the reports table, and returns the file download.
    """
    workspace_id = access.workspace_id
    if payload.format.upper() == "PPTX":
        try:
            sections = payload.selected_sections or ["Data Health Scorecard", "What-If Simulation Projections", "Customer Segmentation Badges"]
            report_rec, dl_name = await report_generator_service.generate_executive_presentation_record(
                workspace_id=workspace_id,
                selected_sections=sections,
                db=db,
            )
            return await get_object_storage().abuild_download_response(
                report_rec.file_path,
                filename=dl_name,
                media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                workspace_id=workspace_id,
                extra_headers={"Access-Control-Expose-Headers": "Content-Disposition"},
            )
        except StorageError as exc:
            raise map_storage_error_to_http(exc)
        except Exception as e:
            logger.error(f"Failed to generate PPTX report: {type(e).__name__}")
            raise HTTPException(status_code=500, detail="Failed to generate slide presentation.")
            
    elif payload.format.upper() == "PDF":
        # Pull the most recent dataset
        ds_stmt = select(Dataset).where(Dataset.workspace_id == workspace_id).order_by(Dataset.created_at.desc()).limit(1)
        ds_res = await db.execute(ds_stmt)
        dataset = ds_res.scalars().first()
        if not dataset:
            raise HTTPException(
                status_code=400,
                detail="No dataset uploaded yet. Ingest a dataset first to generate a PDF report."
            )
        if not dataset.health_report:
            raise HTTPException(
                status_code=400,
                detail="Dataset diagnostics not initialized. Please profile the dataset first."
            )

        storage = get_object_storage()
        tmp_dir_obj = tempfile.TemporaryDirectory(prefix="dlz_ins_") if storage.is_cloud else None
        try:
            from app.core.storage import get_workspace_dir, to_portable_path
            out_dir = tmp_dir_obj.name if tmp_dir_obj is not None else str(get_workspace_dir(workspace_id, "reports"))

            output_filename = f"report_{dataset.uuid}_{int(datetime.now().timestamp())}.pdf"
            output_path = os.path.join(out_dir, output_filename)

            html_content = report_engine_service.generate_report_html(
                dataset_metadata={
                    "filename": dataset.filename,
                    "file_size": dataset.file_size,
                    "workspace_id": workspace_id
                },
                profile_report=dataset.health_report,
                title=payload.title or "Executive Data Summary Report",
                custom_notes="Auto-generated workspace report log."
            )

            compiled_path = report_engine_service.compile_html_to_pdf(html_content, output_path)
            compiled_size = os.path.getsize(compiled_path) if os.path.exists(compiled_path) else 0
            is_html = compiled_path.endswith(".html")
            media_type = "text/html" if is_html else "application/pdf"
            stored_name = os.path.basename(compiled_path)
            download_name = f"report_{dataset.filename}.{'html' if is_html else 'pdf'}"

            try:
                await check_workspace_storage_quota(db, workspace_id, compiled_size)
            except HTTPException:
                if not storage.is_cloud and os.path.exists(compiled_path):
                    try:
                        os.remove(compiled_path)
                    except OSError:
                        pass
                raise

            if storage.is_cloud:
                obj_key = make_workspace_object_key(workspace_id, "reports", stored_name)
                stored_ref = await storage.aupload_file(
                    compiled_path,
                    obj_key,
                    content_type=media_type,
                    workspace_id=workspace_id,
                )
            else:
                stored_ref = to_portable_path(compiled_path)

            # Log the compiled report in canonical reports table with portable path and exact size
            db_report = Report(
                workspace_id=workspace_id,
                dataset_uuid=dataset.uuid,
                report_type="HTML" if is_html else "PDF",
                title=payload.title or "Executive Data Summary Report",
                status="completed_html_fallback" if is_html else "completed",
                file_path=stored_ref,
                file_size=compiled_size,
            )
            db.add(db_report)
            try:
                await db.commit()
            except Exception:
                await db.rollback()
                if storage.is_cloud:
                    try:
                        await storage.adelete(stored_ref, workspace_id=workspace_id)
                    except StorageError as clean_exc:
                        await record_pending_cleanup_db(db, stored_ref, workspace_id, str(clean_exc))
                raise

            return await storage.abuild_download_response(
                stored_ref,
                filename=download_name,
                media_type=media_type,
                workspace_id=workspace_id,
                extra_headers={"Access-Control-Expose-Headers": "Content-Disposition"},
            )
        except StorageError as exc:
            raise map_storage_error_to_http(exc)
        except Exception as e:
            logger.error(f"Failed to generate PDF report: {type(e).__name__}")
            raise HTTPException(status_code=500, detail="Failed to compile PDF report.")
        finally:
            if tmp_dir_obj is not None:
                tmp_dir_obj.cleanup()
            
    else:
        raise HTTPException(
            status_code=400,
            detail="Invalid report format. Supported formats are 'PDF' and 'PPTX'."
        )
