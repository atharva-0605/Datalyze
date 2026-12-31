"""Transactional email provider abstraction supporting Gmail SMTP (local), Brevo HTTPS API (Render Free), and disabled mode.

Security guarantees:
- Never exposes API keys or SMTP passwords in logs, exceptions, or API responses.
- Never treats API acceptance / SMTP acceptance as guaranteed inbox delivery.
- Enforces persistent, concurrency-safe per-user, per-workspace, and global daily quotas via
  `digest_delivery_logs` (atomic `"pending"` slot reservation serialized by an asyncio lock and
  PostgreSQL transaction advisory lock).
- Requires explicitly approved recipients (`EMAIL_ALLOWED_RECIPIENTS`) because public registration
  does not verify email ownership; prevents arbitrary self-registration or unverified workspace
  membership from turning the application into an open email relay.
"""
import asyncio
import hashlib
import html
import ipaddress
import logging
import re
import smtplib
import socket
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings

logger = logging.getLogger("app.services.email_service")

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
BREVO_ACCOUNT_URL = "https://api.brevo.com/v3/account"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_BREVO_KEY_RE = re.compile(r"\bxkeysib-[A-Za-z0-9_\-]{6,}\b")
_EMAIL_QUOTA_LOCK = asyncio.Lock()
_EMAIL_QUOTA_PG_LOCK_KEY = 6210001
_STALE_PENDING_MINUTES = 5


def _redact_email_secret(text: str) -> str:
    out = (text or "").strip()
    brevo_key = (settings.BREVO_API_KEY or "").strip()
    if brevo_key:
        out = out.replace(brevo_key, "[REDACTED]")
    smtp_pw = settings.SMTP_PASSWORD or ""
    if smtp_pw:
        out = out.replace(smtp_pw, "[REDACTED]")
    return _BREVO_KEY_RE.sub("[REDACTED_BREVO_KEY]", out)[:240]


def get_active_email_provider() -> str:
    """Resolves active provider: 'disabled' | 'brevo' | 'smtp'."""
    explicit_enabled = getattr(settings, "EMAIL_ENABLED", None)
    if explicit_enabled is False:
        return "disabled"

    raw = (getattr(settings, "EMAIL_PROVIDER", "smtp") or "smtp").strip().lower()
    if raw == "disabled":
        return "disabled"
    if raw == "brevo":
        return "brevo"
    # Default/legacy 'smtp' honors SMTP_ENABLED for full backward compatibility
    if raw == "smtp":
        if explicit_enabled is None and not getattr(settings, "SMTP_ENABLED", True):
            return "disabled"
        return "smtp"
    return "disabled"


def _effective_sender_address(provider: str) -> str:
    if provider == "brevo":
        return (getattr(settings, "EMAIL_FROM_ADDRESS", "") or getattr(settings, "SMTP_FROM", "") or "").strip()
    return (getattr(settings, "SMTP_FROM", "") or getattr(settings, "EMAIL_FROM_ADDRESS", "") or "").strip()


def _effective_sender_name() -> str:
    return (getattr(settings, "EMAIL_FROM_NAME", "") or "Datalyze AI").strip() or "Datalyze AI"


def is_smtp_configured() -> bool:
    """Returns True only when SMTP is active and required host/sender settings are configured."""
    if not getattr(settings, "SMTP_ENABLED", True):
        return False
    host = (settings.SMTP_HOST or "").strip()
    sender = _effective_sender_address("smtp")
    if not host or not sender or not _EMAIL_RE.match(sender):
        return False
    if host == "localhost" and int(settings.SMTP_PORT or 0) == 1025 and not settings.SMTP_USER:
        return False
    return True


def is_brevo_configured() -> bool:
    """Returns True only when Brevo API key and verified sender address are configured."""
    key = (getattr(settings, "BREVO_API_KEY", "") or "").strip()
    sender = _effective_sender_address("brevo")
    return bool(key and sender and _EMAIL_RE.match(sender))


def is_email_configured() -> bool:
    provider = get_active_email_provider()
    if provider == "brevo":
        return is_brevo_configured()
    if provider == "smtp":
        return is_smtp_configured()
    return False


def get_allowed_recipient_allowlist() -> set[str]:
    raw = (getattr(settings, "EMAIL_ALLOWED_RECIPIENTS", "") or "").strip()
    if not raw:
        return set()
    return {addr.strip().lower() for addr in raw.split(",") if addr.strip() and _EMAIL_RE.match(addr.strip())}


async def _acquire_email_quota_db_lock(db: AsyncSession) -> None:
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _EMAIL_QUOTA_PG_LOCK_KEY})


def _active_delivery_filter(cutoff: datetime, stale_pending_cutoff: datetime):
    from app.models.report_share import DigestDeliveryLog

    return or_(
        (DigestDeliveryLog.status == "accepted") & (DigestDeliveryLog.created_at >= cutoff),
        (DigestDeliveryLog.status == "pending") & (DigestDeliveryLog.created_at >= stale_pending_cutoff),
    )


async def is_authorized_recipient(
    db: AsyncSession,
    workspace_id: int,
    recipient_email: str,
) -> bool:
    """
    Fail-closed open-relay protection.
    Because public registration does not perform email-ownership verification, arbitrary
    self-registered accounts and unverified workspace memberships MUST NOT authorize outbound
    emails. Only addresses explicitly approved in EMAIL_ALLOWED_RECIPIENTS are permitted.
    """
    del db, workspace_id  # retained in signature for future verified-email support
    normalized = (recipient_email or "").strip().lower()
    if not normalized or not _EMAIL_RE.match(normalized):
        return False
    return normalized in get_allowed_recipient_allowlist()


async def check_email_send_quotas(
    db: AsyncSession,
    workspace_id: int,
    user_id: int,
) -> Dict[str, Any]:
    """
    Checks persistent per-user, per-workspace, and global daily email quotas using `digest_delivery_logs`.
    Counts accepted sends in the last 24 hours plus active in-flight `"pending"` reservations so
    free-tier email quotas are protected across restarts and concurrent requests.
    """
    from app.models.report_share import DigestDeliveryLog

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)
    stale_pending_cutoff = now - timedelta(minutes=_STALE_PENDING_MINUTES)
    active_filter = _active_delivery_filter(cutoff, stale_pending_cutoff)
    user_limit = max(1, int(getattr(settings, "EMAIL_LIMIT_USER_PER_DAY", 5)))
    ws_limit = max(1, int(getattr(settings, "EMAIL_LIMIT_WORKSPACE_PER_DAY", 10)))
    global_limit = max(1, int(getattr(settings, "EMAIL_LIMIT_GLOBAL_PER_DAY", 50)))

    user_used = int(
        (
            await db.execute(
                select(func.count(DigestDeliveryLog.id)).where(
                    DigestDeliveryLog.triggered_by_id == user_id,
                    active_filter,
                )
            )
        ).scalar()
        or 0
    )
    ws_used = int(
        (
            await db.execute(
                select(func.count(DigestDeliveryLog.id)).where(
                    DigestDeliveryLog.workspace_id == workspace_id,
                    active_filter,
                )
            )
        ).scalar()
        or 0
    )
    global_used = int(
        (
            await db.execute(
                select(func.count(DigestDeliveryLog.id)).where(active_filter)
            )
        ).scalar()
        or 0
    )

    return {
        "user_used": user_used,
        "user_limit": user_limit,
        "workspace_used": ws_used,
        "workspace_limit": ws_limit,
        "global_used": global_used,
        "global_limit": global_limit,
        "exceeded": (
            "user" if user_used >= user_limit
            else "workspace" if ws_used >= ws_limit
            else "global" if global_used >= global_limit
            else None
        ),
    }


async def reserve_email_digest_slot(
    db: AsyncSession,
    workspace_id: int,
    user_id: int,
    recipient_email: str,
    frequency: str,
    content_hash: str,
) -> Tuple[str, Optional[str], Optional[int]]:
    """
    Atomically checks daily quotas and the 10-minute duplicate-send guard, then inserts a
    `"pending"` `DigestDeliveryLog` row before releasing the lock.

    Returns (outcome, detail, log_id):
      - ("reserved", None, log_id)
      - ("quota_exceeded", "user" | "workspace" | "global", None)
      - ("duplicate", None, None)
    """
    from app.models.report_share import DigestDeliveryLog

    normalized_recipient = (recipient_email or "").strip().lower()
    async with _EMAIL_QUOTA_LOCK:
        await _acquire_email_quota_db_lock(db)

        quota = await check_email_send_quotas(db, workspace_id, user_id)
        if quota["exceeded"] is not None:
            return "quota_exceeded", quota["exceeded"], None

        now = datetime.now(timezone.utc)
        dup_cutoff = now - timedelta(minutes=10)
        stale_pending_cutoff = now - timedelta(minutes=_STALE_PENDING_MINUTES)
        dup = (
            await db.execute(
                select(DigestDeliveryLog.id).where(
                    DigestDeliveryLog.workspace_id == workspace_id,
                    func.lower(DigestDeliveryLog.recipient_email) == normalized_recipient,
                    DigestDeliveryLog.content_hash == content_hash,
                    _active_delivery_filter(dup_cutoff, stale_pending_cutoff),
                ).limit(1)
            )
        ).scalars().first()
        if dup is not None:
            return "duplicate", None, None

        log_entry = DigestDeliveryLog(
            workspace_id=workspace_id,
            triggered_by_id=user_id,
            recipient_email=normalized_recipient,
            frequency=frequency or "Manual",
            status="pending",
            content_hash=content_hash,
            error_summary=None,
        )
        db.add(log_entry)
        await db.commit()
        await db.refresh(log_entry)
        return "reserved", None, log_entry.id


async def finalize_email_digest_slot(
    db: AsyncSession,
    log_id: int,
    status_value: str,
    error_summary: Optional[str] = None,
) -> None:
    """Marks a previously reserved `"pending"` digest log row as `"accepted"` or `"failed"`."""
    from app.models.report_share import DigestDeliveryLog

    row = (
        await db.execute(select(DigestDeliveryLog).where(DigestDeliveryLog.id == log_id))
    ).scalars().first()
    if row is None:
        return
    row.status = status_value
    row.error_summary = _redact_email_secret(error_summary) if error_summary else None
    await db.commit()


def smtp_status_summary() -> Dict[str, Any]:
    """Safe, credential-free email provider status summary for Integrations UI."""
    provider = get_active_email_provider()
    enabled = provider != "disabled"
    configured = is_email_configured()
    sender = _effective_sender_address(provider)
    sender_ok = bool(sender and _EMAIL_RE.match(sender))

    if not enabled:
        note = (
            "Email digest delivery is disabled on this deployment. "
            "Configure EMAIL_PROVIDER=brevo (HTTPS) on Render Free or EMAIL_PROVIDER=smtp locally."
        )
    elif provider == "brevo":
        if configured:
            allowlist_count = len(get_allowed_recipient_allowlist())
            if allowlist_count == 0:
                note = (
                    "Brevo HTTPS API is configured, but EMAIL_ALLOWED_RECIPIENTS is empty. "
                    "Add approved recipient email addresses in server settings to enable sending."
                )
            else:
                note = (
                    "Brevo HTTPS API is configured. Because account email verification is not enabled, "
                    "digests can only be sent to addresses approved in EMAIL_ALLOWED_RECIPIENTS. "
                    "API acceptance does not guarantee inbox delivery."
                )
        else:
            note = (
                "Brevo is selected, but BREVO_API_KEY and/or a valid verified EMAIL_FROM_ADDRESS "
                "are missing."
            )
    else:
        if configured:
            allowlist_count = len(get_allowed_recipient_allowlist())
            if allowlist_count == 0:
                note = (
                    "SMTP credentials configured, but EMAIL_ALLOWED_RECIPIENTS is empty. "
                    "Add approved recipient email addresses in backend/.env to authorize sending."
                )
            else:
                note = (
                    "SMTP credentials configured. Digests are restricted to EMAIL_ALLOWED_RECIPIENTS. "
                    "Live acceptance does not guarantee inbox delivery."
                )
        else:
            note = (
                "Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, and SMTP_FROM "
                "in backend/.env to enable local SMTP delivery."
            )

    return {
        "enabled": enabled,
        "provider": provider,
        "configured": configured,
        "host_configured": provider == "brevo" or bool((settings.SMTP_HOST or "").strip()),
        "port": 443 if provider == "brevo" else int(settings.SMTP_PORT or 0),
        "auth_configured": (
            bool((getattr(settings, "BREVO_API_KEY", "") or "").strip())
            if provider == "brevo"
            else bool((settings.SMTP_USER or "").strip() and (settings.SMTP_PASSWORD or "").strip())
        ),
        "sender_configured": sender_ok,
        "sender_name": _effective_sender_name(),
        "recipient_policy": "allowlist_only",
        "allowlist_configured": len(get_allowed_recipient_allowlist()) > 0,
        "allowlist_count": len(get_allowed_recipient_allowlist()),
        "quotas": {
            "user_per_day": max(1, int(getattr(settings, "EMAIL_LIMIT_USER_PER_DAY", 5))),
            "workspace_per_day": max(1, int(getattr(settings, "EMAIL_LIMIT_WORKSPACE_PER_DAY", 10))),
            "global_per_day": max(1, int(getattr(settings, "EMAIL_LIMIT_GLOBAL_PER_DAY", 50))),
        },
        "note": note,
    }


def validate_webhook_url(raw_url: str) -> str:
    """Prevents SSRF by allowing only public HTTPS webhook URLs."""
    cleaned = (raw_url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Webhook URL must use HTTPS and include a valid public hostname.")
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise ValueError("Webhook URL must not target local or internal hosts.")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            raise ValueError("Webhook URL must not target private or reserved IP ranges.")
    except ValueError as ip_err:
        if "must not target" in str(ip_err):
            raise
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
            for info in infos:
                addr = ipaddress.ip_address(info[4][0])
                if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved:
                    raise ValueError("Webhook hostname resolves to a private or internal address.")
        except socket.gaierror:
            pass
    return cleaned


def build_workspace_digest_content(
    workspace_name: str,
    datasets: List[Dict[str, Any]],
    insights: List[Dict[str, Any]],
    frequency: str,
) -> Tuple[str, str, str, str]:
    """
    Builds truthful plain-text and Datalyze-branded HTML digest bodies exclusively from real workspace data.
    Returns (subject, text_body, html_body, content_hash).
    """
    subject = f"Datalyze AI {frequency} Digest — {workspace_name}"
    text_lines = [
        f"Datalyze AI {frequency} Workspace Digest",
        f"Workspace: {workspace_name}",
        f"Datasets tracked: {len(datasets)}",
        f"Recent insights recorded: {len(insights)}",
        "",
    ]
    if datasets:
        text_lines.append("Datasets:")
        for ds in datasets[:10]:
            text_lines.append(
                f"  - {ds['filename']} ({ds['version']}): {ds['row_count']} rows, quality {ds['health_score']}/100"
            )
    else:
        text_lines.append("No datasets have been uploaded to this workspace yet.")

    if insights:
        text_lines.append("")
        text_lines.append("Recent Verified Insights:")
        for ins in insights[:5]:
            text_lines.append(f"  - [{ins['source_type']}] {ins['narrative_text'][:220]}")

    text_body = "\n".join(text_lines)

    esc_ws = html.escape(workspace_name)
    esc_freq = html.escape(frequency)
    ds_rows_html = "".join(
        f"<tr>"
        f"<td style='padding:8px 10px;border-bottom:1px solid #E2E8F0;color:#0F172A;font-size:13px;'><strong>{html.escape(ds['filename'])}</strong></td>"
        f"<td style='padding:8px 10px;border-bottom:1px solid #E2E8F0;color:#64748B;font-size:12px;'>{html.escape(ds['version'])}</td>"
        f"<td style='padding:8px 10px;border-bottom:1px solid #E2E8F0;color:#0F172A;font-size:13px;text-align:right;'>{ds['row_count']}</td>"
        f"<td style='padding:8px 10px;border-bottom:1px solid #E2E8F0;color:#059669;font-size:13px;font-weight:600;text-align:right;'>{ds['health_score']}/100</td>"
        f"</tr>"
        for ds in datasets[:10]
    ) or (
        "<tr><td colspan='4' style='padding:12px;color:#64748B;font-size:13px;text-align:center;'>"
        "No datasets have been uploaded to this workspace yet.</td></tr>"
    )

    ins_items_html = "".join(
        f"<div style='padding:10px 12px;margin-bottom:8px;background:#F8FAFC;border:1px solid #E2E8F0;border-left:3px solid #0D9488;border-radius:6px;'>"
        f"<div style='font-size:11px;font-weight:600;color:#0D9488;text-transform:uppercase;margin-bottom:4px;'>{html.escape(ins['source_type'])}</div>"
        f"<div style='font-size:13px;color:#0F172A;line-height:1.45;'>{html.escape(ins['narrative_text'][:260])}</div>"
        f"</div>"
        for ins in insights[:5]
    ) or "<p style='font-size:13px;color:#64748B;'>No recent insights recorded.</p>"

    html_body = f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:24px;background:#F8FAFC;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#0F172A;">
  <div style="max-width:620px;margin:0 auto;background:#FFFFFF;border:1px solid #E2E8F0;border-radius:12px;overflow:hidden;">
    <div style="background:linear-gradient(135deg,#059669,#0D9488);padding:20px 24px;color:#FFFFFF;">
      <div style="font-size:11px;letter-spacing:0.08em;text-transform:uppercase;opacity:0.9;">Datalyze AI · {esc_freq} Summary</div>
      <h1 style="margin:6px 0 0;font-size:20px;font-weight:700;">{esc_ws}</h1>
    </div>
    <div style="padding:20px 24px;">
      <table style="width:100%;border-collapse:collapse;margin-bottom:20px;">
        <tr>
          <td style="width:50%;padding:12px;background:#ECFDF5;border:1px solid #A7F3D0;border-radius:8px;">
            <div style="font-size:11px;color:#065F46;font-weight:600;">Datasets Tracked</div>
            <div style="font-size:22px;color:#047857;font-weight:700;margin-top:2px;">{len(datasets)}</div>
          </td>
          <td style="width:12px;"></td>
          <td style="width:50%;padding:12px;background:#F8FAFC;border:1px solid #E2E8F0;border-radius:8px;">
            <div style="font-size:11px;color:#64748B;font-weight:600;">Recent Insights</div>
            <div style="font-size:22px;color:#0F172A;font-weight:700;margin-top:2px;">{len(insights)}</div>
          </td>
        </tr>
      </table>
      <h2 style="font-size:14px;font-weight:700;color:#0F172A;margin:0 0 8px;">Workspace Datasets</h2>
      <table style="width:100%;border-collapse:collapse;margin-bottom:20px;">
        <thead>
          <tr style="background:#F8FAFC;">
            <th style="padding:8px 10px;text-align:left;font-size:11px;color:#64748B;border-bottom:1px solid #E2E8F0;">Dataset</th>
            <th style="padding:8px 10px;text-align:left;font-size:11px;color:#64748B;border-bottom:1px solid #E2E8F0;">Version</th>
            <th style="padding:8px 10px;text-align:right;font-size:11px;color:#64748B;border-bottom:1px solid #E2E8F0;">Rows</th>
            <th style="padding:8px 10px;text-align:right;font-size:11px;color:#64748B;border-bottom:1px solid #E2E8F0;">Quality</th>
          </tr>
        </thead>
        <tbody>{ds_rows_html}</tbody>
      </table>
      <h2 style="font-size:14px;font-weight:700;color:#0F172A;margin:0 0 8px;">Recent Insights</h2>
      {ins_items_html}
    </div>
    <div style="padding:14px 24px;background:#F8FAFC;border-top:1px solid #E2E8F0;font-size:11px;color:#64748B;">
      Generated strictly from actual workspace records in Datalyze AI. API or mail-server acceptance does not guarantee inbox delivery.
    </div>
  </div>
</body>
</html>"""
    digest_hash = hashlib.sha256(f"{workspace_name}|{frequency}|{text_body}".encode("utf-8")).hexdigest()
    return subject, text_body, html_body, digest_hash


class SmtpDeliveryError(RuntimeError):
    """Sanitized email delivery failure carrying an explicit connection/auth state."""

    def __init__(self, message: str, state: str = "failed"):
        super().__init__(message)
        self.state = state


def _has_auth_plain(server: smtplib.SMTP) -> bool:
    auth_ext = (server.esmtp_features or {}).get("auth") or ""
    return "PLAIN" in auth_ext.upper().split()


def _authenticate_smtp(server: smtplib.SMTP, user: str, password: str) -> None:
    if not (user and password):
        return
    if _has_auth_plain(server):
        server.auth(
            "PLAIN",
            lambda _challenge=None: f"\0{user}\0{password}",
            initial_response_ok=True,
        )
    else:
        server.login(user, password)


def _open_and_authenticate_smtp(
    host: str,
    port: int,
    user: str,
    password: str,
    timeout: int,
    context: ssl.SSLContext,
):
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
        try:
            server.ehlo()
            _authenticate_smtp(server, user, password)
            return server
        except Exception:
            try:
                server.close()
            except Exception:
                pass
            raise
    else:
        server = smtplib.SMTP(host, port, timeout=timeout)
        try:
            server.ehlo()
            if server.has_extn("starttls"):
                server.starttls(context=context)
                server.ehlo()
            elif port == 587:
                raise SmtpDeliveryError(
                    "SMTP server on port 587 did not advertise STARTTLS; refusing unencrypted authentication.",
                    state="failed",
                )
            _authenticate_smtp(server, user, password)
            return server
        except Exception:
            try:
                server.close()
            except Exception:
                pass
            raise


def send_smtp_email(recipient_email: str, subject: str, text_body: str, html_body: str) -> None:
    """Sends email synchronously via configured SMTP server (SSL on 465, STARTTLS on 587)."""
    if not is_smtp_configured():
        raise SmtpDeliveryError("SMTP is not configured on this server.", state="unconfigured")

    msg = EmailMessage()
    msg["Subject"] = subject
    sender = _effective_sender_address("smtp")
    msg["From"] = f"{_effective_sender_name()} <{sender}>" if _effective_sender_name() else sender
    msg["To"] = recipient_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    host = settings.SMTP_HOST.strip()
    port = int(settings.SMTP_PORT)
    user = (settings.SMTP_USER or "").strip()
    password = settings.SMTP_PASSWORD or ""
    context = ssl.create_default_context()

    try:
        server = _open_and_authenticate_smtp(host, port, user, password, timeout=15, context=context)
        try:
            server.send_message(msg)
        finally:
            try:
                server.quit()
            except Exception:
                server.close()
    except SmtpDeliveryError:
        raise
    except smtplib.SMTPAuthenticationError as e:
        raise SmtpDeliveryError(
            "SMTP authentication failed (535). Verify SMTP_USER and that SMTP_PASSWORD is an active App Password.",
            state="auth_failed",
        ) from e
    except (smtplib.SMTPServerDisconnected, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
        raise SmtpDeliveryError(
            f"SMTP connection disconnected ({type(e).__name__}).",
            state="disconnected",
        ) from e
    except Exception as e:
        raise SmtpDeliveryError(
            f"SMTP delivery failed ({type(e).__name__}).",
            state="failed",
        ) from e


def test_smtp_connection() -> Dict[str, Any]:
    """Tests SMTP TCP/TLS connectivity and login without sending any email."""
    if not is_smtp_configured():
        return {"ok": False, "state": "unconfigured", "detail": "SMTP is not configured."}
    host = settings.SMTP_HOST.strip()
    port = int(settings.SMTP_PORT)
    user = (settings.SMTP_USER or "").strip()
    password = settings.SMTP_PASSWORD or ""
    context = ssl.create_default_context()
    try:
        server = _open_and_authenticate_smtp(host, port, user, password, timeout=10, context=context)
        try:
            server.noop()
        finally:
            try:
                server.quit()
            except Exception:
                server.close()
        return {
            "ok": True,
            "state": "authenticated",
            "detail": f"SMTP connection and authentication succeeded ({host}:{port}).",
        }
    except SmtpDeliveryError as e:
        return {"ok": False, "state": e.state, "detail": str(e)}
    except smtplib.SMTPAuthenticationError as e:
        hint = " (535)" if getattr(e, "smtp_code", None) == 535 else ""
        return {
            "ok": False,
            "state": "auth_failed",
            "detail": (
                f"SMTP authentication failed{hint}. Verify SMTP_USER matches your account "
                "and SMTP_PASSWORD is an active 16-character App Password."
            ),
        }
    except (smtplib.SMTPServerDisconnected, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
        return {
            "ok": False,
            "state": "disconnected",
            "detail": f"SMTP server disconnected ({type(e).__name__}).",
        }
    except Exception as e:
        return {
            "ok": False,
            "state": "failed",
            "detail": f"SMTP connection failed ({type(e).__name__}).",
        }


async def send_brevo_email(recipient_email: str, subject: str, text_body: str, html_body: str) -> Dict[str, Any]:
    """Sends a transactional email via Brevo HTTPS API v3 using lowercase `api-key` header."""
    if not is_brevo_configured():
        raise SmtpDeliveryError(
            "Brevo email provider is not fully configured (requires BREVO_API_KEY and EMAIL_FROM_ADDRESS).",
            state="unconfigured",
        )

    payload = {
        "sender": {
            "name": _effective_sender_name(),
            "email": _effective_sender_address("brevo"),
        },
        "to": [{"email": recipient_email}],
        "subject": subject,
        "textContent": text_body,
        "htmlContent": html_body,
    }
    headers = {
        "accept": "application/json",
        "content-type": "application/json",
        "api-key": settings.BREVO_API_KEY.strip(),
    }

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=8.0, read=15.0, write=10.0, pool=8.0)) as client:
            resp = await client.post(BREVO_API_URL, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise SmtpDeliveryError("Brevo email API timed out. Please retry shortly.", state="disconnected") from exc
    except httpx.HTTPError as exc:
        raise SmtpDeliveryError(f"Brevo email API unreachable ({type(exc).__name__}).", state="disconnected") from exc

    if resp.status_code in (200, 201, 202):
        msg_id = None
        try:
            msg_id = (resp.json() or {}).get("messageId")
        except Exception:
            pass
        return {"provider": "brevo", "message_id": msg_id}

    detail = _redact_email_secret(resp.text)
    if resp.status_code in (401, 403):
        raise SmtpDeliveryError(
            "Brevo authentication failed. Verify BREVO_API_KEY is a valid v3 API key (not an SMTP key).",
            state="auth_failed",
        )
    if resp.status_code == 429:
        raise SmtpDeliveryError(
            "Brevo daily or rate quota reached. Try again later.",
            state="rate_limited",
        )
    raise SmtpDeliveryError(
        f"Brevo rejected the email request (HTTP {resp.status_code}): {detail or 'check verified sender configuration.'}",
        state="failed",
    )


async def test_brevo_connection() -> Dict[str, Any]:
    """Tests Brevo API key authentication without sending any email."""
    if not is_brevo_configured():
        return {
            "ok": False,
            "state": "unconfigured",
            "detail": "Brevo is not configured. Set BREVO_API_KEY and a verified EMAIL_FROM_ADDRESS.",
        }
    headers = {
        "accept": "application/json",
        "api-key": settings.BREVO_API_KEY.strip(),
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=6.0, read=10.0, write=6.0, pool=6.0)) as client:
            resp = await client.get(BREVO_ACCOUNT_URL, headers=headers)
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "state": "disconnected",
            "detail": f"Could not reach Brevo API ({type(exc).__name__}).",
        }

    if resp.status_code == 200:
        return {
            "ok": True,
            "state": "authenticated",
            "detail": "Brevo HTTPS API key verified. Ensure EMAIL_FROM_ADDRESS is verified in your Brevo dashboard.",
        }
    if resp.status_code in (401, 403):
        return {
            "ok": False,
            "state": "auth_failed",
            "detail": "Brevo API authentication failed. Confirm BREVO_API_KEY is a valid v3 API key.",
        }
    return {
        "ok": False,
        "state": "failed",
        "detail": f"Brevo API check returned HTTP {resp.status_code}.",
    }


async def send_email_digest(
    recipient_email: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> Dict[str, Any]:
    """Dispatches a digest through the configured email provider (Brevo HTTPS or local SMTP)."""
    provider = get_active_email_provider()
    if provider == "disabled":
        raise SmtpDeliveryError(
            "Email digest delivery is disabled on this deployment.",
            state="disabled",
        )
    if provider == "brevo":
        return await send_brevo_email(recipient_email, subject, text_body, html_body)
    await asyncio.to_thread(send_smtp_email, recipient_email, subject, text_body, html_body)
    return {"provider": "smtp", "message_id": None}


async def test_email_provider_connection() -> Dict[str, Any]:
    provider = get_active_email_provider()
    if provider == "disabled":
        return {
            "ok": False,
            "state": "disabled",
            "detail": "Email delivery is disabled on this deployment.",
        }
    if provider == "brevo":
        return await test_brevo_connection()
    return await asyncio.to_thread(test_smtp_connection)
