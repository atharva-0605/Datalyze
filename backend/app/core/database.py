import logging
import ssl
from typing import Any, AsyncGenerator, Dict, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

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
        url = "postgresql+asyncpg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    elif url.startswith("sqlite://") and not url.startswith("sqlite+aiosqlite://"):
        url = "sqlite+aiosqlite://" + url[len("sqlite://"):]

    allowed_prefixes = ("sqlite+aiosqlite://", "postgresql+asyncpg://")
    if not url.startswith(allowed_prefixes):
        raise RuntimeError(
            "Database initialization failed: Unsupported DATABASE_URL scheme. Expected SQLite (sqlite+aiosqlite://) "
            "or PostgreSQL (postgresql+asyncpg:// / postgresql:// / postgres://)."
        )
    return url


def parse_database_url(raw_url: str, env: str = "development") -> Tuple[str, Dict[str, Any]]:
    """
    Normalizes DATABASE_URL, enforces the production non-SQLite guard, and translates
    PostgreSQL libpq SSL query parameters (sslmode, channel_binding) into asyncpg connect_args.
    """
    normalized = normalize_database_url(raw_url)
    is_prod = (env or "").strip().lower() == "production"

    if normalized.startswith("sqlite+aiosqlite://"):
        if is_prod:
            raise RuntimeError(
                "SQLite is disallowed when ENV=production. Configure a PostgreSQL DATABASE_URL (e.g., Neon)."
            )
        return normalized, {"check_same_thread": False}

    # PostgreSQL (asyncpg): translate libpq sslmode / strip unsupported channel_binding
    parts = urlsplit(normalized)
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    kept_pairs = []
    sslmode = None
    for k, v in query_pairs:
        kl = k.lower()
        if kl == "sslmode":
            sslmode = v.strip().lower()
        elif kl == "channel_binding":
            # asyncpg does not accept libpq's channel_binding URL kwarg
            continue
        else:
            kept_pairs.append((k, v))

    clean_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept_pairs), parts.fragment))
    connect_args: Dict[str, Any] = {}

    if sslmode in ("verify-full", "verify-ca"):
        ctx = ssl.create_default_context()
        ctx.check_hostname = sslmode == "verify-full"
        connect_args["ssl"] = ctx
    elif sslmode == "require" or sslmode == "prefer" or (sslmode is None and is_prod):
        # Preserve TLS encryption with default certificate verification on production/Neon URLs
        connect_args["ssl"] = ssl.create_default_context()
    elif sslmode == "disable":
        if is_prod:
            raise RuntimeError("Insecure sslmode=disable is disallowed when ENV=production.")
        connect_args["ssl"] = False

    return clean_url, connect_args


database_url, connect_args = parse_database_url(settings.DATABASE_URL, env=settings.ENV)

engine_kwargs: Dict[str, Any] = {
    "connect_args": connect_args,
    "pool_pre_ping": True,
    "echo": False,
}
if database_url.startswith("postgresql+asyncpg://"):
    engine_kwargs.update({
        "pool_size": 3,
        "max_overflow": 2,
        "pool_recycle": 300,
        "pool_timeout": 30,
    })

try:
    engine = create_async_engine(database_url, **engine_kwargs)
except Exception as e:
    logger.critical(f"Failed to initialize database engine for configured DATABASE_URL: {type(e).__name__}")
    raise RuntimeError("Database initialization failed. Check DATABASE_URL configuration.") from e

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
