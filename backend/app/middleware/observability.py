from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import re
import threading
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
user_id_ctx: ContextVar[int | None] = ContextVar("user_id", default=None)

_VALID_REQ_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_DYNAMIC_SEGMENT_RE = re.compile(r"/\d+(?=/|$)")
_BEARER_TOKEN_RE = re.compile(r"Bearer\s+[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+\.[A-Za-z0-9\-_=]+", re.IGNORECASE)

LATENCY_BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


def get_request_id() -> str:
    return request_id_ctx.get()


def set_request_user_id(user_id: int | None) -> None:
    user_id_ctx.set(user_id)


def _normalize_path(scope: Scope) -> str:
    route = scope.get("route")
    route_path = getattr(route, "path", None)
    if route_path:
        return str(route_path)
    raw_path = scope.get("path", "/")
    return _DYNAMIC_SEGMENT_RE.sub("/{id}", raw_path)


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
        if uid is not None:
            payload["user_id"] = uid
        for field in ("method", "path", "status_code", "duration_ms", "client_ip"):
            val = getattr(record, field, None)
            if val is not None:
                payload[field] = val
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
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
        self._dur_buckets: dict[tuple[str, str, float], int] = {}

    def observe(self, method: str, path: str, status_code: int, duration_seconds: float) -> None:
        with self._lock:
            key_c = (method, path, status_code)
            self._req_counts[key_c] = self._req_counts.get(key_c, 0) + 1
            key_d = (method, path)
            self._dur_sums[key_d] = self._dur_sums.get(key_d, 0.0) + duration_seconds
            self._dur_counts[key_d] = self._dur_counts.get(key_d, 0) + 1
            for bound in LATENCY_BUCKETS:
                if duration_seconds <= bound:
                    b_key = (method, path, bound)
                    self._dur_buckets[b_key] = self._dur_buckets.get(b_key, 0) + 1

    def render_prometheus(self, db_ready: bool) -> str:
        lines: list[str] = [
            "# HELP erp_db_ready Whether PostgreSQL connectivity check succeeded (1=ready, 0=not ready).",
            "# TYPE erp_db_ready gauge",
            f"erp_db_ready {1 if db_ready else 0}",
            "# HELP http_requests_total Total HTTP requests processed by route and status code.",
            "# TYPE http_requests_total counter",
        ]
        with self._lock:
            req_items = sorted(self._req_counts.items())
            dur_keys = sorted(self._dur_counts.keys())
            dur_sums = dict(self._dur_sums)
            dur_counts = dict(self._dur_counts)
            dur_buckets = dict(self._dur_buckets)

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
                b_count = dur_buckets.get((method, path, bound), 0)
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
            access_logger.exception(
                "Unhandled server exception",
                extra={
                    "request_id": req_id,
                    "user_id": user_id_ctx.get(),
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
            route_path = _normalize_path(scope)
            if raw_path != "/metrics":
                metrics_registry.observe(method, route_path, status_code, elapsed_s)
            access_logger.info(
                "%s %s -> %s",
                method,
                raw_path,
                status_code,
                extra={
                    "request_id": req_id,
                    "user_id": user_id_ctx.get(),
                    "method": method,
                    "path": raw_path,
                    "status_code": status_code,
                    "duration_ms": round(elapsed_s * 1000, 2),
                    "client_ip": client_ip,
                },
            )
        finally:
            request_id_ctx.reset(req_token)
            user_id_ctx.reset(uid_token)
