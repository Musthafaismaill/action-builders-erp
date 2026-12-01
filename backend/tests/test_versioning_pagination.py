from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import TEST_ADMIN_PASSWORD


def _login_admin(client: TestClient) -> dict[str, str]:
    res = client.post("/api/v1/org/login", json={"email": "admin@actionbuilders.ae", "password": TEST_ADMIN_PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_legacy_api_emits_deprecation_and_list_headers():
    with TestClient(app) as client:
        headers = _login_admin(client)
        res = client.get("/api/org/branches", headers=headers)
        assert res.status_code == 200
        assert res.headers.get("deprecation") == "true"
        assert '</api/v1/org/branches>; rel="successor-version"' in res.headers.get("link", "")
        assert int(res.headers.get("x-total-count", "0")) >= 1
        assert isinstance(res.json(), list)


def test_v1_list_pagination_contract_and_bounds():
    with TestClient(app) as client:
        headers = _login_admin(client)
        # Ensure at least 2 branches exist
        client.post("/api/v1/org/branches", headers=headers, json={"branch_code": "PAG-BR2", "name": "Page Branch 2"})

        p1 = client.get("/api/v1/org/branches?limit=1&offset=0", headers=headers)
        assert p1.status_code == 200
        d1 = p1.json()
        assert set(d1.keys()) == {"items", "total", "limit", "offset", "has_more"}
        assert len(d1["items"]) == 1
        assert d1["limit"] == 1
        assert d1["offset"] == 0
        assert d1["total"] >= 2
        assert d1["has_more"] is True

        p2 = client.get("/api/v1/org/branches?limit=1&offset=1", headers=headers)
        assert p2.status_code == 200
        d2 = p2.json()
        assert len(d2["items"]) == 1
        assert d2["items"][0]["branch_id"] != d1["items"][0]["branch_id"]

        bad_limit = client.get("/api/v1/org/branches?limit=201", headers=headers)
        assert bad_limit.status_code == 422


def test_v1_bundle_endpoints_include_pagination_metadata():
    with TestClient(app) as client:
        headers = _login_admin(client)
        for path in (
            "/api/v1/org/bootstrap?limit=2",
            "/api/v1/stage12/bundle?limit=2",
            "/api/v1/stage34/bundle?limit=2",
            "/api/v1/stage56/bundle?limit=2",
            "/api/v1/governance/approvals?limit=2",
        ):
            r = client.get(path, headers=headers)
            assert r.status_code == 200, f"{path}: {r.text}"
            data = r.json()
            assert "pagination" in data
            assert data["pagination"]["limit"] == 2
            assert isinstance(data["pagination"]["totals"], dict)


def test_v1_upload_returns_v1_url_and_downloads():
    with TestClient(app) as client:
        headers = _login_admin(client)
        proj = client.get("/api/v1/org/projects?limit=1", headers=headers).json()["items"][0]
        png_bytes = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 32)
        up = client.post(
            "/api/v1/files/upload",
            headers=headers,
            data={"project_id": str(proj["project_id"]), "entity_type": "GRN"},
            files={"file": ("v1-evidence.png", png_bytes, "image/png")},
        )
        assert up.status_code == 200, up.text
        url = up.json()["url"]
        assert url.startswith("/api/v1/files/")
        dl = client.get(url, headers=headers)
        assert dl.status_code == 200
        assert dl.content == png_bytes
