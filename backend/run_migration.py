"""
Retired destructive migration script.

Database schema updates are now managed exclusively via non-destructive Alembic migrations.
Run:
    cd backend
    alembic upgrade head
"""
import sys


def run_db_migration():
    print(
        "ERROR: backend/run_migration.py has been retired because it dropped all tables "
        "and purged storage folders. Use 'alembic upgrade head' from backend/ instead.",
        file=sys.stderr,
    )
    sys.exit(1)


if __name__ == "__main__":
    run_db_migration()
