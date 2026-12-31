import os
import uuid
import logging
import json
import matplotlib
matplotlib.use('Agg') # Force headless matplotlib rendering
import matplotlib.pyplot as plt
import pandas as pd
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor

import tempfile
from app.core.ai_engine import cloud_ai_engine, AIServiceError
from app.core.object_storage import (
    StorageError,
    get_object_storage,
    make_workspace_object_key,
    to_portable_ref,
)
from app.core.storage import get_workspace_dir, to_portable_path
from app.models.insight import Report
from app.models.dataset import Dataset
from app.models.workspace import Workspace
from app.services.doctor import doctor_service
from app.services.ml_engine import ml_engine_service

logger = logging.getLogger("app.services.report_generator")

class ExecutiveReportGenerator:
    async def generate_executive_presentation(
        self,
        workspace_id: int,
        selected_sections: list,
        db: AsyncSession,
    ) -> str:
        from app.core.storage import resolve_stored_path
        report, _ = await self.generate_executive_presentation_record(workspace_id, selected_sections, db)
        storage = get_object_storage()
        if not storage.is_cloud:
            return str(resolve_stored_path(report.file_path))
        return report.file_path

    async def generate_executive_presentation_record(
        self,
        workspace_id: int,
        selected_sections: list,
        db: AsyncSession,
        dataset_uuid: str | None = None,
    ) -> tuple[Report, str]:
        """
        Generates a professional PowerPoint presentation deck based on the selected sections,
        active dataset stats, what-if simulations, and custom AI executive bullets.
        Persists the PPTX to the active storage backend (local or private Supabase Storage).
        """
        # 1. Fetch workspace and target/active dataset details (strictly workspace-scoped)
        workspace_res = await db.execute(select(Workspace).where(Workspace.id == workspace_id))
        workspace = workspace_res.scalars().first()
        workspace_name = workspace.name if workspace else f"Workspace {workspace_id}"

        if dataset_uuid:
            dataset_res = await db.execute(
                select(Dataset).where(
                    Dataset.workspace_id == workspace_id,
                    Dataset.uuid == dataset_uuid,
                )
            )
            active_dataset = dataset_res.scalars().first()
            if not active_dataset:
                raise ValueError("Selected dataset was not found in this workspace.")
        else:
            dataset_res = await db.execute(
                select(Dataset).where(Dataset.workspace_id == workspace_id).order_by(Dataset.created_at.desc())
            )
            active_dataset = dataset_res.scalars().first()
            if not active_dataset:
                raise ValueError("No active dataset found in the current workspace context to generate a report.")

        df = doctor_service.load_dataframe(active_dataset.storage_path, workspace_id=workspace_id)
        health_report = active_dataset.health_report or {}
        summary = health_report.get("summary", {})
        suggested_actions = health_report.get("suggested_actions", [])

        storage = get_object_storage()
        filename = f"Executive_Report_{workspace_id}_{uuid.uuid4().hex[:8]}.pptx"
        object_key = make_workspace_object_key(workspace_id, "exports", filename)
        tmp_dir_obj = tempfile.TemporaryDirectory(prefix="dlz_pptx_") if storage.is_cloud else None
        export_dir = tmp_dir_obj.name if tmp_dir_obj is not None else str(get_workspace_dir(workspace_id, "exports"))
        output_path = os.path.join(export_dir, filename)
        try:
            return await self._build_and_save_presentation(
                workspace_id=workspace_id,
                workspace_name=workspace_name,
                active_dataset=active_dataset,
                df=df,
                health_report=health_report,
                summary=summary,
                suggested_actions=suggested_actions,
                selected_sections=selected_sections,
                export_dir=export_dir,
                output_path=output_path,
                filename=filename,
                object_key=object_key,
                storage=storage,
                db=db,
            )
        finally:
            if tmp_dir_obj is not None:
                tmp_dir_obj.cleanup()

    async def _build_and_save_presentation(
        self,
        *,
        workspace_id: int,
        workspace_name: str,
        active_dataset: Dataset,
        df: pd.DataFrame,
        health_report: dict,
        summary: dict,
        suggested_actions: list,
        selected_sections: list,
        export_dir: str,
        output_path: str,
        filename: str,
        object_key: str,
        storage,
        db: AsyncSession,
    ) -> tuple[Report, str]:

        # Initialize PPTX presentation
        prs = Presentation()
        # Set slide width and height to 16:9 widescreen format (13.333 x 7.5 inches)
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        blank_slide_layout = prs.slide_layouts[6] # Blank slide layout

        # Color schemes definitions
        DARK_BLUE = RGBColor(15, 32, 67)
        TEAL = RGBColor(14, 165, 233)
        SLATE = RGBColor(71, 85, 105)
        WHITE = RGBColor(255, 255, 255)

        # ----------------------------------------------------
        # SLIDE 1: Title Slide (Widescreen layout)
        # ----------------------------------------------------
        slide1 = prs.slides.add_slide(blank_slide_layout)
        
        # solid background color
        bg = slide1.background
        fill = bg.fill
        fill.solid()
        fill.fore_color.rgb = DARK_BLUE

        # Title block
        txBox = slide1.shapes.add_textbox(Inches(1.0), Inches(2.2), Inches(11.333), Inches(3.0))
        tf = txBox.text_frame
        tf.word_wrap = True

        p1 = tf.paragraphs[0]
        p1.text = "DATALYZE AI"
        p1.font.bold = True
        p1.font.size = Pt(22)
        p1.font.color.rgb = TEAL
        p1.font.name = 'Arial'

        p2 = tf.add_paragraph()
        p2.text = f"{workspace_name.upper()} PERFORMANCE PACK"
        p2.font.bold = True
        p2.font.size = Pt(36)
        p2.font.color.rgb = WHITE
        p2.font.name = 'Arial'
        p2.space_after = Pt(20)

        p3 = tf.add_paragraph()
        p3.text = f"Automated Executive Presentation  •  Compiled on {datetime.now().strftime('%Y-%m-%d')}"
        p3.font.size = Pt(14)
        p3.font.color.rgb = RGBColor(148, 163, 184)
        p3.font.name = 'Arial'

        normalized_sections = {str(s).strip().lower() for s in (selected_sections or [])}
        include_health = any(k in normalized_sections for k in ("health", "data health scorecard"))
        include_simulation = any(k in normalized_sections for k in ("simulation", "what-if simulation projections"))
        include_segmentation = any(k in normalized_sections for k in ("segmentation", "customer segmentation badges"))

        numeric_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and df[c].notna().sum() > 0]
        primary_num_col = numeric_cols[0] if numeric_cols else None

        # ----------------------------------------------------
        # SLIDE 2: Data Health & Profiling Summary (Optional)
        # ----------------------------------------------------
        if include_health:
            slide2 = prs.slides.add_slide(blank_slide_layout)
            
            # Header title block
            txBox2 = slide2.shapes.add_textbox(Inches(0.75), Inches(0.5), Inches(11.8), Inches(1.0))
            tf2 = txBox2.text_frame
            p_title2 = tf2.paragraphs[0]
            p_title2.text = "DATA HEALTH & INGESTION PROFILE"
            p_title2.font.bold = True
            p_title2.font.size = Pt(24)
            p_title2.font.color.rgb = DARK_BLUE
            p_title2.font.name = 'Arial'

            # Metric KPIs containers
            left_metrics = slide2.shapes.add_textbox(Inches(0.75), Inches(1.8), Inches(5.0), Inches(4.5))
            tf_m = left_metrics.text_frame
            tf_m.word_wrap = True

            pm1 = tf_m.paragraphs[0]
            pm1.text = "Dataset Ingestion Diagnostics"
            pm1.font.bold = True
            pm1.font.size = Pt(18)
            pm1.font.color.rgb = TEAL
            pm1.space_after = Pt(12)

            metrics_list = [
                f"• Health Index Score: {active_dataset.health_score}/100",
                f"• Total Dataset Rows: {active_dataset.row_count or 0:,}",
                f"• Total Data Columns: {active_dataset.column_count or 0:,}",
                f"• Missing Data Cells: {summary.get('missing_cells', 0):,} ({summary.get('missing_percentage', 0)}%)",
                f"• Duplicate Row Count: {summary.get('duplicate_rows', 0):,} ({summary.get('duplicate_percentage', 0)}%)",
            ]
            for m in metrics_list:
                pm = tf_m.add_paragraph()
                pm.text = m
                pm.font.size = Pt(14)
                pm.font.color.rgb = SLATE
                pm.space_after = Pt(8)

            # Use actual suggested actions; synthesize via AI only when available
            bullets = list(suggested_actions[:5]) if suggested_actions else ["No data quality issues flagged by profiling."]
            ai_bullets_heading = "Data Doctor Profiling Actions"
            if suggested_actions:
                ai_actions_prompt = f"""
                Synthesize this anomaly suggested action items list into 3 concise executive bullet points (max 10 words each).

                Actions List:
                {json.dumps(suggested_actions[:20], indent=2)}

                Respond only as a JSON array of strings: ["bullet 1", "bullet 2", "bullet 3"]
                Do not include preambles, explanations, or code fencing blocks.
                """
                try:
                    raw_ans = await cloud_ai_engine.generate_insight(
                        prompt=ai_actions_prompt,
                        system_prompt="You are a data validation expert. Output ONLY raw JSON string arrays."
                    )
                    raw_ans = raw_ans.strip()
                    if raw_ans.startswith("```"):
                        lines = raw_ans.splitlines()
                        if lines and lines[0].startswith("```"):
                            lines = lines[1:]
                        if lines and lines[-1].startswith("```"):
                            lines = lines[:-1]
                        raw_ans = "\n".join(lines).strip()
                    parsed_bullets = json.loads(raw_ans)
                    if isinstance(parsed_bullets, list) and all(isinstance(x, str) for x in parsed_bullets) and parsed_bullets:
                        bullets = parsed_bullets
                        ai_bullets_heading = "AI Data Doctor Recommendations"
                except (AIServiceError, Exception) as e:
                    logger.warning(f"AI recommendations unavailable, using raw profiling actions: {e}")

            right_aiBox = slide2.shapes.add_textbox(Inches(6.25), Inches(1.8), Inches(6.25), Inches(4.5))
            tf_ai = right_aiBox.text_frame
            tf_ai.word_wrap = True

            pa1 = tf_ai.paragraphs[0]
            pa1.text = ai_bullets_heading
            pa1.font.bold = True
            pa1.font.size = Pt(18)
            pa1.font.color.rgb = DARK_BLUE
            pa1.space_after = Pt(12)

            for b in bullets:
                p_b = tf_ai.add_paragraph()
                p_b.text = f"• {b}"
                p_b.font.size = Pt(14)
                p_b.font.color.rgb = SLATE
                p_b.space_after = Pt(10)

        # ----------------------------------------------------
        # SLIDE 3: Trend Forecast Projections (Optional, real data only)
        # ----------------------------------------------------
        if include_simulation:
            slide3 = prs.slides.add_slide(blank_slide_layout)
            
            txBox3 = slide3.shapes.add_textbox(Inches(0.75), Inches(0.5), Inches(11.8), Inches(1.0))
            tf3 = txBox3.text_frame
            p_title3 = tf3.paragraphs[0]
            p_title3.text = "TREND FORECAST PROJECTIONS"
            p_title3.font.bold = True
            p_title3.font.size = Pt(24)
            p_title3.font.color.rgb = DARK_BLUE
            p_title3.font.name = 'Arial'

            sim_txtBox = slide3.shapes.add_textbox(Inches(0.75), Inches(1.8), Inches(5.0), Inches(4.5))
            tf_sim = sim_txtBox.text_frame
            tf_sim.word_wrap = True

            ps1 = tf_sim.paragraphs[0]
            ps1.text = f"Linear Trend Model ({primary_num_col})" if primary_num_col else "Forecast Unavailable"
            ps1.font.bold = True
            ps1.font.size = Pt(18)
            ps1.font.color.rgb = TEAL
            ps1.space_after = Pt(12)

            if primary_num_col:
                series = pd.to_numeric(df[primary_num_col], errors='coerce').dropna().tolist()
                if len(series) >= 2:
                    forecast_res = ml_engine_service.forecast_trend(historical_data=series, horizon_days=12, what_if_growth=0.0)
                    sim_desc = (
                        f"Linear regression computed from {len(series)} non-null observations of '{primary_num_col}' "
                        f"(slope: {forecast_res['slope']:.2f}, intercept: {forecast_res['intercept']:.2f})."
                    )
                    p_desc = tf_sim.add_paragraph()
                    p_desc.text = sim_desc
                    p_desc.font.size = Pt(14)
                    p_desc.font.color.rgb = SLATE
                    p_desc.space_after = Pt(14)

                    fig, ax = plt.subplots(figsize=(6, 4))
                    hist_tail = series[-24:]
                    hist_x = list(range(1, len(hist_tail) + 1))
                    proj_x = list(range(len(hist_tail) + 1, len(hist_tail) + len(forecast_res["projection"]) + 1))
                    ax.plot(hist_x, hist_tail, label='Historical (actual)', color='#64748b', linewidth=2)
                    ax.plot(proj_x, forecast_res["projection"], label='Linear projection', color='#0ea5e9', linewidth=2.5, linestyle='--')
                    ax.set_title(f"{primary_num_col}: Actual vs Linear Projection", fontsize=10, fontweight='bold', color='#0f172a')
                    ax.set_xlabel("Observation index", fontsize=8)
                    ax.set_ylabel(primary_num_col, fontsize=8)
                    ax.legend(fontsize=8, loc='upper left')
                    ax.grid(True, linestyle=':', alpha=0.6)

                    chart_path = os.path.join(export_dir, f"chart_sim_{workspace_id}_{uuid.uuid4().hex[:6]}.png")
                    fig.tight_layout()
                    fig.savefig(chart_path, dpi=200)
                    plt.close(fig)

                    slide3.shapes.add_picture(chart_path, Inches(6.5), Inches(1.8), width=Inches(6.0))
                    if os.path.exists(chart_path):
                        os.remove(chart_path)
                else:
                    p_desc = tf_sim.add_paragraph()
                    p_desc.text = f"Insufficient numeric observations in '{primary_num_col}' to compute a trend projection (need at least 2)."
                    p_desc.font.size = Pt(14)
                    p_desc.font.color.rgb = SLATE
            else:
                p_desc = tf_sim.add_paragraph()
                p_desc.text = "No numeric column with valid values was found in this dataset; forecast chart omitted."
                p_desc.font.size = Pt(14)
                p_desc.font.color.rgb = SLATE

        # ----------------------------------------------------
        # SLIDE 4: Value Clustering Segments (Optional, real data only)
        # ----------------------------------------------------
        if include_segmentation:
            slide4 = prs.slides.add_slide(blank_slide_layout)
            
            txBox4 = slide4.shapes.add_textbox(Inches(0.75), Inches(0.5), Inches(11.8), Inches(1.0))
            tf4 = txBox4.text_frame
            p_title4 = tf4.paragraphs[0]
            p_title4.text = "VALUE CLUSTERING SEGMENTS"
            p_title4.font.bold = True
            p_title4.font.size = Pt(24)
            p_title4.font.color.rgb = DARK_BLUE
            p_title4.font.name = 'Arial'

            seg_txtBox = slide4.shapes.add_textbox(Inches(0.75), Inches(1.8), Inches(5.0), Inches(4.5))
            tf_seg = seg_txtBox.text_frame
            tf_seg.word_wrap = True

            pseg1 = tf_seg.paragraphs[0]
            pseg1.text = f"K-Means Clusters ({primary_num_col})" if primary_num_col else "Segmentation Unavailable"
            pseg1.font.bold = True
            pseg1.font.size = Pt(18)
            pseg1.font.color.rgb = TEAL
            pseg1.space_after = Pt(12)

            if primary_num_col:
                series = pd.to_numeric(df[primary_num_col], errors='coerce').dropna().tolist()
                if len(series) >= 3:
                    cluster_res = ml_engine_service.kmeans_clustering(data_points=series, k=3)
                    counts: dict[str, int] = {}
                    for a in cluster_res["assignments"]:
                        lbl = a["label"]
                        counts[lbl] = counts.get(lbl, 0) + 1
                    total_pts = len(cluster_res["assignments"])
                    categories = list(counts.keys())
                    pcts = [round((counts[c] / total_pts) * 100, 1) for c in categories]

                    p_cdesc = tf_seg.add_paragraph()
                    p_cdesc.text = (
                        f"1D K-Means clustering computed on {total_pts} non-null values of '{primary_num_col}'. "
                        + ", ".join(f"{c}: {counts[c]} ({p}%)" for c, p in zip(categories, pcts)) + "."
                    )
                    p_cdesc.font.size = Pt(14)
                    p_cdesc.font.color.rgb = SLATE
                    p_cdesc.space_after = Pt(12)

                    fig2, ax2 = plt.subplots(figsize=(6, 4))
                    colors = ['#0f2043', '#0ea5e9', '#10b981', '#cbd5e1'][:len(categories)]
                    ax2.bar(categories, pcts, color=colors, edgecolor='#e2e8f0', width=0.6)
                    ax2.set_title(f"{primary_num_col} Cluster Distribution (%)", fontsize=10, fontweight='bold', color='#0f172a')
                    ax2.set_ylabel("Share of records (%)", fontsize=8)
                    ax2.tick_params(axis='x', rotation=15, labelsize=8)

                    chart_path2 = os.path.join(export_dir, f"chart_seg_{workspace_id}_{uuid.uuid4().hex[:6]}.png")
                    fig2.tight_layout()
                    fig2.savefig(chart_path2, dpi=200)
                    plt.close(fig2)

                    slide4.shapes.add_picture(chart_path2, Inches(6.5), Inches(1.8), width=Inches(6.0))
                    if os.path.exists(chart_path2):
                        os.remove(chart_path2)
                else:
                    p_cdesc = tf_seg.add_paragraph()
                    p_cdesc.text = f"Insufficient numeric observations in '{primary_num_col}' for clustering (need at least 3)."
                    p_cdesc.font.size = Pt(14)
                    p_cdesc.font.color.rgb = SLATE
            else:
                p_cdesc = tf_seg.add_paragraph()
                p_cdesc.text = "No numeric column with valid values was found in this dataset; segmentation chart omitted."
                p_cdesc.font.size = Pt(14)
                p_cdesc.font.color.rgb = SLATE

        # Save presentation file
        prs.save(output_path)

        # Persist to active storage backend (upload on cloud; portable path on local)
        from fastapi import HTTPException
        from app.core.object_storage import check_workspace_storage_quota, record_pending_cleanup_db

        pptx_size = os.path.getsize(output_path) if os.path.exists(output_path) else 0
        try:
            await check_workspace_storage_quota(db, workspace_id, pptx_size)
        except HTTPException:
            if not storage.is_cloud and os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except OSError:
                    pass
            raise

        pptx_mime = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        if storage.is_cloud:
            portable_path = await storage.aupload_file(
                output_path,
                object_key,
                content_type=pptx_mime,
                workspace_id=workspace_id,
            )
        else:
            portable_path = to_portable_path(output_path)

        # Persist report metadata in the canonical reports table only (exact file_size)
        report = Report(
            workspace_id=workspace_id,
            dataset_uuid=active_dataset.uuid,
            report_type="PPTX",
            title=f"{workspace_name} Executive Presentation",
            status="completed",
            file_path=portable_path,
            file_size=pptx_size,
        )
        db.add(report)
        try:
            await db.commit()
            await db.refresh(report)
        except Exception:
            await db.rollback()
            if storage.is_cloud:
                try:
                    await storage.adelete(portable_path, workspace_id=workspace_id)
                except StorageError as clean_exc:
                    await record_pending_cleanup_db(db, portable_path, workspace_id, str(clean_exc))
            elif os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except OSError:
                    pass
            raise

        return report, filename

report_generator_service = ExecutiveReportGenerator()
