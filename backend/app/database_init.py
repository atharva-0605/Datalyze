import logging
import os
from sqlalchemy import text
from app.core.database import engine
from app.models.base import Base
from app.models.template import Template

# Import models to ensure they are registered on the Base metadata
from app.models.workspace import Workspace, WorkspaceMembership, WorkspaceInvitation
from app.models.user import User
from app.models.dataset import Dataset
from app.models.widget import Widget
from app.models.anomaly import AnomalyExplanation
from app.models.chat_session import AnalystChatSession
from app.models.canvas import CanvasComment
from app.models.report import ExecutiveReport
from app.models.monitor import DatasetFingerprint
from app.models.schema_mapper import SchemaMapping
from app.models.insight import Insight, Report
from app.models.integration import Integration
from app.models.report_share import ReportShareLink, DigestDeliveryLog
from app.models.storage_cleanup import PendingStorageCleanup

logger = logging.getLogger("app.database_init")

TEMPLATES_METADATA = {
    "student_productivity.csv": {
        "name": "Student Productivity (Sample Dataset)",
        "description": "Demo sample dataset illustrating student milestone time allocation, productivity metrics, and focus velocity streaks.",
        "default_config_json": '{"growthRate": 0.15, "attritionRate": 0.05, "targetSector": "Productivity", "isSample": true}'
    },
    "food_delivery.csv": {
        "name": "Food Delivery Operations (Sample Dataset)",
        "description": "Demo sample dataset illustrating fulfillment bottlenecks and regional delivery volume trends.",
        "default_config_json": '{"growthRate": 0.10, "attritionRate": 0.03, "targetSector": "Logistics", "isSample": true}'
    },
    "security_auditor.csv": {
        "name": "Security Auditor Compliance (Sample Dataset)",
        "description": "Demo sample dataset illustrating risk validation pass rates and compliance audit discrepancies.",
        "default_config_json": '{"growthRate": 0.18, "attritionRate": 0.12, "targetSector": "Compliance", "isSample": true}'
    },
    "retail_sales_demo.csv": {
        "name": "Retail Sales (Sample Dataset)",
        "description": "Demo sample dataset illustrating regional retail revenue, margin, and transaction streams.",
        "default_config_json": '{"growthRate": 0.22, "attritionRate": 0.07, "targetSector": "Commercial Revenue", "isSample": true}'
    },
    "saas_churn_demo.csv": {
        "name": "SaaS Enterprise Churn (Sample Dataset)",
        "description": "Demo sample dataset illustrating monthly recurring charges, tenure, support tickets, and churn metrics.",
        "default_config_json": '{"growthRate": 0.25, "attritionRate": 0.08, "targetSector": "SaaS Enterprise", "isSample": true}'
    }
}

async def init_db() -> None:
    """Non-destructively creates missing database tables and seeds missing marketplace sample templates."""
    logger.info("Initializing database tables (non-destructive)...")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        from app.migrations.v001_workspace_membership import run_v001_migration
        from app.migrations.v002_persistence import run_v002_migration
        await run_v001_migration(engine)
        await run_v002_migration(engine)
        logger.info("Database tables and migrations initialized successfully.")
    except Exception as e:
        logger.error(f"Error initializing database tables: {e}")
        raise

    # Ensure storage directories exist without deleting any existing user files
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    templates_dir = os.path.join(base_dir, "storage", "templates")
    for subdir in ("uploads", "workspaces", "exports", "emails", "logs"):
        os.makedirs(os.path.join(base_dir, "storage", subdir), exist_ok=True)

    logger.info("Scanning and seeding missing marketplace sample templates from disk...")
    try:
        if os.path.exists(templates_dir):
            async with engine.begin() as conn:
                result = await conn.execute(text("SELECT name, sample_csv_path FROM templates;"))
                existing = {(row[0], row[1]) for row in result.all()}

                for file in sorted(os.listdir(templates_dir)):
                    if file.endswith(".csv") and file in TEMPLATES_METADATA:
                        meta = TEMPLATES_METADATA[file]
                        sample_path = f"storage/templates/{file}"

                        exists_in_db = any(
                            name == meta["name"] or os.path.basename(path.replace("\\", "/")) == file
                            for name, path in existing
                        )

                        if not exists_in_db:
                            logger.info(f"Seeding sample template: {meta['name']} from {file}...")
                            await conn.execute(
                                text(
                                    "INSERT INTO templates (name, description, sample_csv_path, default_config_json) "
                                    "VALUES (:name, :description, :sample_csv_path, :default_config_json);"
                                ),
                                {
                                    "name": meta["name"],
                                    "description": meta["description"],
                                    "sample_csv_path": sample_path,
                                    "default_config_json": meta["default_config_json"]
                                }
                            )
                logger.info("Marketplace sample template seeding completed.")
        else:
            logger.warning(f"Templates storage directory not found: {templates_dir}")
    except Exception as e:
        logger.warning(f"Failed to scan or seed marketplace templates: {e}")
