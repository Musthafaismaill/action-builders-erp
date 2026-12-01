import logging
import secrets
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("abc_erp.config")

_PLACEHOLDER_MARKERS = ("change-me", "change-in-prod", "replace-with")
_VALID_APP_ENVS = {"development", "testing", "staging", "production"}
_NON_PROD_ENVS = {"development", "testing"}


def _is_weak_or_placeholder_secret(secret: str) -> bool:
    cleaned = secret.strip()
    if len(cleaned) < 32:
        return True
    lowered = cleaned.lower()
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "Action Builders Construction ERP"
    APP_ENV: str = "development"  # development, testing, staging, production
    DATABASE_URL: str = "postgresql+psycopg://abc_erp:abc_erp_password@localhost:5432/action_builders_erp"
    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    DEFAULT_CURRENCY: str = "AED"
    DEFAULT_VAT_PCT: float = 5.0

    # Bootstrap / seeding controls
    INITIAL_ADMIN_EMAIL: str = "admin@actionbuilders.ae"
    INITIAL_ADMIN_PASSWORD: str = "Admin@123"
    INITIAL_ADMIN_NAME: str = "Action Builders Admin"
    SEED_DEMO_DATA: bool = False
    AUTO_CREATE_TABLES: bool = False

    # Governance & security controls
    ALLOW_PM_SELF_APPROVAL: bool = False
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_MB: int = 10
    MAX_JSON_BODY_MB: int = 1
    LOGIN_MAX_ATTEMPTS: int = 5
    LOGIN_WINDOW_MINUTES: int = 5

    # API Rate Limiting (requests per 60s window)
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    RATE_LIMIT_READ_PER_MIN: int = 180
    RATE_LIMIT_WRITE_PER_MIN: int = 60
    RATE_LIMIT_UPLOAD_PER_MIN: int = 20

    # Observability
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"  # json or text
    REQUIRE_IDEMPOTENCY_KEYS: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @model_validator(mode="after")
    def _enforce_security_and_defaults(self) -> "Settings":
        env = self.APP_ENV.strip().lower()
        if env not in _VALID_APP_ENVS:
            raise RuntimeError(
                f"Security error: invalid APP_ENV '{self.APP_ENV}'. Expected one of: development, testing, staging, production."
            )
        self.APP_ENV = env
        if env not in _NON_PROD_ENVS:
            self.validate_production_safety()
        elif not self.JWT_SECRET.strip():
            # Avoid shipping a static known secret in source code; generate per-process dev key.
            self.JWT_SECRET = secrets.token_urlsafe(48)
            logger.warning("JWT_SECRET is unset in %s mode; generated ephemeral process key.", self.APP_ENV)
        elif _is_weak_or_placeholder_secret(self.JWT_SECRET):
            logger.warning("JWT_SECRET in %s mode is weak or uses a placeholder pattern; do not use in production.", self.APP_ENV)
        return self

    def validate_production_safety(self):
        if self.APP_ENV.strip().lower() not in _NON_PROD_ENVS:
            if not self.JWT_SECRET.strip() or _is_weak_or_placeholder_secret(self.JWT_SECRET):
                raise RuntimeError("Security error: JWT_SECRET must be set to a strong non-placeholder secret (32+ chars).")
            if self.INITIAL_ADMIN_PASSWORD == "Admin@123":
                raise RuntimeError("Security error: INITIAL_ADMIN_PASSWORD must be changed from the default value.")


settings = Settings()
