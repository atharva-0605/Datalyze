import asyncio
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import (
    ADMIN_AND_ABOVE,
    ALL_WORKSPACE_ROLES,
    WorkspaceAccess,
    require_workspace_roles,
)
from app.core.database import get_db
from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.integration import Integration
from app.models.report_share import DigestDeliveryLog
from app.models.workspace import Workspace
from app.services.email_service import (
    build_workspace_digest_content,
    is_smtp_configured,
    send_smtp_email,
    smtp_status_summary,
    test_smtp_connection,
    validate_webhook_url,
)

logger = logging.getLogger("app.api.v1.integrations")
router = APIRouter()

_SECRET_FIELD_RE = re.compile(r"(secret|password|token|api_key|webhook)", re.IGNORECASE)
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SUPPORTED_INTEGRATION_TYPES = {"EMAIL", "SLACK"}


def _mask_config(config_json: str) -> str:
    try:
        parsed = json.loads(config_json or "{}")
    except Exception:
        return "{}"
    if not isinstance(parsed, dict):
        return "{}"
    masked: Dict[str, Any] = {}
    for k, v in parsed.items():
        if _SECRET_FIELD_RE.search(str(k)) and v:
            s = str(v)
            masked[k] = f"***{s[-4:]}" if len(s) > 6 else "***"
        else:
            masked[k] = v
    return json.dumps(masked)


class IntegrationRead(BaseModel):
    id: int
    workspace_id: int
    type: str
    config_json: str
    is_active: int

    model_config = ConfigDict(from_attributes=True)


class IntegrationSaveRequest(BaseModel):
    type: str
    config_json: str
    is_active: Optional[int] = 1


class DigestTriggerRequest(BaseModel):
    frequency: str = Field(default="Manual", max_length=32)
    recipient_email: Optional[str] = Field(default=None, max_length=255)


@router.get("/smtp-status")
async def get_smtp_status(
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
):
    """Returns non-secret SMTP readiness metadata."""
    return smtp_status_summary()


@router.post("/trigger-digest")
async def trigger_digest(
    payload: DigestTriggerRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ADMIN_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """
    Authenticated, workspace-scoped manual email digest trigger (Admin/Owner only).
    Never uses hardcoded recipients, prevents accidental duplicate sends within 10 minutes,
    and reports honest SMTP acceptance (not inbox delivery guarantees).
    """
    workspace_id = access.workspace_id
    from app.core.config import settings as _settings
    if not getattr(_settings, "SMTP_ENABLED", True):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Email digest delivery is disabled on this deployment "
                "(outbound SMTP is unavailable on free-tier hosting)."
            ),
        )
    if not is_smtp_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "SMTP is not configured. Set SMTP_HOST, SMTP_PORT, SMTP_USER, "
                "SMTP_PASSWORD, and SMTP_FROM in backend/.env to enable email delivery."
            ),
        )

    # Resolve recipient strictly from explicit request or saved workspace EMAIL integration
    recipient = (payload.recipient_email or "").strip()
    if not recipient:
        email_int = (
            await db.execute(
                select(Integration).where(
                    Integration.workspace_id == workspace_id,
                    Integration.type == "EMAIL",
                    Integration.is_active == 1,
                )
            )
        ).scalars().first()
        if email_int:
            try:
                conf = json.loads(email_int.config_json or "{}")
                recipient = str(conf.get("recipient_email") or "").strip()
            except Exception:
                recipient = ""

    if not recipient or not _EMAIL_RE.match(recipient):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid authorized recipient email must be configured or supplied.",
        )

    ws = (await db.execute(select(Workspace).where(Workspace.id == workspace_id))).scalars().first()
    ws_name = ws.name if ws else f"Workspace {workspace_id}"

    ds_rows = (
        await db.execute(
            select(Dataset)
            .where(Dataset.workspace_id == workspace_id)
            .order_by(Dataset.created_at.desc())
            .limit(10)
        )
    ).scalars().all()
    datasets_data = [
        {
            "filename": d.filename,
            "version": "Cleaned" if d.filename.lower().startswith("healed_") else "Original",
            "row_count": d.row_count or 0,
            "health_score": round(float(d.health_score or 0.0), 1),
        }
        for d in ds_rows
    ]

    ins_rows = (
        await db.execute(
            select(Insight)
            .where(Insight.workspace_id == workspace_id)
            .order_by(Insight.created_at.desc())
            .limit(5)
        )
    ).scalars().all()
    insights_data = [
        {"source_type": i.source_type, "narrative_text": i.narrative_text}
        for i in ins_rows
    ]

    subject, text_body, html_body, content_hash = build_workspace_digest_content(
        workspace_name=ws_name,
        datasets=datasets_data,
        insights=insights_data,
        frequency=payload.frequency or "Manual",
    )

    # Guard against accidental duplicate email sends within 10 minutes
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=10)
    dup = (
        await db.execute(
            select(DigestDeliveryLog.id).where(
                DigestDeliveryLog.workspace_id == workspace_id,
                DigestDeliveryLog.recipient_email == recipient,
                DigestDeliveryLog.content_hash == content_hash,
                DigestDeliveryLog.status == "accepted",
                DigestDeliveryLog.created_at >= cutoff,
            )
        )
    ).scalars().first()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An identical digest was already accepted for this recipient within the last 10 minutes.",
        )

    try:
        await asyncio.to_thread(send_smtp_email, recipient, subject, text_body, html_body)
    except RuntimeError as send_err:
        db.add(
            DigestDeliveryLog(
                workspace_id=workspace_id,
                triggered_by_id=access.user.id,
                recipient_email=recipient,
                frequency=payload.frequency or "Manual",
                status="failed",
                content_hash=content_hash,
                error_summary=str(send_err),
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(send_err),
        )

    log_entry = DigestDeliveryLog(
        workspace_id=workspace_id,
        triggered_by_id=access.user.id,
        recipient_email=recipient,
        frequency=payload.frequency or "Manual",
        status="accepted",
        content_hash=content_hash,
        error_summary=None,
    )
    db.add(log_entry)
    await db.commit()
    await db.refresh(log_entry)

    return {
        "status": "accepted",
        "recipient_email": recipient,
        "delivery_log_id": log_entry.id,
        "datasets_included": len(datasets_data),
        "insights_included": len(insights_data),
        "note": "Message accepted by SMTP server. Inbox delivery is not guaranteed.",
    }


@router.get("/", response_model=List[IntegrationRead])
async def list_integrations(
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Returns workspace integrations with sensitive fields masked."""
    res = await db.execute(select(Integration).where(Integration.workspace_id == access.workspace_id))
    rows = res.scalars().all()
    return [
        IntegrationRead(
            id=r.id,
            workspace_id=r.workspace_id,
            type=r.type,
            config_json=_mask_config(r.config_json),
            is_active=r.is_active,
        )
        for r in rows
    ]


@router.post("/", response_model=IntegrationRead)
async def save_integration(
    payload: IntegrationSaveRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ADMIN_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """Creates or updates a workspace integration with validation and SSRF protection (Admin/Owner only)."""
    int_type = (payload.type or "").strip().upper()
    if int_type not in SUPPORTED_INTEGRATION_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported integration type '{int_type}'. Supported: {', '.join(sorted(SUPPORTED_INTEGRATION_TYPES))}.",
        )
    try:
        config_data = json.loads(payload.config_json)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON configuration.")
    if not isinstance(config_data, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Integration config must be a JSON object.")

    if int_type == "EMAIL":
        rec = str(config_data.get("recipient_email") or "").strip()
        if rec and not _EMAIL_RE.match(rec):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid recipient email address.")
    elif int_type == "SLACK":
        webhook = str(config_data.get("webhook_url") or "").strip()
        if webhook:
            try:
                config_data["webhook_url"] = validate_webhook_url(webhook)
            except ValueError as ssrf_err:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ssrf_err))

    workspace_id = access.workspace_id
    existing = (
        await db.execute(
            select(Integration).where(
                Integration.workspace_id == workspace_id,
                Integration.type == int_type,
            )
        )
    ).scalars().first()

    saved_config_json = json.dumps(config_data)
    if existing:
        existing.config_json = saved_config_json
        existing.is_active = payload.is_active if payload.is_active is not None else 1
        db_int = existing
    else:
        db_int = Integration(
            workspace_id=workspace_id,
            type=int_type,
            config_json=saved_config_json,
            is_active=payload.is_active if payload.is_active is not None else 1,
        )
        db.add(db_int)

    await db.commit()
    await db.refresh(db_int)
    return IntegrationRead(
        id=db_int.id,
        workspace_id=db_int.workspace_id,
        type=db_int.type,
        config_json=_mask_config(db_int.config_json),
        is_active=db_int.is_active,
    )


@router.post("/{integration_id}/toggle", response_model=IntegrationRead)
async def toggle_integration(
    integration_id: int,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ADMIN_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """Enables or disables a workspace integration (Admin/Owner only)."""
    integration = (
        await db.execute(
            select(Integration).where(
                Integration.id == integration_id,
                Integration.workspace_id == access.workspace_id,
            )
        )
    ).scalars().first()
    if not integration:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration configuration not found.")

    integration.is_active = 0 if integration.is_active == 1 else 1
    await db.commit()
    await db.refresh(integration)
    return IntegrationRead(
        id=integration.id,
        workspace_id=integration.workspace_id,
        type=integration.type,
        config_json=_mask_config(integration.config_json),
        is_active=integration.is_active,
    )


@router.post("/{integration_id}/test")
async def test_integration_connection(
    integration_id: int,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ADMIN_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """Runs a genuine connectivity check (SMTP login without sending email; Slack disabled notice)."""
    integration = (
        await db.execute(
            select(Integration).where(
                Integration.id == integration_id,
                Integration.workspace_id == access.workspace_id,
            )
        )
    ).scalars().first()
    if not integration:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Integration configuration not found.")

    if integration.type == "EMAIL":
        return await asyncio.to_thread(test_smtp_connection)
    return {
        "ok": False,
        "state": "unsupported",
        "detail": "Slack outbound alert delivery is not enabled yet. Webhook URLs are validated and stored securely.",
    }
