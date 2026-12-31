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
    check_email_send_quotas,
    finalize_email_digest_slot,
    get_active_email_provider,
    is_authorized_recipient,
    is_email_configured,
    reserve_email_digest_slot,
    send_email_digest,
    smtp_status_summary,
    test_email_provider_connection,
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
    db: AsyncSession = Depends(get_db),
):
    """Returns non-secret email provider readiness metadata and current workspace quota usage."""
    summary = smtp_status_summary()
    summary["usage"] = await check_email_send_quotas(db, access.workspace_id, access.user.id)
    return summary


@router.post("/trigger-digest")
async def trigger_digest(
    payload: DigestTriggerRequest,
    access: WorkspaceAccess = Depends(require_workspace_roles(*ADMIN_AND_ABOVE)),
    db: AsyncSession = Depends(get_db),
):
    """
    Authenticated, workspace-scoped manual email digest trigger (Admin/Owner only).
    Supports Brevo HTTPS API (production) and Gmail SMTP (local dev).
    Enforces authorized recipients, persistent daily quotas, and 10-minute duplicate protection.
    """
    workspace_id = access.workspace_id
    provider = get_active_email_provider()
    if provider == "disabled":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Email digest delivery is disabled on this deployment. "
                "Configure EMAIL_PROVIDER=brevo on Render Free or EMAIL_PROVIDER=smtp locally."
            ),
        )
    if not is_email_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Email provider '{provider}' is not fully configured. "
                "Verify API key / credentials and sender address on the server."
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
            detail="A valid recipient email must be configured or supplied.",
        )

    recipient = recipient.lower()

    # Fail-closed open-relay protection: only explicitly allowlisted addresses
    if not await is_authorized_recipient(db, workspace_id, recipient):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "For security, digests can only be sent to addresses explicitly approved in "
                "EMAIL_ALLOWED_RECIPIENTS (account email ownership is not verified on registration)."
            ),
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

    # Atomically reserve a delivery slot (concurrency-safe quotas + 10-minute duplicate guard)
    outcome, detail_scope, log_id = await reserve_email_digest_slot(
        db=db,
        workspace_id=workspace_id,
        user_id=access.user.id,
        recipient_email=recipient,
        frequency=payload.frequency or "Manual",
        content_hash=content_hash,
    )
    if outcome == "quota_exceeded":
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Daily email digest limit reached for this {detail_scope}. Please try again in 24 hours.",
        )
    if outcome == "duplicate":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An identical digest was already accepted or queued for this recipient within the last 10 minutes.",
        )

    try:
        send_meta = await send_email_digest(recipient, subject, text_body, html_body)
    except RuntimeError as send_err:
        if log_id is not None:
            await finalize_email_digest_slot(db, log_id, "failed", str(send_err))
        err_state = getattr(send_err, "state", "failed")
        http_code = (
            status.HTTP_429_TOO_MANY_REQUESTS if err_state == "rate_limited"
            else status.HTTP_502_BAD_GATEWAY
        )
        raise HTTPException(status_code=http_code, detail=str(send_err))
    except Exception:
        if log_id is not None:
            await finalize_email_digest_slot(db, log_id, "failed", "Unexpected email dispatch error.")
        raise

    if log_id is not None:
        await finalize_email_digest_slot(db, log_id, "accepted", None)

    provider_label = "Brevo email API" if send_meta.get("provider") == "brevo" else "SMTP server"
    return {
        "status": "accepted",
        "provider": send_meta.get("provider", provider),
        "message_id": send_meta.get("message_id"),
        "recipient_email": recipient,
        "delivery_log_id": log_id,
        "datasets_included": len(datasets_data),
        "insights_included": len(insights_data),
        "note": f"Request accepted by {provider_label}. Inbox delivery is not guaranteed.",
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
        return await test_email_provider_connection()
    return {
        "ok": False,
        "state": "unsupported",
        "detail": "Slack outbound alert delivery is not enabled yet. Webhook URLs are validated and stored securely.",
    }
