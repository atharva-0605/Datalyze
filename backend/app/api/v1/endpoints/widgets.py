from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.core.database import get_db
from app.api.deps import (
    ANALYST_AND_ABOVE,
    WorkspaceAccess,
    get_current_workspace_id,
    require_workspace_roles,
)
from app.models.dataset import Dataset
from app.models.user import User
from app.models.widget import Widget
from app.schemas.widget import WidgetRead, WidgetCreate, WidgetUpdate

router = APIRouter()


async def _validate_dataset_in_workspace(db: AsyncSession, workspace_id: int, dataset_uuid: Optional[str]) -> None:
    if not dataset_uuid:
        return
    res = await db.execute(
        select(Dataset.id).where(Dataset.uuid == dataset_uuid, Dataset.workspace_id == workspace_id)
    )
    if res.scalars().first() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Referenced dataset not found in this workspace context.",
        )

@router.get("/", response_model=List[WidgetRead])
async def list_widgets(
    dataset_uuid: Optional[str] = Query(default=None),
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db)
):
    """Retrieves persisted widgets scoped to the active workspace (and optionally dataset)."""
    stmt = select(Widget).where(Widget.workspace_id == workspace_id)
    if dataset_uuid:
        stmt = stmt.where(Widget.dataset_uuid == dataset_uuid)
    stmt = stmt.order_by(Widget.layout_order.asc(), Widget.id.asc())
    result = await db.execute(stmt)
    return result.scalars().all()

@router.post("/", response_model=WidgetRead, status_code=status.HTTP_201_CREATED)
async def create_widget(
    payload: WidgetCreate,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """Creates a persisted widget in the authorized workspace context (Analyst+)."""
    workspace_id = access.workspace_id
    await _validate_dataset_in_workspace(db, workspace_id, payload.dataset_uuid)
    db_widget = Widget(
        title=payload.title,
        type=payload.type,
        xAxisColumn=payload.xAxisColumn,
        yAxisColumn=payload.yAxisColumn,
        xAxisKey=payload.xAxisKey,
        yAxisKey=payload.yAxisKey,
        showLabels=payload.showLabels,
        showGrid=payload.showGrid,
        smooth=payload.smooth,
        colorPalette=payload.colorPalette,
        dataset_uuid=payload.dataset_uuid,
        filters_json=payload.filters_json,
        position_x=payload.position_x,
        position_y=payload.position_y,
        width=payload.width,
        height=payload.height,
        layout_order=payload.layout_order or 0,
        workspace_id=workspace_id
    )
    db.add(db_widget)
    await db.commit()
    await db.refresh(db_widget)
    return db_widget

@router.get("/{widget_uuid}", response_model=WidgetRead)
async def get_widget(
    widget_uuid: str,
    workspace_id: int = Depends(get_current_workspace_id),
    db: AsyncSession = Depends(get_db)
):
    """Gets details of a specific widget scoped to active tenant workspace."""
    result = await db.execute(
        select(Widget).where(
            Widget.uuid == widget_uuid,
            Widget.workspace_id == workspace_id
        )
    )
    widget = result.scalars().first()
    if not widget:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Widget not found or unauthorized access."
        )
    return widget

@router.put("/{widget_uuid}", response_model=WidgetRead)
async def update_widget(
    widget_uuid: str,
    payload: WidgetUpdate,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """Updates an existing widget scoped to authorized workspace (Analyst+)."""
    workspace_id = access.workspace_id
    result = await db.execute(
        select(Widget).where(
            Widget.uuid == widget_uuid,
            Widget.workspace_id == workspace_id
        )
    )
    widget = result.scalars().first()
    if not widget:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Widget not found or unauthorized access."
        )
        
    update_data = payload.model_dump(exclude_unset=True)
    if "dataset_uuid" in update_data:
        await _validate_dataset_in_workspace(db, workspace_id, update_data["dataset_uuid"])
    for key, value in update_data.items():
        setattr(widget, key, value)
        
    db.add(widget)
    await db.commit()
    await db.refresh(widget)
    return widget

@router.delete("/{widget_uuid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_widget(
    widget_uuid: str,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """Deletes a widget scoped to authorized workspace (Analyst+)."""
    workspace_id = access.workspace_id
    result = await db.execute(
        select(Widget).where(
            Widget.uuid == widget_uuid,
            Widget.workspace_id == workspace_id
        )
    )
    widget = result.scalars().first()
    if not widget:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Widget not found or unauthorized access."
        )
        
    await db.delete(widget)
    await db.commit()
    return
