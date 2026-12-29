import asyncio
import os
import sys
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.core.config import settings
from app.core.database import parse_database_url
from app.models.base import Base

# Import all models to register metadata
from app.models.workspace import Workspace, WorkspaceMembership, WorkspaceInvitation  # noqa: F401
from app.models.user import User  # noqa: F401
from app.models.dataset import Dataset  # noqa: F401
from app.models.widget import Widget  # noqa: F401
from app.models.anomaly import AnomalyExplanation  # noqa: F401
from app.models.chat_session import AnalystChatSession  # noqa: F401
from app.models.canvas import CanvasComment  # noqa: F401
from app.models.report import ExecutiveReport  # noqa: F401
from app.models.monitor import DatasetFingerprint  # noqa: F401
from app.models.schema_mapper import SchemaMapping  # noqa: F401
from app.models.insight import Insight, Report  # noqa: F401
from app.models.integration import Integration  # noqa: F401
from app.models.template import Template  # noqa: F401
from app.models.report_share import ReportShareLink, DigestDeliveryLog  # noqa: F401
from app.models.storage_cleanup import PendingStorageCleanup  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url_and_connect_args() -> tuple[str, dict]:
    raw = config.get_main_option("sqlalchemy.url") or settings.DATABASE_URL
    return parse_database_url(raw, env=settings.ENV)


def run_migrations_offline() -> None:
    url, _ = get_url_and_connect_args()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def _ensure_alembic_version_width(connection: Connection) -> None:
    """Allow revision IDs longer than Alembic's default VARCHAR(32) on PostgreSQL."""
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS alembic_version ("
            "version_num VARCHAR(64) NOT NULL, "
            "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)"
            ")"
        )
        connection.exec_driver_sql(
            "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(64)"
        )


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        _ensure_alembic_version_width(connection)
        context.run_migrations()


async def run_async_migrations() -> None:
    url, connect_args = get_url_and_connect_args()
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = url
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
