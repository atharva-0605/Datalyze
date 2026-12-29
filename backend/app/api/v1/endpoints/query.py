from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import (
    ALL_WORKSPACE_ROLES,
    ANALYST_AND_ABOVE,
    WorkspaceAccess,
    require_workspace_roles,
)
from app.core.database import get_db
from app.models.dataset import Dataset
from app.services.chat_copilot import chat_copilot_service, generate_suggested_questions
from app.services.doctor import doctor_service

router = APIRouter()


class ChatQueryRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=1000)
    dataset_uuid: Optional[str] = None


class ChatQueryResponse(BaseModel):
    answer_text: str
    data: List[Dict[str, Any]]
    chart_hint: str  # "bar", "line", "pie", "none"
    status: str = "ok"
    error_code: Optional[str] = None
    operation: Optional[str] = None
    selected_columns: List[str] = []
    applied_filters: List[Dict[str, Any]] = []
    records_analyzed: int = 0
    total_rows: int = 0
    verified_results: Optional[Any] = None
    limitations: List[str] = []


class ChatHistoryItem(BaseModel):
    id: int
    role: str
    message_text: str
    chart_hint: Optional[str] = "none"
    chart_data: Optional[Any] = None
    metadata_json: Optional[Dict[str, Any]] = None
    dataset_uuid: Optional[str] = None
    created_at: str


@router.post("/chat", response_model=ChatQueryResponse)
async def chat_with_analyst_copilot(
    payload: ChatQueryRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """
    Dataset-grounded Conversational Analyst Copilot.
    Enforces strict workspace membership, dataset isolation, and Analyst+ role.
    """
    if payload.dataset_uuid:
        ds_exists = (
            await db.execute(
                select(Dataset.id).where(
                    Dataset.uuid == payload.dataset_uuid,
                    Dataset.workspace_id == access.workspace_id,
                )
            )
        ).scalars().first()
        if ds_exists is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Dataset not found in this workspace context.",
            )

    try:
        return await chat_copilot_service.process_query(
            session_id=payload.session_id,
            workspace_id=access.workspace_id,
            user_message=payload.message,
            db=db,
            dataset_uuid=payload.dataset_uuid,
            user_id=access.user.id,
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate copilot analysis response.",
        )


@router.get("/history", response_model=List[ChatHistoryItem])
async def get_chat_history(
    session_id: str = Query(..., min_length=1, max_length=128),
    dataset_uuid: Optional[str] = Query(default=None),
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Returns persisted conversation messages scoped strictly to workspace, user, and dataset."""
    rows = await chat_copilot_service.get_history(
        session_id=session_id,
        workspace_id=access.workspace_id,
        db=db,
        user_id=access.user.id,
        dataset_uuid=dataset_uuid,
    )
    return [
        ChatHistoryItem(
            id=r.id,
            role=r.role,
            message_text=r.message_text,
            chart_hint=r.chart_hint or "none",
            chart_data=r.chart_data,
            metadata_json=r.metadata_json,
            dataset_uuid=r.dataset_uuid,
            created_at=r.created_at.isoformat(),
        )
        for r in rows
    ]


@router.delete("/history")
async def clear_chat_history(
    session_id: str = Query(..., min_length=1, max_length=128),
    dataset_uuid: Optional[str] = Query(default=None),
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """Clears the current user's messages for a specific session (start fresh)."""
    deleted = await chat_copilot_service.clear_history(
        session_id=session_id,
        workspace_id=access.workspace_id,
        db=db,
        user_id=access.user.id,
        dataset_uuid=dataset_uuid,
    )
    return {"deleted": deleted}


@router.get("/sessions")
async def list_chat_sessions(
    dataset_uuid: Optional[str] = Query(default=None),
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Lists recent conversation sessions belonging to the current user in this workspace."""
    return await chat_copilot_service.list_sessions(
        workspace_id=access.workspace_id,
        db=db,
        user_id=access.user.id,
        dataset_uuid=dataset_uuid,
    )


@router.get("/suggestions")
async def get_schema_suggestions(
    dataset_uuid: str = Query(...),
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Generates schema-aware suggested questions without invoking AI."""
    ds = (
        await db.execute(
            select(Dataset).where(
                Dataset.uuid == dataset_uuid,
                Dataset.workspace_id == access.workspace_id,
            )
        )
    ).scalars().first()
    if not ds:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found in this workspace context.",
        )
    try:
        df = doctor_service.load_dataframe(ds.storage_path, workspace_id=access.workspace_id)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to load dataset schema for suggestions.",
        )
    return {"dataset_uuid": ds.uuid, "suggestions": generate_suggested_questions(df)}
