import io
import json
import logging
import os
import tempfile
import uuid
import zipfile
from datetime import datetime
from typing import List, Optional

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import (
    ALL_WORKSPACE_ROLES,
    ANALYST_AND_ABOVE,
    WorkspaceAccess,
    get_current_workspace_id,
    require_workspace_roles,
)
from app.core.database import get_db
from app.core.rate_limit import client_ip_from_request, rate_limiter
from app.core.storage import get_storage_root, get_workspace_dir, resolve_stored_path, to_portable_path
from app.models.dataset import Dataset
from app.models.insight import Report
from app.schemas.report import ReportRequest
from app.services.analytics_engine import analytics_engine_service
from app.services.doctor import doctor_service
from app.services.excel_safety import sanitize_dataframe_for_excel, sanitize_excel_value
from app.services.report_engine import report_engine_service

logger = logging.getLogger("app.api.v1.reports")
router = APIRouter()


class ReportArchiveItem(BaseModel):
    id: int
    workspace_id: int
    dataset_uuid: Optional[str] = None
    report_type: str
    title: Optional[str] = None
    status: str
    file_path: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PresentationRequest(BaseModel):
    selected_sections: list


def _media_type_for_path(path: str) -> str:
    low = path.lower()
    if low.endswith(".pdf"):
        return "application/pdf"
    if low.endswith(".html"):
        return "text/html"
    if low.endswith(".pptx"):
        return "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    if low.endswith(".xlsx"):
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return "application/octet-stream"


@router.get("/", response_model=List[ReportArchiveItem])
async def list_workspace_reports(
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Lists all persisted reports scoped to the authorized workspace."""
    res = await db.execute(
        select(Report)
        .where(Report.workspace_id == access.workspace_id)
        .order_by(Report.created_at.desc(), Report.id.desc())
    )
    return res.scalars().all()


@router.post("/generate")
async def generate_report(
    payload: ReportRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """Generates a unique, domain-independent PDF (or clearly labelled HTML fallback) report."""
    workspace_id = access.workspace_id
    dataset = (
        await db.execute(
            select(Dataset).where(
                Dataset.uuid == payload.dataset_uuid,
                Dataset.workspace_id == workspace_id,
            )
        )
    ).scalars().first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found in this workspace context.")
    if not dataset.health_report:
        raise HTTPException(status_code=400, detail="Dataset profile is missing. Please run diagnostics first.")

    workspace_reports_dir = str(get_workspace_dir(workspace_id, "reports"))
    unique_suffix = uuid.uuid4().hex[:8]
    output_path = os.path.join(workspace_reports_dir, f"report_{dataset.uuid}_{unique_suffix}.pdf")

    html_content = report_engine_service.generate_report_html(
        dataset_metadata={
            "filename": dataset.filename,
            "file_size": dataset.file_size,
            "workspace_id": workspace_id,
        },
        profile_report=dataset.health_report,
        title=payload.title,
        custom_notes=payload.custom_notes,
    )

    compiled_path = report_engine_service.compile_html_to_pdf(html_content, output_path)
    is_html_fallback = compiled_path.endswith(".html")

    db_report = Report(
        workspace_id=workspace_id,
        dataset_uuid=dataset.uuid,
        report_type="HTML" if is_html_fallback else "PDF",
        title=payload.title,
        status="completed_html_fallback" if is_html_fallback else "completed",
        file_path=to_portable_path(compiled_path),
    )
    db.add(db_report)
    await db.commit()
    await db.refresh(db_report)

    base = dataset.filename.rsplit(".", 1)[0]
    download_name = f"report_{base}_{unique_suffix}.{'html' if is_html_fallback else 'pdf'}"
    return FileResponse(
        compiled_path,
        media_type=_media_type_for_path(compiled_path),
        filename=download_name,
        headers={
            "X-Report-Id": str(db_report.id),
            "X-Report-Format": db_report.report_type,
            "Access-Control-Expose-Headers": "X-Report-Id, X-Report-Format, Content-Disposition",
        },
    )


@router.get("/{report_id}/download")
async def download_archived_report(
    report_id: int,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Downloads a persisted archived report within the authorized workspace."""
    report = (
        await db.execute(
            select(Report).where(Report.id == report_id, Report.workspace_id == access.workspace_id)
        )
    ).scalars().first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found in this workspace.")

    try:
        resolved = resolve_stored_path(report.file_path)
    except ValueError:
        raise HTTPException(status_code=404, detail="Report file not found in storage.")
    if not resolved.exists():
        raise HTTPException(status_code=404, detail="Report file not found on disk.")

    return FileResponse(
        str(resolved),
        media_type=_media_type_for_path(str(resolved)),
        filename=resolved.name,
    )


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_archived_report(
    report_id: int,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """Deletes an archived report, revokes its share links (cascade), and removes its file safely."""
    report = (
        await db.execute(
            select(Report).where(Report.id == report_id, Report.workspace_id == access.workspace_id)
        )
    ).scalars().first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found in this workspace.")

    try:
        resolved = resolve_stored_path(report.file_path)
        if resolved.exists():
            resolved.unlink(missing_ok=True)
    except ValueError:
        logger.warning(f"Skipped unsafe path cleanup for report_id={report_id}")

    await db.delete(report)
    await db.commit()
    return


# --- Public Report Sharing (Disabled in Phase 5.1.8) ---
# Existing report_share_links rows are preserved without destructive migrations,
# and all share creation/listing/revocation/public access endpoints return 410 Gone.

_SHARING_DISABLED_DETAIL = "Public report sharing has been disabled."


@router.post("/{report_id}/share")
async def create_report_share_link_disabled(
    report_id: int,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
):
    raise HTTPException(status_code=status.HTTP_410_GONE, detail=_SHARING_DISABLED_DETAIL)


@router.get("/{report_id}/shares")
async def list_report_share_links_disabled(
    report_id: int,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
):
    raise HTTPException(status_code=status.HTTP_410_GONE, detail=_SHARING_DISABLED_DETAIL)


@router.delete("/{report_id}/shares/{share_id}")
async def revoke_report_share_link_disabled(
    report_id: int,
    share_id: int,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
):
    raise HTTPException(status_code=status.HTTP_410_GONE, detail=_SHARING_DISABLED_DETAIL)


@router.get("/public/{token}")
async def view_public_shared_report_disabled(token: str, request: Request):
    rate_limiter.check(f"public_share:{client_ip_from_request(request)}", max_requests=30, window_seconds=60)
    raise HTTPException(status_code=status.HTTP_410_GONE, detail=_SHARING_DISABLED_DETAIL)


@router.get("/public/{token}/download")
async def download_public_shared_report_disabled(token: str, request: Request):
    rate_limiter.check(f"public_share_dl:{client_ip_from_request(request)}", max_requests=15, window_seconds=60)
    raise HTTPException(status_code=status.HTTP_410_GONE, detail=_SHARING_DISABLED_DETAIL)


# --- Power BI / Excel BI Export (domain-independent, formula-safe) ---

@router.get("/export-bi")
async def export_bi_report(
    dataset_uuid: str,
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db),
):
    """Exports actual dataset KPIs and data into a Power BI template (.pbix) or formula-safe Excel (.xlsx)."""
    dataset = (
        await db.execute(
            select(Dataset).where(Dataset.uuid == dataset_uuid, Dataset.workspace_id == workspace_id)
        )
    ).scalars().first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found in this workspace context.")

    try:
        df = doctor_service.load_dataframe(dataset.storage_path)
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to load dataset for BI export.")

    stats = analytics_engine_service.compute_stats(df)
    kpi_rows = [
        {
            "Column": sanitize_excel_value(col),
            "Count": k.get("count"),
            "Sum": k.get("sum"),
            "Mean": k.get("mean"),
            "Median": k.get("median"),
            "Min": k.get("min"),
            "Max": k.get("max"),
            "Std_Dev": k.get("std"),
        }
        for col, k in stats.get("kpis", {}).items()
    ]
    df_kpis = pd.DataFrame(kpi_rows) if kpi_rows else pd.DataFrame([{"Info": "No numeric columns detected"}])
    safe_df = sanitize_dataframe_for_excel(df)

    template_path = str(get_storage_root() / "templates" / "Datalyze_Presentation_Master.pbix")
    if not os.path.exists(template_path):
        # Honest fallback: return genuine formula-safe Excel workbook with real KPIs & data
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            safe_df.to_excel(writer, sheet_name="Data", index=False)
            df_kpis.to_excel(writer, sheet_name="Summary_KPIs", index=False)
        buf.seek(0)
        safe_name = dataset.filename.rsplit(".", 1)[0] + "_bi_export.xlsx"
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
        )

    # Validate temp Excel payload creation cleanly and remove immediately after
    tmp_excel = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
    tmp_path = tmp_excel.name
    tmp_excel.close()
    try:
        with pd.ExcelWriter(tmp_path, engine="openpyxl") as writer:
            safe_df.to_excel(writer, sheet_name="Raw_Data", index=False)
            df_kpis.to_excel(writer, sheet_name="Summary_KPIs", index=False)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    try:
        with zipfile.ZipFile(template_path, "r") as zin:
            content_map = {name: zin.read(name) for name in zin.namelist()}

        layout_bytes = content_map.get("Report/Layout")
        if layout_bytes:
            layout = json.loads(layout_bytes.decode("utf-16-le"))
            titles = {
                "columnChart": "Primary Metric Comparison",
                "lineClusteredColumnComboChart": "Secondary Metric Overview",
                "lineChart": "Observed Sequence Trend",
                "pieChart": "Category Distribution",
            }
            for section in layout.get("sections", []):
                for v in section.get("visualContainers", []):
                    try:
                        cfg = json.loads(v.get("config", "{}"))
                        vt = cfg.get("singleVisual", {}).get("visualType")
                        if vt in titles:
                            vc_obj = cfg.setdefault("singleVisual", {}).setdefault("vcObjects", {})
                            vc_obj["title"] = [{"properties": {"text": {"expr": {"Literal": {"Value": f"'{titles[vt]}'"}}}}}]
                            v["config"] = json.dumps(cfg)
                    except Exception:
                        pass
            content_map["Report/Layout"] = json.dumps(layout).encode("utf-16-le")

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zout:
            for name, data in content_map.items():
                zout.writestr(name, data)
        zip_buffer.seek(0)
        return StreamingResponse(
            zip_buffer,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": 'attachment; filename="Datalyze_Presentation.pbix"',
                "Access-Control-Expose-Headers": "Content-Disposition",
            },
        )
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to build Power BI presentation archive.")


@router.post("/generate-presentation")
async def generate_executive_presentation_endpoint(
    payload: PresentationRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """Compiles active workspace dataset metrics into a PowerPoint (.pptx) deck and archives it."""
    workspace_id = access.workspace_id
    try:
        from app.services.report_generator import report_generator_service
        file_path = await report_generator_service.generate_executive_presentation(
            workspace_id=workspace_id,
            selected_sections=payload.selected_sections,
            db=db,
        )
        if not os.path.exists(file_path):
            raise HTTPException(status_code=500, detail="Generated presentation file not found on server.")

        return FileResponse(
            file_path,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            filename=os.path.basename(file_path),
            headers={
                "Content-Disposition": f"attachment; filename={os.path.basename(file_path)}",
                "Access-Control-Expose-Headers": "Content-Disposition",
            },
        )
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to generate PowerPoint presentation.")
