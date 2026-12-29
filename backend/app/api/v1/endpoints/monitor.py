from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import ALL_WORKSPACE_ROLES, assert_workspace_access, get_current_user
from app.core.database import get_db
from app.models.monitor import DatasetFingerprint
from app.models.user import User

router = APIRouter()


class DriftLogResponse(BaseModel):
    id: int
    upload_id: str
    column_name: str
    mean_value: Optional[float] = None
    std_dev_value: Optional[float] = None
    cardinality: int
    drift_status: str  # "BASELINE", "STABLE", "WARNING", "DRIFTED", "INSUFFICIENT_DATA", "INCOMPATIBLE"
    p_value: Optional[float] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


@router.get("/workspace/{workspace_id}/drift-history", response_model=List[DriftLogResponse])
async def get_workspace_drift_history(
    workspace_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns chronological dataset profile metrics and drift status logs.
    Enforces workspace tenancy isolation checking.
    """
    await assert_workspace_access(db, current_user, workspace_id, allowed_roles=ALL_WORKSPACE_ROLES)

    stmt = (
        select(DatasetFingerprint)
        .where(DatasetFingerprint.workspace_id == workspace_id)
        .order_by(DatasetFingerprint.created_at.desc())
    )
    res = await db.execute(stmt)
    return res.scalars().all()
