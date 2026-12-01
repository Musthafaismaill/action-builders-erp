from dataclasses import dataclass
from datetime import datetime, timedelta
import random
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    reset_epoch: int
    retry_after: int
    tier: str


def consume_rate_limit_slot(bucket_key: str, tier: str, limit: int, window_seconds: int) -> RateLimitResult:
    """Atomically increment a PostgreSQL sliding-window counter safe across workers."""
    now = datetime.utcnow()
    cutoff = now - timedelta(seconds=window_seconds)
    db: Session = SessionLocal()
    try:
        row = db.execute(
            text(
                """
                INSERT INTO api_rate_limit (bucket_key, request_count, window_started_at)
                VALUES (:bucket_key, 1, :now)
                ON CONFLICT (bucket_key) DO UPDATE SET
                    request_count = CASE
                        WHEN api_rate_limit.window_started_at <= :cutoff THEN 1
                        ELSE api_rate_limit.request_count + 1
                    END,
                    window_started_at = CASE
                        WHEN api_rate_limit.window_started_at <= :cutoff THEN :now
                        ELSE api_rate_limit.window_started_at
                    END
                RETURNING request_count, window_started_at
                """
            ),
            {"bucket_key": bucket_key[:255], "now": now, "cutoff": cutoff},
        ).one()

        if random.random() < 0.01:
            prune_cutoff = now - timedelta(seconds=max(window_seconds * 10, 600))
            db.execute(
                text("DELETE FROM api_rate_limit WHERE window_started_at < :prune_cutoff"),
                {"prune_cutoff": prune_cutoff},
            )
        db.commit()

        count = int(row.request_count)
        started_at = row.window_started_at
        reset_dt = started_at + timedelta(seconds=window_seconds)
        remaining = max(0, limit - count)
        retry_after = max(1, int((reset_dt - now).total_seconds()))
        return RateLimitResult(
            allowed=count <= limit,
            limit=limit,
            remaining=remaining,
            reset_epoch=int(reset_dt.timestamp()),
            retry_after=retry_after,
            tier=tier,
        )
    finally:
        db.close()


_EXEMPT_RATE_LIMIT_PATHS = frozenset(
    {
        "/health",
        "/health/ready",
        "/api/health",
        "/api/health/ready",
        "/api/v1/health",
        "/api/v1/health/ready",
        "/metrics",
        "/docs",
        "/docs/oauth2-redirect",
        "/api/v1/docs",
        "/api/v1/docs/oauth2-redirect",
        "/redoc",
        "/api/v1/redoc",
        "/openapi.json",
        "/api/v1/openapi.json",
    }
)


def resolve_tier_and_limit(method: str, path: str) -> tuple[str, int] | None:
    if method == "OPTIONS":
        return None
    normalized = path.rstrip("/") or "/"
    if normalized in _EXEMPT_RATE_LIMIT_PATHS:
        return None
    if normalized in {"/api/files/upload", "/api/v1/files/upload"} and method == "POST":
        return "upload", settings.RATE_LIMIT_UPLOAD_PER_MIN
    if method in {"POST", "PUT", "PATCH", "DELETE"}:
        return "write", settings.RATE_LIMIT_WRITE_PER_MIN
    return "read", settings.RATE_LIMIT_READ_PER_MIN
