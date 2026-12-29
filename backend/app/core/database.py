import logging
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.core.config import settings

logger = logging.getLogger("app.core.database")


def normalize_database_url(raw_url: str) -> str:
    """
    Normalizes supported SQLite and PostgreSQL URLs to async SQLAlchemy driver dialects.
    Raises RuntimeError if the URL is empty or unsupported.
    """
    url = (raw_url or "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL is not configured. Refusing to start without an explicit database.")

    if url.startswith("postgres://"):
        return "postgresql+asyncpg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+asyncpg://" + url[len("postgresql://"):]
    if url.startswith("sqlite://") and not url.startswith("sqlite+aiosqlite://"):
        return "sqlite+aiosqlite://" + url[len("sqlite://"):]
    return url


database_url = normalize_database_url(settings.DATABASE_URL)
connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}

try:
    engine = create_async_engine(
        database_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        echo=False,
    )
except Exception as e:
    logger.critical(f"Failed to initialize database engine for configured DATABASE_URL: {e}")
    raise RuntimeError(f"Database initialization failed: {e}") from e

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency for obtaining an asynchronous database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
