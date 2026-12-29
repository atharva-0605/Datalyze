from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import List, Dict, Any
import io
import pandas as pd

from app.core.database import get_db
from app.api.deps import ANALYST_AND_ABOVE, WorkspaceAccess, require_workspace_roles
from app.models.user import User
from app.services.schema_mapper import schema_mapper_service

router = APIRouter()

@router.post("/preview-headers")
async def preview_headers_endpoint(
    file: UploadFile = File(...),
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
):
    """
    Extracts headers and available Excel sheets safely without assuming retail schemas.
    """
    filename = (file.filename or "").lower()
    content = await file.read()
    available_sheets: List[str] = []

    try:
        if filename.endswith(".csv"):
            decoded = None
            for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
                try:
                    decoded = content.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if decoded is None:
                raise ValueError("Unable to decode CSV text encoding.")
            df = pd.read_csv(io.StringIO(decoded), nrows=2)
            headers = [str(h) for h in df.columns.tolist()]
        elif filename.endswith((".xlsx", ".xls")):
            with pd.ExcelFile(io.BytesIO(content), engine="openpyxl" if filename.endswith(".xlsx") else None) as xf:
                available_sheets = list(xf.sheet_names)
                if not available_sheets:
                    raise ValueError("Workbook has no sheets.")
                df = pd.read_excel(xf, sheet_name=available_sheets[0], nrows=2)
                headers = [str(h) for h in df.columns.tolist()]
        elif filename.endswith(".json"):
            df = pd.read_json(io.BytesIO(content), nrows=2)
            headers = [str(h) for h in df.columns.tolist()]
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported file format. Please upload CSV, Excel, or JSON."
            )
        return {
            "status": "success",
            "headers": headers,
            "available_sheets": available_sheets,
            "selected_sheet": available_sheets[0] if available_sheets else None,
        }
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to parse uploaded file headers."
        )

class SchemaAnalyzeRequest(BaseModel):
    uploaded_columns: List[str]
    target_columns: List[str]

class SchemaConfirmItem(BaseModel):
    detected_header: str
    mapped_header: str
    confidence_score: float

class SchemaConfirmRequest(BaseModel):
    mappings: List[SchemaConfirmItem]

@router.post("/analyze")
async def analyze_schema_endpoint(
    payload: SchemaAnalyzeRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """
    POST route returning suggestions for custom headers (Analyst+).
    """
    workspace_id = access.workspace_id
    try:
        suggestions = await schema_mapper_service.analyze_incoming_schema(
            workspace_id=workspace_id,
            uploaded_columns=payload.uploaded_columns,
            target_columns=payload.target_columns,
            db=db
        )
        return {"status": "success", "suggestions": suggestions}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to analyze uploaded column schemas: {str(e)}"
        )

@router.post("/confirm")
async def confirm_schema_endpoint(
    payload: SchemaConfirmRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ANALYST_AND_ABOVE)),
    db: AsyncSession = Depends(get_db)
):
    """
    POST route saving confirmed mappings to the self-learning database cache (Analyst+).
    """
    workspace_id = access.workspace_id
    try:
        raw_list = [item.model_dump() for item in payload.mappings]
        await schema_mapper_service.confirm_mappings(
            workspace_id=workspace_id,
            mappings_list=raw_list,
            db=db
        )
        return {"status": "success", "message": "Mappings saved successfully to database."}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to confirm schema mapping matrices: {str(e)}"
        )
