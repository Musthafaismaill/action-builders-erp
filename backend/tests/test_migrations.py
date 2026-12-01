from alembic import command
from alembic.config import Config
from pydantic import ValidationError
import pytest
from sqlalchemy import create_engine, inspect

from app.config import Settings
from app.database import Base
from tests.conftest import BACKEND_ROOT, TEST_ADMIN_PASSWORD, TEST_DB_URL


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


def test_jwt_secret_and_admin_password_fail_closed_in_all_envs(monkeypatch, tmp_path):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("INITIAL_ADMIN_PASSWORD", raising=False)

    strong_jwt = "ValidStrongProductionSecretValueOverThirtyTwoChars123"
    banned_default = "".join(["Admin", "@", "123"])
    placeholder_jwt = "-".join(["replace", "with", "at", "least", "32", "character", "random", "secret"])

    # Missing required secrets must fail even in development
    with pytest.raises((ValidationError, RuntimeError)):
        Settings(APP_ENV="development", _env_file=None)

    for env_name in ("development", "testing", "staging", "production"):
        with pytest.raises(RuntimeError):
            Settings(APP_ENV=env_name, JWT_SECRET="", INITIAL_ADMIN_PASSWORD=TEST_ADMIN_PASSWORD, _env_file=None)
        with pytest.raises(RuntimeError):
            Settings(APP_ENV=env_name, JWT_SECRET=placeholder_jwt, INITIAL_ADMIN_PASSWORD=TEST_ADMIN_PASSWORD, _env_file=None)
        with pytest.raises(RuntimeError):
            Settings(APP_ENV=env_name, JWT_SECRET="too-short", INITIAL_ADMIN_PASSWORD=TEST_ADMIN_PASSWORD, _env_file=None)
        with pytest.raises(RuntimeError):
            Settings(APP_ENV=env_name, JWT_SECRET=strong_jwt, INITIAL_ADMIN_PASSWORD=banned_default, _env_file=None)

    with pytest.raises(RuntimeError):
        Settings(APP_ENV="prod", JWT_SECRET=strong_jwt, INITIAL_ADMIN_PASSWORD=TEST_ADMIN_PASSWORD, _env_file=None)

    dev_cfg = Settings(
        APP_ENV="development",
        JWT_SECRET=strong_jwt,
        INITIAL_ADMIN_PASSWORD=TEST_ADMIN_PASSWORD,
        _env_file=None,
    )
    assert dev_cfg.JWT_SECRET == strong_jwt

    # Secret / weak-default pre-commit scanner blocks banned literals while passing repo
    import subprocess
    import sys

    script_path = BACKEND_ROOT.parent / "scripts" / "check-secrets.py"
    clean_run = subprocess.run([sys.executable, str(script_path)], capture_output=True, text=True)
    assert clean_run.returncode == 0, clean_run.stdout + clean_run.stderr

    bad_file = tmp_path / "leaked_fixture.env"
    bad_file.write_text(f"INITIAL_ADMIN_PASSWORD={banned_default}\n", encoding="utf-8")
    bad_run = subprocess.run([sys.executable, str(script_path), str(bad_file)], capture_output=True, text=True)
    assert bad_run.returncode == 1

    bad_code = tmp_path / "weak_config.py"
    bad_code.write_text(f'PASSWORD = "{banned_default}"\n', encoding="utf-8")
    bad_code_run = subprocess.run([sys.executable, str(script_path), str(bad_code)], capture_output=True, text=True)
    assert bad_code_run.returncode == 1
