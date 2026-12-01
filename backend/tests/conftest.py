import os
from pathlib import Path
import secrets
import shutil
from alembic import command
from alembic.config import Config
import psycopg
import pytest

TEST_DB_NAME = "action_builders_erp_test"
ADMIN_CONN = "postgresql://abc_erp:abc_erp_password@localhost:5432/postgres"
TEST_DB_URL = f"postgresql+psycopg://abc_erp:abc_erp_password@localhost:5432/{TEST_DB_NAME}"
TEST_UPLOAD_DIR = Path("./test_uploads")
BACKEND_ROOT = Path(__file__).resolve().parents[1]

TEST_ADMIN_PASSWORD = os.environ.get("INITIAL_ADMIN_PASSWORD") or f"Test!{secrets.token_urlsafe(18)}9a"

# Must run before importing app.config / app.main
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["APP_ENV"] = "testing"
os.environ.setdefault("JWT_SECRET", secrets.token_urlsafe(48))
os.environ["INITIAL_ADMIN_PASSWORD"] = TEST_ADMIN_PASSWORD
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["AUTO_CREATE_TABLES"] = "false"
os.environ["UPLOAD_DIR"] = str(TEST_UPLOAD_DIR)


@pytest.fixture(scope="session", autouse=True)
def isolated_test_database():
    with psycopg.connect(ADMIN_CONN, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                (TEST_DB_NAME,),
            )
            cur.execute(f"DROP DATABASE IF EXISTS {TEST_DB_NAME}")
            cur.execute(f"CREATE DATABASE {TEST_DB_NAME}")

    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", TEST_DB_URL)
    command.upgrade(alembic_cfg, "head")

    TEST_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    yield
    shutil.rmtree(TEST_UPLOAD_DIR, ignore_errors=True)
