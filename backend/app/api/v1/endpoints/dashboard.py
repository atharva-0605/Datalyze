import io
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import openpyxl
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import get_current_user, get_current_workspace_id
from app.core.database import get_db
from app.core.object_storage import StorageError, StorageNotFoundError, map_storage_error_to_http
from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.user import User
from app.models.widget import Widget
from app.services.analytics_engine import analytics_engine_service
from app.services.doctor import doctor_service
from app.services.excel_safety import sanitize_dataframe_for_excel, sanitize_excel_value
from app.services.interactive_dashboard_export import (
    build_interactive_dashboard_payload,
    render_portable_html,
)

router = APIRouter()


class InteractiveExportRequest(BaseModel):
    dataset_uuid: str = Field(..., min_length=1, max_length=64)
    chart_overrides: Optional[List[Dict[str, Any]]] = None
    ai_insight_text: Optional[str] = None
    ai_insight_source: Optional[str] = None
    forecast_snapshot: Optional[Dict[str, Any]] = None
    clustering_snapshot: Optional[Dict[str, Any]] = None


async def _load_authorized_dataset(dataset_uuid: str, workspace_id: int, db: AsyncSession):
    res = await db.execute(
        select(Dataset).where(
            Dataset.uuid == dataset_uuid,
            Dataset.workspace_id == workspace_id,
        )
    )
    dataset = res.scalars().first()
    if not dataset:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found or unauthorized access.",
        )
    try:
        df = doctor_service.load_dataframe(dataset.storage_path, workspace_id=workspace_id)
    except (FileNotFoundError, StorageNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processed dataset file not found in storage.")
    except StorageError as exc:
        raise map_storage_error_to_http(exc)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processed dataset file not found in storage.")
    return dataset, df


@router.get("/download-csv")
async def download_csv(
    dataset_uuid: str,
    current_user: User = Depends(get_current_user),
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db),
):
    """Downloads the authorized dataset as a UTF-8 CSV stream."""
    dataset, df = await _load_authorized_dataset(dataset_uuid, workspace_id, db)
    try:
        csv_buffer = io.StringIO()
        df.to_csv(csv_buffer, index=False)
        safe_name = dataset.filename.rsplit(".", 1)[0] + ".csv"
        return StreamingResponse(
            io.BytesIO(csv_buffer.getvalue().encode("utf-8")),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to compile CSV export.",
        )


@router.get("/export-excel")
async def export_excel(
    dataset_uuid: str,
    current_user: User = Depends(get_current_user),
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db),
):
    """
    Generates a domain-independent Excel Workbook (.xlsx) containing:
    - Metadata sheet (filename, original/cleaned version, dimensions, caveats)
    - Summary_KPIs sheet (actual full-dataset numeric statistics + OpenPyXL chart)
    - Data sheet (actual dataset rows protected against spreadsheet formula injection)
    """
    dataset, df = await _load_authorized_dataset(dataset_uuid, workspace_id, db)

    try:
        stats = analytics_engine_service.compute_stats(df)
        safe_df = sanitize_dataframe_for_excel(df)

        wb = openpyxl.Workbook()

        # 1. Summary KPIs Sheet
        ws_summary = wb.active
        ws_summary.title = "Summary_KPIs"
        header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
        header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
        thin_border = Border(
            left=Side(style="thin", color="CBD5E1"),
            right=Side(style="thin", color="CBD5E1"),
            top=Side(style="thin", color="CBD5E1"),
            bottom=Side(style="thin", color="CBD5E1"),
        )

        kpi_headers = ["Column", "Count", "Distinct", "Sum", "Mean", "Median", "Min", "Max", "Std_Dev"]
        ws_summary.append(kpi_headers)
        for col_idx in range(1, len(kpi_headers) + 1):
            cell = ws_summary.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")

        num_cols = stats.get("numeric_columns", [])
        for col_name in num_cols:
            k = stats["kpis"].get(col_name, {})
            ws_summary.append([
                sanitize_excel_value(col_name),
                k.get("count"),
                k.get("distinct_count"),
                k.get("sum"),
                k.get("mean"),
                k.get("median"),
                k.get("min"),
                k.get("max"),
                k.get("std"),
            ])

        if not num_cols:
            ws_summary.append(["No numeric columns detected in this dataset."])

        for row in ws_summary.iter_rows(min_row=1, max_row=max(ws_summary.max_row, 2)):
            for cell in row:
                cell.border = thin_border

        for col in ws_summary.columns:
            max_len = max(len(str(c.value or "")) for c in col)
            ws_summary.column_dimensions[get_column_letter(col[0].column)].width = min(max(max_len + 3, 12), 40)

        # Add a real OpenPyXL BarChart of numeric column means when numeric columns exist
        if num_cols:
            chart = BarChart()
            chart.type = "col"
            chart.title = "Numeric Column Means (Full Dataset)"
            chart.y_axis.title = "Mean"
            chart.width = 16
            chart.height = 9
            data_ref = Reference(ws_summary, min_col=5, min_row=1, max_row=len(num_cols) + 1)
            cats_ref = Reference(ws_summary, min_col=1, min_row=2, max_row=len(num_cols) + 1)
            chart.add_data(data_ref, titles_from_data=True)
            chart.set_categories(cats_ref)
            ws_summary.add_chart(chart, f"A{len(num_cols) + 4}")

        # 2. Metadata Sheet
        ws_meta = wb.create_sheet(title="Metadata")
        version_label = "Cleaned copy" if dataset.filename.lower().startswith("healed_") else "Original upload"
        meta_rows = [
            ("Dataset Filename", dataset.filename),
            ("Dataset UUID", dataset.uuid),
            ("Version", version_label),
            ("Total Rows", int(len(df))),
            ("Total Columns", int(len(df.columns))),
            ("Quality Score", dataset.health_score),
            ("Exported At (UTC)", datetime.now(timezone.utc).isoformat()),
            ("Notes", "All KPIs computed across full dataset without preview truncation. String cells sanitized against formula injection."),
        ]
        ws_meta.append(["Field", "Value"])
        ws_meta.cell(row=1, column=1).font = header_font
        ws_meta.cell(row=1, column=1).fill = header_fill
        ws_meta.cell(row=1, column=2).font = header_font
        ws_meta.cell(row=1, column=2).fill = header_fill
        for field, val in meta_rows:
            ws_meta.append([field, sanitize_excel_value(val)])
        ws_meta.column_dimensions["A"].width = 24
        ws_meta.column_dimensions["B"].width = 72

        # 3. Actual Data Sheet (formula-safe strings, preserved numeric values)
        ws_data = wb.create_sheet(title="Data")
        ws_data.append([sanitize_excel_value(str(c)) for c in safe_df.columns])
        for row in safe_df.itertuples(index=False, name=None):
            ws_data.append([sanitize_excel_value(v) for v in row])
        for col in ws_data.columns:
            max_len = max(len(str(c.value or "")) for c in list(col)[:100])
            ws_data.column_dimensions[get_column_letter(col[0].column)].width = min(max(max_len + 3, 12), 40)

        excel_buffer = io.BytesIO()
        wb.save(excel_buffer)
        excel_buffer.seek(0)
        safe_name = dataset.filename.rsplit(".", 1)[0] + "_export.xlsx"

        return StreamingResponse(
            excel_buffer,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate Excel export.",
        )


@router.post("/export-interactive-html")
async def export_interactive_html(
    payload: InteractiveExportRequest,
    current_user: User = Depends(get_current_user),
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db),
):
    """
    Exports a self-contained, 100% offline Power BI-style interactive HTML dashboard
    scoped strictly to the authorized workspace and selected dataset.
    """
    dataset, df = await _load_authorized_dataset(payload.dataset_uuid, workspace_id, db)

    # Fetch saved widgets strictly scoped to this workspace and dataset
    w_res = await db.execute(
        select(Widget)
        .where(
            Widget.workspace_id == workspace_id,
            Widget.dataset_uuid == dataset.uuid,
        )
        .order_by(Widget.layout_order.asc(), Widget.id.asc())
    )
    saved_widgets = [
        {
            "uuid": w.uuid,
            "title": w.title,
            "type": w.type,
            "xAxisColumn": w.xAxisColumn,
            "yAxisColumn": w.yAxisColumn,
            "xAxisKey": w.xAxisKey,
            "yAxisKey": w.yAxisKey,
            "showLabels": w.showLabels,
            "showGrid": w.showGrid,
            "smooth": w.smooth,
            "colorPalette": w.colorPalette,
            "filters_json": w.filters_json,
        }
        for w in w_res.scalars().all()
    ]

    # Fetch latest persisted AI insight for this workspace & dataset (if none passed explicitly)
    insight_text = payload.ai_insight_text
    insight_source = payload.ai_insight_source if insight_text else None
    if not insight_text:
        i_res = await db.execute(
            select(Insight)
            .where(
                Insight.workspace_id == workspace_id,
                Insight.upload_id == dataset.uuid,
                Insight.source_type == "DATASET_SUMMARY",
            )
            .order_by(Insight.created_at.desc())
            .limit(1)
        )
        ins = i_res.scalars().first()
        if ins and ins.narrative_text:
            insight_text = ins.narrative_text
            insight_source = "ai"

    version_label = "Cleaned copy" if dataset.filename.lower().startswith("healed_") else "Original upload"

    try:
        export_payload = build_interactive_dashboard_payload(
            dataset_name=dataset.filename,
            version_label=version_label,
            df=df,
            profile_report=dataset.health_report,
            saved_widgets=saved_widgets,
            ai_insight_text=insight_text,
            ai_insight_source=insight_source,
            forecast_snapshot=payload.forecast_snapshot,
            clustering_snapshot=payload.clustering_snapshot,
            chart_overrides=payload.chart_overrides,
        )
        html_doc = render_portable_html(export_payload)
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(ve))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to compile interactive HTML dashboard export.",
        )

    stem = dataset.filename.rsplit(".", 1)[0]
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("_") or "dataset"
    export_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    download_name = f"{safe_stem}_dashboard_{export_date}.html"

    return StreamingResponse(
        io.BytesIO(html_doc.encode("utf-8")),
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{download_name}"',
            "X-Content-Type-Options": "nosniff",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
