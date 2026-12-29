import warnings
warnings.filterwarnings("ignore", module="weasyprint")
warnings.filterwarnings("ignore", message=".*WeasyPrint.*")
warnings.filterwarnings("ignore", message=".*gobject-2.0-0.*")

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.api.v1.router import api_router
from app.database_init import init_db

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handles startup lifespan events including database table setup."""
    await init_db()
    yield

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan
)

from app.api.v1.websocket import router as ws_router
app.include_router(ws_router, prefix=settings.API_V1_STR)

from fastapi import Request
from fastapi.responses import JSONResponse
from app.core.security import verify_token
from app.core.logging_config import log_audit_event, audit_logger, install_log_redaction_filters
install_log_redaction_filters()

import traceback

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    tb_str = traceback.format_exc()
    audit_logger.error(f"UNHANDLED EXCEPTION on {request.method} {request.url.path}:\n{tb_str}")
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error."}
    )

@app.middleware("http")
async def audit_log_middleware(request: Request, call_next):
    response = await call_next(request)

    path = request.url.path
    prefix = settings.API_V1_STR
    if path.startswith(f"{prefix}/datasets") or path.startswith(f"{prefix}/reports") or path.startswith(f"{prefix}/integrations"):
        # Never log raw public share tokens in audit logs
        safe_path = path
        if "/reports/public/" in path:
            safe_path = f"{prefix}/reports/public/[redacted]"

        auth_header = request.headers.get("Authorization")
        user_email = "unauthenticated"
        if auth_header and auth_header.startswith("Bearer "):
            payload = verify_token(auth_header.split(" ", 1)[1].strip())
            if payload and payload.get("sub"):
                user_email = str(payload["sub"])

        x_workspace_id = request.headers.get("X-Workspace-ID")
        try:
            workspace_id = int(x_workspace_id) if x_workspace_id is not None else "none"
        except ValueError:
            workspace_id = "invalid"

        method = request.method
        action = f"{method.lower()}:{safe_path}"
        if "/upload" in safe_path:
            action = "upload_dataset"
        elif "/nlp-query" in safe_path:
            action = "nlp_query_dataset"
        elif "/heal" in safe_path:
            action = "heal_dataset"
        elif "/ai-summary" in safe_path:
            action = "ai_summary_dataset"
        elif "/records" in safe_path:
            action = "fetch_dataset_records"
        elif "/download-healed" in safe_path:
            action = "download_healed_dataset"
        elif "/reports/public/" in safe_path:
            action = "access_public_share"
        elif "/share" in safe_path:
            action = f"manage_report_share:{method.lower()}"
        elif "/trigger-digest" in safe_path:
            action = "trigger_email_digest"
        elif method == "GET" and safe_path.strip("/") != f"{prefix.strip('/')}/datasets" and safe_path.startswith(f"{prefix}/datasets"):
            action = "fetch_dataset_detail"
        elif method == "GET" and safe_path.startswith(f"{prefix}/datasets"):
            action = "list_datasets"

        try:
            log_audit_event(user_email, action, workspace_id, response.status_code)
        except Exception:
            pass

    return response

# Enable CORS for local frontends or API client testing
origins = [origin.strip() for origin in settings.ALLOWED_ORIGINS.split(",") if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Wire version 1 endpoints
app.include_router(api_router, prefix=settings.API_V1_STR)

@app.get("/", include_in_schema=False)
async def redirect_to_docs():
    """Redirects visitors of root path directly to swagger documentation."""
    return RedirectResponse(url="/docs")
