from fastapi import APIRouter, Depends, status, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
import os

from app.core.database import get_db
from app.core.config import settings
from app.core.ai_engine import cloud_ai_engine

router = APIRouter()

@router.get("")
async def health_check(response: Response, db: AsyncSession = Depends(get_db)):
    """Liveness/readiness probe reporting application, database, storage, and AI service status distinctly."""
    # 1. Test Database
    db_status = "unhealthy"
    db_detail = "Database query failed."
    try:
        await db.execute(text("SELECT 1"))
        db_status = "healthy"
        db_detail = "Database reachable."
    except Exception as e:
        db_detail = f"Database error ({type(e).__name__})."

    # 2. Test Local Disk Write permissions
    storage_status = "unhealthy"
    storage_detail = "Storage write test failed."
    try:
        os.makedirs(settings.STORAGE_DIR, exist_ok=True)
        test_file = os.path.join(settings.STORAGE_DIR, ".health_test")
        with open(test_file, "w") as f:
            f.write("healthcheck")
        os.remove(test_file)
        storage_status = "healthy"
        storage_detail = "Storage writable."
    except Exception as e:
        storage_detail = f"Storage error ({type(e).__name__})."

    # 3. Cached live AI Cloud API check
    ai_check = await cloud_ai_engine.check_health()
    ai_status = ai_check["status"]

    if db_status == "unhealthy" or storage_status == "unhealthy":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        overall_status = "unhealthy"
    elif not ai_check["healthy"]:
        overall_status = "degraded"
    else:
        overall_status = "healthy"

    return {
        "status": overall_status,
        "application": "online",
        "database": db_status,
        "database_detail": db_detail,
        "storage": storage_status,
        "storage_detail": storage_detail,
        "ai_engine": ai_status,
        "ai_detail": ai_check["detail"],
        "ai_checked_at": ai_check["checked_at"],
    }
