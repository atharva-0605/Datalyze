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
        "name": "Productivity & Time Tracking (Sample Dataset)",
        "description": "Demo sample dataset (36 sessions) covering study hours, focus scores, completed tasks, velocity index, subjects, modes, and dates.",
        "default_config_json": '{"growthRate": 0.0, "attritionRate": 0.0, "targetSector": "Productivity", "templateKey": "productivity_time", "isSample": true, "sampleRows": 36}'
    },
    "food_delivery.csv": {
        "name": "Operations & Logistics (Sample Dataset)",
        "description": "Demo sample dataset (36 orders) covering delivery transit time, order value, dispatch fees, ratings, regions, categories, statuses, and dates.",
        "default_config_json": '{"growthRate": 0.0, "attritionRate": 0.0, "targetSector": "Logistics", "templateKey": "operations_logistics", "isSample": true, "sampleRows": 36}'
    },
    "security_auditor.csv": {
        "name": "Compliance & Governance (Sample Dataset)",
        "description": "Demo sample dataset (36 audits) covering pass rates, scanning confidence, flagged incidents, response times, zones, check types, statuses, and dates.",
        "default_config_json": '{"growthRate": 0.0, "attritionRate": 0.0, "targetSector": "Compliance", "templateKey": "compliance_audit", "isSample": true, "sampleRows": 36}'
    },
    "retail_sales_demo.csv": {
        "name": "Commercial Sales & Performance (Sample Dataset)",
        "description": "Demo sample dataset (36 invoices) covering revenue, gross income, tax, unit price, quantities, ratings, branches, product lines, customer types, and dates.",
        "default_config_json": '{"growthRate": 0.0, "attritionRate": 0.0, "targetSector": "Commercial Revenue", "templateKey": "commercial_revenue", "isSample": true, "sampleRows": 36}'
    },
    "saas_churn_demo.csv": {
        "name": "SaaS Enterprise Churn (Sample Dataset)",
        "description": "Demo sample dataset illustrating monthly recurring charges, tenure, support tickets, and churn metrics.",
        "default_config_json": '{"growthRate": 0.0, "attritionRate": 0.0, "targetSector": "SaaS Enterprise", "isSample": true}'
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
                result = await conn.execute(text("SELECT id, name, description, sample_csv_path, default_config_json FROM templates;"))
                existing = result.all()

                for file in sorted(os.listdir(templates_dir)):
                    if file.endswith(".csv") and file in TEMPLATES_METADATA:
                        meta = TEMPLATES_METADATA[file]
                        sample_path = f"storage/templates/{file}"

                        matched = next(
                            (row for row in existing if os.path.basename((row[3] or "").replace("\\", "/")) == file),
                            None,
                        )

                        if matched is None:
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
                        elif matched[1] != meta["name"] or matched[2] != meta["description"] or matched[4] != meta["default_config_json"]:
                            # Idempotent non-destructive refresh of catalog metadata only (never modifies cloned datasets)
                            await conn.execute(
                                text(
                                    "UPDATE templates SET name = :name, description = :description, "
                                    "sample_csv_path = :sample_csv_path, default_config_json = :default_config_json "
                                    "WHERE id = :id;"
                                ),
                                {
                                    "id": matched[0],
                                    "name": meta["name"],
                                    "description": meta["description"],
                                    "sample_csv_path": sample_path,
                                    "default_config_json": meta["default_config_json"],
                                }
                            )
                logger.info("Marketplace sample template seeding completed.")
        else:
            logger.warning(f"Templates storage directory not found: {templates_dir}")
    except Exception as e:
        logger.warning(f"Failed to scan or seed marketplace templates: {e}")
