from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import re
import threading
import time
import uuid

import anyio
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings
from app.database import SessionLocal
from app.models.core import HttpMetricCounter

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
user_id_ctx: ContextVar[int | None] = ContextVar("user_id", default=None)
_user_id_holder_ctx: ContextVar[list[int | None] | None] = ContextVar("user_id_holder", default=None)

_VALID_REQ_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_UUID_OR_HEX_RE = re.compile(r"^(?:[0-9a-fA-F]{8}-[0-9a-fA-F-]{4,}|[0-9a-fA-F]{12,})$")
_MIXED_ID_RE = re.compile(r"^(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z_-])[A-Za-z0-9_-]{3,}$")
_KNOWN_STATIC_NUM_SEGS = re.compile(r"^(?:v\d+|stage\d+_\d+|oauth2-redirect)$", re.IGNORECASE)
_BEARER_TOKEN_RE = re.compile(r"Bearer\s+[^\s\"',;]+", re.IGNORECASE)

LATENCY_BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


def get_request_id() -> str:
    return request_id_ctx.get()


def set_request_user_id(user_id: int | None) -> None:
    user_id_ctx.set(user_id)
    holder = _user_id_holder_ctx.get()
    if holder is not None:
        holder[0] = user_id


def _normalize_path(scope: Scope, status_code: int = 200) -> str:
    route = scope.get("route")
    route_path = getattr(route, "path", None)
    if route_path:
        return str(route_path)[:160]
    if status_code == 404:
        return "/{unmatched}"
    raw_path = scope.get("path", "/")
    segments = [seg for seg in raw_path.split("/") if seg]
    normalized: list[str] = []
    for seg in segments[:6]:
        if seg.isdigit() or _UUID_OR_HEX_RE.match(seg) or (
            _MIXED_ID_RE.match(seg) and not _KNOWN_STATIC_NUM_SEGS.match(seg)
        ):
            normalized.append("{id}")
        else:
            normalized.append(seg)
    return ("/" + "/".join(normalized))[:160] if normalized else "/"


def _client_ip_from_scope(scope: Scope) -> str:
    headers = dict(scope.get("headers") or ())
    xff = headers.get(b"x-forwarded-for")
    if xff:
        return xff.decode("latin-1").split(",")[0].strip()
    client = scope.get("client")
    return client[0] if client else "unknown"


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        msg = _BEARER_TOKEN_RE.sub("Bearer [REDACTED]", record.getMessage())
        payload: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", request_id_ctx.get()),
            "message": msg,
        }
        uid = getattr(record, "user_id", user_id_ctx.get())
        payload["user_id"] = uid if uid is not None else "anonymous"
        for field in ("method", "path", "status_code", "duration_ms", "client_ip"):
            val = getattr(record, field, None)
            if val is not None:
                payload[field] = val
        if record.exc_info:
            payload["exception"] = _BEARER_TOKEN_RE.sub(
                "Bearer [REDACTED]", self.formatException(record.exc_info)
            )
        return json.dumps(payload, default=str)


def configure_logging() -> None:
    level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    app_logger = logging.getLogger("abc_erp")
    app_logger.setLevel(level)
    app_logger.propagate = False

    if not app_logger.handlers:
        handler = logging.StreamHandler()
        if settings.LOG_FORMAT.lower() == "json":
            handler.setFormatter(JsonLogFormatter())
        else:
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
        app_logger.addHandler(handler)


class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._req_counts: dict[tuple[str, str, int], int] = {}
        self._dur_sums: dict[tuple[str, str], float] = {}
        self._dur_counts: dict[tuple[str, str], int] = {}
        self._dur_buckets: dict[tuple[str, str, str], int] = {}

    def _observe_in_memory(self, method: str, path: str, status_code: int, duration_seconds: float) -> None:
        with self._lock:
            key_c = (method, path, status_code)
            self._req_counts[key_c] = self._req_counts.get(key_c, 0) + 1
            key_d = (method, path)
            self._dur_sums[key_d] = self._dur_sums.get(key_d, 0.0) + duration_seconds
            self._dur_counts[key_d] = self._dur_counts.get(key_d, 0) + 1
            for bound in LATENCY_BUCKETS:
                if duration_seconds <= bound:
                    b_key = (method, path, str(bound))
                    self._dur_buckets[b_key] = self._dur_buckets.get(b_key, 0) + 1

    def observe(self, method: str, path: str, status_code: int, duration_seconds: float) -> None:
        safe_method = (method or "GET")[:16]
        safe_path = (path or "/")[:160]
        rows: list[dict[str, object]] = [
            {
                "metric_key": f"req|{safe_method}|{safe_path}|{status_code}",
                "metric_type": "req",
                "method": safe_method,
                "path": safe_path,
                "label": str(status_code),
                "int_value": 1,
                "float_value": 0.0,
            },
            {
                "metric_key": f"dur|{safe_method}|{safe_path}",
                "metric_type": "dur",
                "method": safe_method,
                "path": safe_path,
                "label": "",
                "int_value": 1,
                "float_value": float(duration_seconds),
            },
        ]
        for bound in LATENCY_BUCKETS:
            if duration_seconds <= bound:
                bound_str = str(bound)
                rows.append(
                    {
                        "metric_key": f"bkt|{safe_method}|{safe_path}|{bound_str}",
                        "metric_type": "bkt",
                        "method": safe_method,
                        "path": safe_path,
                        "label": bound_str,
                        "int_value": 1,
                        "float_value": 0.0,
                    }
                )
        rows.sort(key=lambda r: str(r["metric_key"]))

        db = SessionLocal()
        try:
            stmt = pg_insert(HttpMetricCounter).values(rows)
            stmt = stmt.on_conflict_do_update(
                index_elements=[HttpMetricCounter.metric_key],
                set_={
                    "int_value": HttpMetricCounter.int_value + stmt.excluded.int_value,
                    "float_value": HttpMetricCounter.float_value + stmt.excluded.float_value,
                },
            )
            db.execute(stmt)
            db.commit()
        except Exception:
            db.rollback()
            self._observe_in_memory(safe_method, safe_path, status_code, duration_seconds)
        finally:
            db.close()

    def render_prometheus(self, db_ready: bool, db: Session | None = None) -> str:
        lines: list[str] = [
            "# HELP erp_db_ready Whether PostgreSQL connectivity check succeeded (1=ready, 0=not ready).",
            "# TYPE erp_db_ready gauge",
            f"erp_db_ready {1 if db_ready else 0}",
            "# HELP http_requests_total Total HTTP requests processed by route and status code.",
            "# TYPE http_requests_total counter",
        ]
        with self._lock:
            req_counts = dict(self._req_counts)
            dur_sums = dict(self._dur_sums)
            dur_counts = dict(self._dur_counts)
            dur_buckets = dict(self._dur_buckets)

        own_session = db is None
        session = SessionLocal() if own_session else db
        try:
            db_rows = session.scalars(select(HttpMetricCounter)).all()
            for row in db_rows:
                if row.metric_type == "req":
                    key_c = (row.method, row.path, int(row.label))
                    req_counts[key_c] = req_counts.get(key_c, 0) + int(row.int_value)
                elif row.metric_type == "dur":
                    key_d = (row.method, row.path)
                    dur_counts[key_d] = dur_counts.get(key_d, 0) + int(row.int_value)
                    dur_sums[key_d] = dur_sums.get(key_d, 0.0) + float(row.float_value)
                elif row.metric_type == "bkt":
                    key_b = (row.method, row.path, row.label)
                    dur_buckets[key_b] = dur_buckets.get(key_b, 0) + int(row.int_value)
        except Exception:
            pass
        finally:
            if own_session and session is not None:
                session.close()

        req_items = sorted(req_counts.items())
        dur_keys = sorted(dur_counts.keys())

        for (method, path, status_code), count in req_items:
            safe_path = path.replace('"', '\\"')
            lines.append(f'http_requests_total{{method="{method}",path="{safe_path}",status="{status_code}"}} {count}')

        lines.extend([
            "# HELP http_request_duration_seconds HTTP request duration histogram in seconds.",
            "# TYPE http_request_duration_seconds histogram",
        ])
        for method, path in dur_keys:
            safe_path = path.replace('"', '\\"')
            for bound in LATENCY_BUCKETS:
                b_count = dur_buckets.get((method, path, str(bound)), 0)
                lines.append(
                    f'http_request_duration_seconds_bucket{{method="{method}",path="{safe_path}",le="{bound}"}} {b_count}'
                )
            total_c = dur_counts[(method, path)]
            lines.append(f'http_request_duration_seconds_bucket{{method="{method}",path="{safe_path}",le="+Inf"}} {total_c}')
            lines.append(f'http_request_duration_seconds_sum{{method="{method}",path="{safe_path}"}} {dur_sums[(method, path)]:.6f}')
            lines.append(f'http_request_duration_seconds_count{{method="{method}",path="{safe_path}"}} {total_c}')

        return "\n".join(lines) + "\n"


metrics_registry = MetricsRegistry()
access_logger = logging.getLogger("abc_erp.http")


class ObservabilityMiddleware:
    """ASGI middleware adding X-Request-ID correlation, structured JSON request logs, and metrics."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        req_headers = dict(scope.get("headers") or ())
        incoming_id = req_headers.get(b"x-request-id", b"").decode("latin-1").strip()
        req_id = incoming_id if _VALID_REQ_ID_RE.match(incoming_id) else uuid.uuid4().hex

        req_token = request_id_ctx.set(req_id)
        uid_token = user_id_ctx.set(None)
        uid_holder: list[int | None] = [None]
        holder_token = _user_id_holder_ctx.set(uid_holder)
        started = time.perf_counter()
        status_code = 500
        method = scope.get("method", "GET")
        raw_path = scope.get("path", "/")
        client_ip = _client_ip_from_scope(scope)

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = [(k, v) for (k, v) in message.get("headers", []) if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", req_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            resolved_uid = uid_holder[0] if uid_holder[0] is not None else user_id_ctx.get()
            access_logger.exception(
                "Unhandled server exception",
                extra={
                    "request_id": req_id,
                    "user_id": resolved_uid if resolved_uid is not None else "anonymous",
                    "method": method,
                    "path": raw_path,
                    "status_code": 500,
                    "duration_ms": elapsed_ms,
                    "client_ip": client_ip,
                },
            )
            raise
        else:
            elapsed_s = max(0.0, time.perf_counter() - started)
            route_path = _normalize_path(scope, status_code=status_code)
            if raw_path != "/metrics":
                await anyio.to_thread.run_sync(
                    metrics_registry.observe,
                    method,
                    route_path,
                    status_code,
                    elapsed_s,
                )
            resolved_uid = uid_holder[0] if uid_holder[0] is not None else user_id_ctx.get()
            access_logger.info(
                "%s %s -> %s",
                method,
                raw_path,
                status_code,
                extra={
                    "request_id": req_id,
                    "user_id": resolved_uid if resolved_uid is not None else "anonymous",
                    "method": method,
                    "path": raw_path,
                    "status_code": status_code,
                    "duration_ms": round(elapsed_s * 1000, 2),
                    "client_ip": client_ip,
                },
            )
        finally:
            _user_id_holder_ctx.reset(holder_token)
            request_id_ctx.reset(req_token)
            user_id_ctx.reset(uid_token)
