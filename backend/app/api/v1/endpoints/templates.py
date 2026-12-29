import os
import shutil
import uuid
import logging
from typing import List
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
from app.core.storage import get_storage_root, resolve_stored_path, sanitize_filename
from app.api.deps import ANALYST_AND_ABOVE, WorkspaceAccess, get_current_user, require_workspace_roles
from app.models.user import User
from app.models.template import Template
from app.models.dataset import Dataset
from app.services.doctor import doctor_service
from app.services.drift_monitor import drift_monitor_service

logger = logging.getLogger("app.api.v1.templates")

router = APIRouter()

# --- Pydantic Schemas ---
class TemplateRead(BaseModel):
    id: int
    name: str
    description: str
    sample_csv_path: str
    default_config_json: str

    model_config = ConfigDict(from_attributes=True)

class TemplateCloneResponse(BaseModel):
    status: str
    dataset_uuid: str
    dataset_name: str

# --- REST Endpoints ---

@router.get("/", response_model=List[TemplateRead])
async def list_templates(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    GET route fetching all available system marketplace templates.
    Synchronizes disk template files into the database catalog first.
    """
    templates_dir = str(get_storage_root() / "templates")

    TEMPLATES_METADATA = {
        "student_productivity.csv": {
            "name": "Student Productivity (Sample Dataset)",
            "description": "Demo sample dataset illustrating student milestone time allocation, productivity metrics, and focus velocity streaks.",
            "default_config_json": '{"growthRate": 0.15, "attritionRate": 0.05, "targetSector": "Productivity", "isSample": true}'
        },
        "food_delivery.csv": {
            "name": "Food Delivery Operations (Sample Dataset)",
            "description": "Demo sample dataset illustrating fulfillment bottlenecks and regional delivery volume trends.",
            "default_config_json": '{"growthRate": 0.10, "attritionRate": 0.03, "targetSector": "Logistics", "isSample": true}'
        },
        "security_auditor.csv": {
            "name": "Security Auditor Compliance (Sample Dataset)",
            "description": "Demo sample dataset illustrating risk validation pass rates and compliance audit discrepancies.",
            "default_config_json": '{"growthRate": 0.18, "attritionRate": 0.12, "targetSector": "Compliance", "isSample": true}'
        },
        "retail_sales_demo.csv": {
            "name": "Retail Sales (Sample Dataset)",
            "description": "Demo sample dataset illustrating regional retail revenue, margin, and transaction streams.",
            "default_config_json": '{"growthRate": 0.22, "attritionRate": 0.07, "targetSector": "Commercial Revenue", "isSample": true}'
        },
        "saas_churn_demo.csv": {
            "name": "SaaS Enterprise Churn (Sample Dataset)",
            "description": "Demo sample dataset illustrating monthly recurring charges, tenure, support tickets, and churn metrics.",
            "default_config_json": '{"growthRate": 0.25, "attritionRate": 0.08, "targetSector": "SaaS Enterprise", "isSample": true}'
        }
    }

    try:
        if os.path.exists(templates_dir):
            # Fetch existing
            res = await db.execute(select(Template))
            existing_records = res.scalars().all()
            existing_paths = {os.path.basename(t.sample_csv_path) for t in existing_records}
            
            # Scan files and insert missing
            files = os.listdir(templates_dir)
            changed = False
            for file in files:
                if file.endswith(".csv") and file in TEMPLATES_METADATA:
                    if file not in existing_paths:
                        meta = TEMPLATES_METADATA[file]
                        db_template = Template(
                            name=meta["name"],
                            description=meta["description"],
                            sample_csv_path=f"storage/templates/{file}",
                            default_config_json=meta["default_config_json"]
                        )
                        db.add(db_template)
                        changed = True
            if changed:
                await db.commit()
    except Exception as e:
        logger.error(f"Failed to synchronize templates from disk to DB: {e}")

    stmt = select(Template).order_by(Template.id.asc())
    res = await db.execute(stmt)
    return res.scalars().all()

@router.post("/{template_id}/clone", response_model=TemplateCloneResponse)
async def clone_template(
    template_id: int,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """
    POST route cloning a dataset template directly into the authorized workspace (Analyst+).
    """
    workspace_id = access.workspace_id
    current_user = access.user
    # 1. Fetch template by ID
    stmt = select(Template).where(Template.id == template_id)
    res = await db.execute(stmt)
    template = res.scalars().first()
    
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found in the marketplace catalog."
        )

    TEMPLATE_KEY_MAP = {
        "student_productivity.csv": "productivity_time",
        "food_delivery.csv": "operations_logistics",
        "security_auditor.csv": "compliance_audit",
        "retail_sales_demo.csv": "commercial_revenue",
        "saas_churn_demo.csv": "commercial_revenue",
    }
    try:
        src_csv = resolve_stored_path(template.sample_csv_path)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source template CSV file is missing on the server."
        )
    if not src_csv.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source template CSV file is missing on the server."
        )

    try:
        # Copy bundled read-only sample CSV into active workspace storage (local or private Supabase)
        file_uuid = str(uuid.uuid4())
        safe_base = sanitize_filename(src_csv.name)
        dest_filename = f"sample_{file_uuid[:8]}_{safe_base}"
        file_size = src_csv.stat().st_size

        await check_workspace_storage_quota(db, workspace_id, file_size)

        profile = doctor_service.profile_dataset(str(src_csv))
        storage = get_object_storage()
        dest_key = make_workspace_object_key(workspace_id, "datasets", dest_filename)
        stored_ref = await storage.aupload_file(
            src_csv,
            dest_key,
            content_type="text/csv",
            workspace_id=workspace_id,
        )

        db_dataset = Dataset(
            uuid=file_uuid,
            filename=dest_filename,
            storage_path=stored_ref,
            file_size=file_size,
            content_type="text/csv",
            row_count=profile["summary"].get("total_rows"),
            column_count=profile["summary"].get("total_columns"),
            health_score=profile["health_score"],
            health_report=profile,
            workspace_id=workspace_id,
            uploaded_by_id=current_user.id,
            template_id=template.id,
            template_key=TEMPLATE_KEY_MAP.get(safe_base.lower(), "commercial_revenue"),
        )
        db.add(db_dataset)
        try:
            await db.commit()
            await db.refresh(db_dataset)
        except Exception:
            await db.rollback()
            try:
                await storage.adelete(stored_ref, workspace_id=workspace_id)
            except StorageError as clean_exc:
                await record_pending_cleanup_db(db, stored_ref, workspace_id, str(clean_exc))
            raise

        # 5. Run the statistical drift monitor using the local bundled CSV (zero extra cloud download)
        try:
            df = doctor_service.load_dataframe(str(src_csv))
            await drift_monitor_service.evaluate_dataset_drift(
                workspace_id=workspace_id,
                upload_id=file_uuid,
                df=df,
                db=db
            )
        except Exception as drift_err:
            logger.error(f"Error evaluating dataset drift during template clone: {drift_err}")

        return TemplateCloneResponse(
            status="success",
            dataset_uuid=db_dataset.uuid,
            dataset_name=template.name
        )

    except HTTPException:
        raise
    except StorageError as exc:
        raise map_storage_error_to_http(exc)
    except Exception as e:
        logger.error(f"Failed to clone template {template.name}: {type(e).__name__}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to clone sample template dataset."
        )
