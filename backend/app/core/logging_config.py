import logging
import os
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

# Redact JWTs, tickets, bearer headers, API keys, and query secrets from all log lines
_SECRET_PATTERNS = [
    (re.compile(r"((?:[?&]|\b)(?:token|ticket|access_token|api_key|password)=)[^&\s'\"]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"), "[REDACTED_JWT]"),
    (re.compile(r"\bgsk_[A-Za-z0-9_\-]{10,}\b"), "[REDACTED_GROQ_KEY]"),
    (re.compile(r"\bsb_secret_[A-Za-z0-9_\-]{10,}\b"), "[REDACTED_SUPABASE_SECRET]"),
    (re.compile(r"\bxkeysib-[A-Za-z0-9_\-]{10,}\b"), "[REDACTED_BREVO_KEY]"),
]


def redact_secrets(text: str) -> str:
    if not text:
        return text
    out = str(text)
    for pattern, repl in _SECRET_PATTERNS:
        out = pattern.sub(repl, out)
    return out


class CredentialRedactionFilter(logging.Filter):
    """Scrubs JWTs, WebSocket tickets, API keys, and passwords from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = redact_secrets(record.msg)
            if record.args:
                if isinstance(record.args, tuple):
                    record.args = tuple(redact_secrets(a) if isinstance(a, str) else a for a in record.args)
                elif isinstance(record.args, dict):
                    record.args = {
                        k: (redact_secrets(v) if isinstance(v, str) else v)
                        for k, v in record.args.items()
                    }
        except Exception:
            pass
        return True


def install_log_redaction_filters() -> None:
    """Attaches credential redaction to uvicorn and root loggers idempotently."""
    redactor = CredentialRedactionFilter()
    for name in ("", "uvicorn", "uvicorn.access", "uvicorn.error", "app", "audit_logger"):
        target = logging.getLogger(name)
        if not any(isinstance(f, CredentialRedactionFilter) for f in target.filters):
            target.addFilter(redactor)
        for handler in target.handlers:
            if not any(isinstance(f, CredentialRedactionFilter) for f in handler.filters):
                handler.addFilter(redactor)


# Define absolute paths
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOG_DIR = os.path.join(BASE_DIR, "storage", "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, "audit.log")

# Setup logger
audit_logger = logging.getLogger("audit_logger")
audit_logger.setLevel(logging.INFO)

if not audit_logger.handlers:
    handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.addFilter(CredentialRedactionFilter())
    audit_logger.addHandler(handler)

install_log_redaction_filters()


def log_audit_event(user_email: str, action: str, workspace_id, status_code: int):
    """Formats and writes a structured, redacted audit log event."""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    safe_action = redact_secrets(action)
    log_string = f"[{timestamp}] | USER: {user_email} | ACTION: {safe_action} | WORKSPACE: {workspace_id} | STATUS: {status_code}"
    audit_logger.info(log_string)
