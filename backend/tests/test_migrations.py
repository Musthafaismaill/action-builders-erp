from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, inspect

from app.config import Settings
from app.database import Base
from tests.conftest import BACKEND_ROOT, TEST_DB_URL


def test_alembic_head_matches_all_models():
    eng = create_engine(TEST_DB_URL, future=True)
    inspector = inspect(eng)
    db_tables = set(inspector.get_table_names(schema="public"))
    expected_tables = set(Base.metadata.tables.keys())
    missing = expected_tables - db_tables
    assert not missing, f"Tables missing after alembic upgrade head: {missing}"
    assert "alembic_version" in db_tables


def test_alembic_downgrade_and_upgrade_roundtrip():
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL)

    eng = create_engine(TEST_DB_URL, future=True)
    command.downgrade(cfg, "-1")
    tables_after_down = set(inspect(eng).get_table_names(schema="public"))
    assert "http_metric_counter" not in tables_after_down

    command.upgrade(cfg, "head")
    tables_after_up = set(inspect(eng).get_table_names(schema="public"))
    assert "http_metric_counter" in tables_after_up
    assert "idempotency_record" in tables_after_up


def test_jwt_secret_fails_closed_in_prod_and_staging():
    with pytest.raises(RuntimeError):
        Settings(APP_ENV="production", JWT_SECRET="", INITIAL_ADMIN_PASSWORD="Strong!Password99")

    with pytest.raises(RuntimeError):
        Settings(
            APP_ENV="staging",
            JWT_SECRET="replace-with-at-least-32-character-random-secret",
            INITIAL_ADMIN_PASSWORD="Strong!Password99",
        )

    with pytest.raises(RuntimeError):
        Settings(APP_ENV="production", JWT_SECRET="too-short", INITIAL_ADMIN_PASSWORD="Strong!Password99")

    with pytest.raises(RuntimeError):
        Settings(
            APP_ENV="production",
            JWT_SECRET="ValidStrongProductionSecretValueOverThirtyTwoChars123",
            INITIAL_ADMIN_PASSWORD="Admin@123",
        )

    dev_cfg = Settings(APP_ENV="development", JWT_SECRET="")
    assert len(dev_cfg.JWT_SECRET) >= 32

    with pytest.raises(RuntimeError):
        Settings(APP_ENV="prod", JWT_SECRET="", INITIAL_ADMIN_PASSWORD="Admin@123")

    with pytest.raises(RuntimeError):
        Settings(APP_ENV="uat", JWT_SECRET="", INITIAL_ADMIN_PASSWORD="Strong!Password99")
