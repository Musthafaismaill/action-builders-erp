import hashlib
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_MARKERS = ("change" + "-me", "change" + "-in-prod", "replace" + "-with", "replace" + "with")
_VALID_APP_ENVS = {"development", "testing", "staging", "production"}
_FORBIDDEN_PASSWORD_SHA256 = frozenset(
    {
        "7676aaafb027c825bd9abab78b234070e702752f625b752e55e55b48e607e358",
        "5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8",
        "ef92b778bafe771e89245b89ecbc08a44a4e166c06659911881f383d4473e94f",
        "240be518fabd2724ddb6f04eeb1da5967448d7e831c08c8fa822809f74c720a9",
        "057ba03d6c44104863dc7361fe4578965d1887360f90a0895882e58a6248fc86",
        "e2186dbdb1bb4193608605e84f33208765b5693b55edd4f730a719a100eeea6f",
        "ef797c8118f02dfb649607dd5d3f8c7623048c9c063d532cc95c5ed7a898a64f",
        "daaad6e5604e8e17bd9f108d91e26afe6281dac8fda0091040a7a6d7bd9b43b5",
        "1c8bfe8f801d79745c4631d09fff36c82aa37fc4cce4fc946683d7b336b63032",
        "a68349561396ec264a350847024a4521d00beaa3358660c2709a80f31c7acdd0",
    }
)


def _is_weak_or_placeholder_secret(secret: str) -> bool:
    cleaned = secret.strip()
    if len(cleaned) < 32 or len(set(cleaned)) < 8:
        return True
    lowered = cleaned.lower()
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


def _is_weak_or_default_admin_password(password: str) -> bool:
    cleaned = password.strip()
    if len(cleaned) < 10:
        return True
    lowered = cleaned.lower()
    if any(marker in lowered for marker in _PLACEHOLDER_MARKERS):
        return True
    if hashlib.sha256(lowered.encode("utf-8")).hexdigest() in _FORBIDDEN_PASSWORD_SHA256:
        return True
    classes = sum(
        [
            any(c.isupper() for c in cleaned),
            any(c.islower() for c in cleaned),
            any(c.isdigit() for c in cleaned),
            any(not c.isalnum() for c in cleaned),
        ]
    )
    return classes < 3


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "Action Builders Construction ERP"
    APP_ENV: str = "development"  # development, testing, staging, production
    DATABASE_URL: str = "postgresql+psycopg://abc_erp:abc_erp_password@localhost:5432/action_builders_erp"
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    DEFAULT_CURRENCY: str = "AED"
    DEFAULT_VAT_PCT: float = 5.0

    # Bootstrap / seeding controls
    INITIAL_ADMIN_EMAIL: str = "admin@actionbuilders.ae"
    INITIAL_ADMIN_PASSWORD: str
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
        self.validate_production_safety()
        return self

    def validate_production_safety(self) -> None:
        if not self.JWT_SECRET.strip() or _is_weak_or_placeholder_secret(self.JWT_SECRET):
            raise RuntimeError(
                "Security error: JWT_SECRET is required and must be a strong non-placeholder secret (32+ chars)."
            )
        if not self.INITIAL_ADMIN_PASSWORD.strip() or _is_weak_or_default_admin_password(self.INITIAL_ADMIN_PASSWORD):
            raise RuntimeError(
                "Security error: INITIAL_ADMIN_PASSWORD is required and must be a strong non-default password (10+ chars, mixed classes)."
            )


settings = Settings()
