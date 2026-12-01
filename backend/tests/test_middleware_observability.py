from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


def _login_admin(client: TestClient) -> dict[str, str]:
    res = client.post("/api/v1/org/login", json={"email": "admin@actionbuilders.ae", "password": "Admin@123"})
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
