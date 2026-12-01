from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from tests.conftest import TEST_ADMIN_PASSWORD


def _login_admin(client: TestClient) -> dict[str, str]:
    res = client.post("/api/v1/org/login", json={"email": "admin@actionbuilders.ae", "password": TEST_ADMIN_PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_request_id_correlation_and_security_headers():
    with TestClient(app) as client:
        r1 = client.get("/api/v1/health")
        assert r1.status_code == 200
        assert len(r1.headers.get("x-request-id", "")) >= 16
        assert r1.headers.get("x-content-type-options") == "nosniff"
        assert r1.headers.get("x-frame-options") == "DENY"
        assert "no-store" in r1.headers.get("cache-control", "")

        r2 = client.get("/api/v1/health", headers={"X-Request-ID": "trace-abc-9001"})
        assert r2.status_code == 200
        assert r2.headers.get("x-request-id") == "trace-abc-9001"


def test_health_readiness_and_prometheus_metrics():
    with TestClient(app) as client:
        ready = client.get("/api/v1/health/ready")
        assert ready.status_code == 200
        body = ready.json()
        assert body["status"] == "ready"
        assert body["database"] == "ok"
        assert body["uploads_dir"] == "ok"

        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "erp_db_ready 1" in metrics.text
        assert "http_requests_total" in metrics.text
        assert "http_request_duration_seconds_bucket" in metrics.text


def test_request_validation_middleware(monkeypatch):
    with TestClient(app) as client:
        too_long = "x=" + ("a" * 2100)
        r_uri = client.get(f"/api/v1/health?{too_long}")
        assert r_uri.status_code == 414

        r_ct = client.post(
            "/api/v1/org/login",
            content=b'{"email":"a","password":"b"}',
            headers={"Content-Type": "text/plain"},
        )
        assert r_ct.status_code == 415

        monkeypatch.setattr(settings, "MAX_JSON_BODY_MB", 1)
        oversized = b'{"email":"' + (b"a" * (1024 * 1024 + 512)) + b'","password":"b"}'
        r_big = client.post(
            "/api/v1/org/login",
            content=oversized,
            headers={"Content-Type": "application/json"},
        )
        assert r_big.status_code == 413


def test_global_rate_limiting_returns_429(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_READ_PER_MIN", 3)
    with TestClient(app) as client:
        headers = _login_admin(client)
        # Clear any pre-existing read bucket by testing with unique user or resetting table
        from app.database import SessionLocal
        from sqlalchemy import text

        db = SessionLocal()
        try:
            db.execute(text("DELETE FROM api_rate_limit"))
            db.commit()
        finally:
            db.close()

        for expected_rem in ("2", "1", "0"):
            ok = client.get("/api/v1/org/branches", headers=headers)
            assert ok.status_code == 200
            assert ok.headers.get("x-ratelimit-limit") == "3"
            assert ok.headers.get("x-ratelimit-remaining") == expected_rem

        blocked = client.get("/api/v1/org/branches", headers=headers)
        assert blocked.status_code == 429
        assert int(blocked.headers.get("retry-after", "0")) >= 1
        assert "Rate limit exceeded" in blocked.json()["detail"]

        # Health, readiness, and metrics endpoints (with subpath/slash variations) bypass rate limits
        for exempt_path in (
            "/health",
            "/health/",
            "/health/ready",
            "/api/health/ready",
            "/api/v1/health/",
            "/api/v1/health/ready/",
            "/metrics",
        ):
            res = client.get(exempt_path)
            assert res.status_code == 200, f"{exempt_path}: {res.text}"
            assert res.headers.get("x-ratelimit-limit") is None

        from app.services.rate_limit import resolve_tier_and_limit

        assert resolve_tier_and_limit("GET", "/metrics/prometheus") is None
        assert resolve_tier_and_limit("GET", "/api/v1/health/live") is None
        assert resolve_tier_and_limit("GET", "/health-evil") is not None
        assert resolve_tier_and_limit("GET", "/api/v1/health/../org/branches") is not None
        assert resolve_tier_and_limit("GET", "//api/v1/health//../org/branches") is not None
        assert client.get("/health-evil", headers=headers).status_code == 429


def test_observability_db_metrics_redaction_and_cardinality():
    import json
    import logging

    from app.middleware.observability import JsonLogFormatter, MetricsRegistry, _normalize_path

    # 1. Cross-worker metric visibility via shared PostgreSQL storage
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
        # Simulate an unmatched scanner 404 path (cardinality must collapse)
        assert client.get("/api/v1/scanner-probe-xyz-999/../../etc/passwd").status_code == 404

    fresh_worker_registry = MetricsRegistry()
    prom = fresh_worker_registry.render_prometheus(True)
    assert 'path="/api/v1/health"' in prom
    assert 'path="/{unmatched}"' in prom
    assert "scanner-probe-xyz-999" not in prom

    assert _normalize_path({"path": "/api/v1/projects/550e8400-e29b-41d4-a716-446655440000/boqs"}) == "/api/v1/projects/{id}/boqs"
    assert _normalize_path({"path": "/api/v1/projects/PRJ-2026-01/items"}) == "/api/v1/projects/{id}/items"

    # 2. JsonLogFormatter redacts opaque Bearer tokens + tracebacks and never trusts X-User-ID
    formatter = JsonLogFormatter()
    try:
        raise ValueError("Failed call with header Authorization: Bearer opaque-secret-token_99")
    except ValueError as exc:
        rec = logging.LogRecord(
            name="abc_erp.http",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="Header was Bearer short_secret_123",
            args=(),
            exc_info=(type(exc), exc, exc.__traceback__),
        )
        parsed = json.loads(formatter.format(rec))
    assert parsed["user_id"] == "anonymous"
    assert "short_secret_123" not in parsed["message"]
    assert "opaque-secret-token_99" not in parsed["exception"]
    assert "Bearer [REDACTED]" in parsed["message"]
    assert "Bearer [REDACTED]" in parsed["exception"]


def test_access_log_records_verified_user_id_and_ignores_spoofed_header():
    import json
    import logging

    from app.middleware.observability import JsonLogFormatter

    captured: list[logging.LogRecord] = []

    class _ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured.append(record)

    http_logger = logging.getLogger("abc_erp.http")
    handler = _ListHandler()
    http_logger.addHandler(handler)
    try:
        with TestClient(app) as client:
            hdr = _login_admin(client)
            res = client.get("/api/v1/org/branches", headers={**hdr, "X-User-ID": "999999"})
            assert res.status_code == 200
    finally:
        http_logger.removeHandler(handler)

    auth_records = [r for r in captured if getattr(r, "path", None) == "/api/v1/org/branches"]
    assert auth_records
    assert getattr(auth_records[-1], "user_id", None) == 1
    assert json.loads(JsonLogFormatter().format(auth_records[-1]))["user_id"] == 1
