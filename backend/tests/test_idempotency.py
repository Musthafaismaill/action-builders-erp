from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from tests.conftest import TEST_ADMIN_PASSWORD


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/org/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_idempotency_key_replays_response_without_duplicating():
    with TestClient(app) as client:
        headers = {**_login(client, "admin@actionbuilders.ae", TEST_ADMIN_PASSWORD), "Idempotency-Key": "branch-create-001"}
        payload = {"branch_code": "IDEM-01", "name": "Idempotent Branch"}

        r1 = client.post("/api/v1/org/branches", headers=headers, json=payload)
        assert r1.status_code == 200, r1.text
        assert r1.headers.get("x-idempotent-replayed") is None
        first_id = r1.json()["branch_id"]

        r2 = client.post("/api/v1/org/branches", headers=headers, json=payload)
        assert r2.status_code == 200, r2.text
        assert r2.headers.get("x-idempotent-replayed") == "true"
        assert r2.json()["branch_id"] == first_id


def test_idempotency_key_payload_mismatch_rejected():
    with TestClient(app) as client:
        headers = {**_login(client, "admin@actionbuilders.ae", TEST_ADMIN_PASSWORD), "Idempotency-Key": "branch-mismatch-002"}
        r1 = client.post("/api/v1/org/branches", headers=headers, json={"branch_code": "IDEM-02", "name": "Branch A"})
        assert r1.status_code == 200, r1.text

        r2 = client.post("/api/v1/org/branches", headers=headers, json={"branch_code": "IDEM-02B", "name": "Branch B"})
        assert r2.status_code == 422
        assert "different request payload" in r2.json()["detail"]


def test_idempotency_key_isolated_across_users():
    with TestClient(app) as client:
        admin_hdr = _login(client, "admin@actionbuilders.ae", TEST_ADMIN_PASSWORD)
        client.post(
            "/api/v1/org/users",
            headers=admin_hdr,
            json={
                "email": "idem.pm@actionbuilders.ae",
                "full_name": "Idem PM",
                "password": "UserPass!1",
                "role": "PROJECT_MANAGER",
                "branch_id": 1,
            },
        )
        pm_hdr = _login(client, "idem.pm@actionbuilders.ae", "UserPass!1")

        # Same key on customer creation must stay scoped per user_id
        k = "shared-customer-key"
        r_admin = client.post(
            "/api/v1/org/customers",
            headers={**admin_hdr, "Idempotency-Key": k},
            json={"customer_code": "IDEM-CUST-1", "legal_name": "Admin Client"},
        )
        assert r_admin.status_code == 200, r_admin.text

        r_pm = client.post(
            "/api/v1/org/customers",
            headers={**pm_hdr, "Idempotency-Key": k},
            json={"customer_code": "IDEM-CUST-2", "legal_name": "PM Client"},
        )
        assert r_pm.status_code == 200, r_pm.text
        assert r_pm.headers.get("x-idempotent-replayed") is None
        assert r_pm.json()["customer_id"] != r_admin.json()["customer_id"]


def test_require_idempotency_keys_flag(monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_IDEMPOTENCY_KEYS", True)
    with TestClient(app) as client:
        headers = _login(client, "admin@actionbuilders.ae", TEST_ADMIN_PASSWORD)
        missing = client.post("/api/v1/org/branches", headers=headers, json={"branch_code": "IDEM-03", "name": "No Key"})
        assert missing.status_code == 400
        assert "Idempotency-Key" in missing.json()["detail"]


def test_idempotency_accepts_base64_keys_and_enforces_streaming_size_limit(monkeypatch):
    import asyncio
    import jwt

    from app.middleware.idempotency import IdempotencyMiddleware

    with TestClient(app) as client:
        headers = {
            **_login(client, "admin@actionbuilders.ae", TEST_ADMIN_PASSWORD),
            "Idempotency-Key": "b64+key/with~padding==",
        }
        payload = {"branch_code": "IDEM-B64", "name": "Base64 Key Branch"}
        r1 = client.post("/api/v1/org/branches", headers=headers, json=payload)
        assert r1.status_code == 200, r1.text
        r2 = client.post("/api/v1/org/branches", headers=headers, json=payload)
        assert r2.status_code == 200
        assert r2.headers.get("x-idempotent-replayed") == "true"

    # Verify standalone IdempotencyMiddleware caps oversized chunked body directly (413)
    async def run_oversized_check():
        token = jwt.encode(
            {"sub": "1", "email": "admin@actionbuilders.ae", "role": "ADMIN", "tv": 1},
            settings.JWT_SECRET,
            algorithm="HS256",
        )
        sent_messages: list[dict] = []

        async def downstream(scope, receive, send):
            raise AssertionError("Downstream should not be invoked for oversized stream")

        mw = IdempotencyMiddleware(downstream)
        big_chunk = b"x" * 2048
        msgs = iter(
            [
                {"type": "http.request", "body": big_chunk, "more_body": True},
                {"type": "http.request", "body": b"", "more_body": False},
            ]
        )

        async def receive():
            return next(msgs)

        async def send(msg):
            sent_messages.append(msg)

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/org/branches",
            "headers": [
                (b"authorization", f"Bearer {token}".encode("latin-1")),
                (b"idempotency-key", b"stream-limit-check-001"),
            ],
        }
        await mw(scope, receive, send)
        return sent_messages

    monkeypatch.setattr(settings, "MAX_JSON_BODY_MB", 0)
    out = asyncio.run(run_oversized_check())
    assert out[0]["status"] == 413
