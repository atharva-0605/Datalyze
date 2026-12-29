import hashlib
import html
import ipaddress
import logging
import smtplib
import socket
import ssl
from email.message import EmailMessage
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

from app.core.config import settings

logger = logging.getLogger("app.services.email_service")


def is_smtp_configured() -> bool:
    """Returns True only when SMTP is enabled and required host/sender settings are genuinely configured."""
    if not getattr(settings, "SMTP_ENABLED", True):
        return False
    host = (settings.SMTP_HOST or "").strip()
    sender = (settings.SMTP_FROM or "").strip()
    if not host or not sender or "@" not in sender:
        return False
    # Treat uncustomized default localhost:1025 placeholder as unconfigured unless sender is explicitly set
    if host == "localhost" and int(settings.SMTP_PORT or 0) == 1025 and not settings.SMTP_USER:
        return False
    return True


def smtp_status_summary() -> Dict[str, Any]:
    """Safe, credential-free SMTP readiness status for UI display."""
    enabled = bool(getattr(settings, "SMTP_ENABLED", True))
    configured = is_smtp_configured()
    if not enabled:
        note = (
            "Email digest delivery is disabled on this deployment "
            "(outbound SMTP ports are restricted on free-tier hosting). "
            "Local development with Gmail SMTP remains supported."
        )
    elif configured:
        note = "SMTP credentials configured. Live acceptance does not guarantee inbox delivery."
    else:
        note = "Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, and SMTP_FROM in backend/.env to enable delivery."
    return {
        "enabled": enabled,
        "configured": configured,
        "host_configured": bool((settings.SMTP_HOST or "").strip()),
        "port": int(settings.SMTP_PORT or 0),
        "auth_configured": bool((settings.SMTP_USER or "").strip() and (settings.SMTP_PASSWORD or "").strip()),
        "sender_configured": bool((settings.SMTP_FROM or "").strip()),
        "note": note,
    }


def validate_webhook_url(raw_url: str) -> str:
    """
    Prevents SSRF by allowing only public HTTPS webhook URLs (rejects localhost,
    loopback, link-local, private RFC1918, and non-HTTPS schemes).
    """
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
        # Hostname — resolve carefully and reject private IPs when resolvable
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
            for info in infos:
                addr = ipaddress.ip_address(info[4][0])
                if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved:
                    raise ValueError("Webhook hostname resolves to a private or internal address.")
        except socket.gaierror:
            # DNS resolution may be unavailable in offline environments; keep scheme/host validation
            pass
    return cleaned


def build_workspace_digest_content(
    workspace_name: str,
    datasets: List[Dict[str, Any]],
    insights: List[Dict[str, Any]],
    frequency: str,
) -> Tuple[str, str, str, str]:
    """
    Builds truthful plain-text and HTML digest bodies exclusively from real workspace data.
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
    ds_items = "".join(
        f"<li><strong>{html.escape(ds['filename'])}</strong> ({html.escape(ds['version'])}) — "
        f"{ds['row_count']} rows, quality {ds['health_score']}/100</li>"
        for ds in datasets[:10]
    ) or "<li>No datasets uploaded yet.</li>"

    ins_items = "".join(
        f"<li><em>[{html.escape(ins['source_type'])}]</em> {html.escape(ins['narrative_text'][:220])}</li>"
        for ins in insights[:5]
    ) or "<li>No recent insights recorded.</li>"

    html_body = (
        f"<html><body style='font-family:Segoe UI,Arial,sans-serif;color:#1e293b;'>"
        f"<h2>Datalyze AI {esc_freq} Digest</h2>"
        f"<p><strong>Workspace:</strong> {esc_ws}</p>"
        f"<h3>Datasets ({len(datasets)})</h3><ul>{ds_items}</ul>"
        f"<h3>Recent Insights ({len(insights)})</h3><ul>{ins_items}</ul>"
        f"<p style='font-size:11px;color:#64748b;'>Generated strictly from actual workspace records.</p>"
        f"</body></html>"
    )
    digest_hash = hashlib.sha256(f"{workspace_name}|{frequency}|{text_body}".encode("utf-8")).hexdigest()
    return subject, text_body, html_body, digest_hash


class SmtpDeliveryError(RuntimeError):
    """Sanitized SMTP failure carrying an explicit connection/auth state."""

    def __init__(self, message: str, state: str = "failed"):
        super().__init__(message)
        self.state = state


def _has_auth_plain(server: smtplib.SMTP) -> bool:
    auth_ext = (server.esmtp_features or {}).get("auth") or ""
    return "PLAIN" in auth_ext.upper().split()


def _authenticate_smtp(server: smtplib.SMTP, user: str, password: str) -> None:
    """
    Authenticates cleanly using AUTH PLAIN first when advertised (avoids Gmail's
    AUTH LOGIN SMTPServerDisconnected quirk and surfaces real 535 responses),
    falling back to standard server.login() otherwise.
    """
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
    """Opens verified TLS/SSL SMTP session (SMTP_SSL on 465, required STARTTLS on 587)."""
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
    """
    Sends email synchronously via configured SMTP server (SSL on 465, STARTTLS on 587).
    Raises SmtpDeliveryError with a sanitized message and state (never leaks credentials).
    """
    if not is_smtp_configured():
        raise SmtpDeliveryError("SMTP is not configured on this server.", state="unconfigured")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_FROM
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
