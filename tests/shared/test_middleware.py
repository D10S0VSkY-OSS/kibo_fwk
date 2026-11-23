"""Tests for kibo_fwk.shared.middleware — ApiKeyMiddleware, helpers."""

from __future__ import annotations

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import JSONResponse
from starlette.testclient import TestClient

from kibo_fwk.shared.middleware import (
    ApiKeyMiddleware,
    OAuthMiddleware,
    _get_client_ip,
    _get_request_meta,
)


# ---------------------------------------------------------------------------
# _get_client_ip / _get_request_meta
# ---------------------------------------------------------------------------


def test_get_client_ip_present():
    scope = {"client": ("10.0.0.1", 12345)}
    assert _get_client_ip(scope) == "10.0.0.1"


def test_get_client_ip_missing():
    assert _get_client_ip({}) is None


def test_get_client_ip_none_client():
    scope = {"client": None}
    assert _get_client_ip(scope) is None


def test_get_request_meta():
    scope = {"method": "POST", "path": "/invoke", "client": ("127.0.0.1", 9000)}
    method, path, ip = _get_request_meta(scope)
    assert method == "POST"
    assert path == "/invoke"
    assert ip == "127.0.0.1"


# ---------------------------------------------------------------------------
# ApiKeyMiddleware via TestClient
# ---------------------------------------------------------------------------


def _make_app_with_api_keys(keys):
    async def endpoint(request):
        cid = request.scope.get("state", {}).get("client_id")
        return JSONResponse({"client_id": cid})

    app = Starlette(
        routes=[],
        middleware=[Middleware(ApiKeyMiddleware, api_keys=keys)],
    )
    app.add_route("/invoke", endpoint, methods=["POST"])
    app.add_route("/ping", endpoint, methods=["GET"])
    return app


def test_api_key_valid():
    app = _make_app_with_api_keys({"sk-abc": "web-app"})
    client = TestClient(app)
    r = client.post("/invoke", headers={"x-api-key": "sk-abc"}, json={})
    assert r.status_code == 200
    assert r.json()["client_id"] == "web-app"


def test_api_key_missing():
    app = _make_app_with_api_keys({"sk-abc": "web-app"})
    client = TestClient(app)
    r = client.post("/invoke", json={})
    assert r.status_code == 401
    assert "Missing API key" in r.json()["error"]


def test_api_key_invalid():
    app = _make_app_with_api_keys({"sk-abc": "web-app"})
    client = TestClient(app)
    r = client.post("/invoke", headers={"x-api-key": "wrong"}, json={})
    assert r.status_code == 403


def test_api_key_exclude_ping():
    app = _make_app_with_api_keys({"sk-abc": "web-app"})
    client = TestClient(app)
    r = client.get("/ping")
    assert r.status_code == 200  # excluded from auth


def test_api_key_list_form():
    app = _make_app_with_api_keys(["key1", "key2"])
    client = TestClient(app)
    r = client.post("/invoke", headers={"x-api-key": "key1"}, json={})
    assert r.status_code == 200
    assert r.json()["client_id"] == "anonymous"


def test_api_key_accepts_x_kibo_api_key():
    # Kibo ecosystem header is accepted by default (alongside X-API-Key).
    app = _make_app_with_api_keys({"sk-abc": "web-app"})
    client = TestClient(app)
    r = client.post("/invoke", headers={"x-kibo-api-key": "sk-abc"}, json={})
    assert r.status_code == 200
    assert r.json()["client_id"] == "web-app"


def test_api_key_custom_header_names():
    async def endpoint(request):
        return JSONResponse({"ok": True})

    app = Starlette(
        middleware=[
            Middleware(ApiKeyMiddleware, api_keys={"sk": "c"}, header_names=["x-custom-key"])
        ],
    )
    app.add_route("/invoke", endpoint, methods=["POST"])
    client = TestClient(app)
    # default headers are NOT accepted when header_names is overridden
    assert client.post("/invoke", headers={"x-api-key": "sk"}, json={}).status_code == 401
    assert client.post("/invoke", headers={"x-custom-key": "sk"}, json={}).status_code == 200


# ---------------------------------------------------------------------------
# OAuthMiddleware via TestClient
# ---------------------------------------------------------------------------


class _StubAuth:
    """Minimal AuthPort stub for testing."""

    async def authenticate(self, headers):
        from kibo_fwk.oauth.models import JwtClaims

        auth = headers.get(b"authorization", b"").decode()
        if auth.startswith("Bearer valid"):
            return JwtClaims(email="test@example.com")
        return None

    def get_user_email(self, claims):
        return claims.primary_email()


def _make_oauth_app():
    async def whoami(request):
        state = request.scope.get("state", {})
        return JSONResponse(
            {
                "email": state.get("user_email"),
                "claims": state.get("oauth_claims"),
            }
        )

    app = Starlette(
        routes=[],
        middleware=[Middleware(OAuthMiddleware, auth_adapter=_StubAuth())],
    )
    app.add_route("/whoami", whoami, methods=["GET"])
    return app


def test_oauth_valid_token():
    client = TestClient(_make_oauth_app())
    r = client.get("/whoami", headers={"Authorization": "Bearer valid-token"})
    assert r.status_code == 200
    assert r.json()["email"] == "test@example.com"


def test_oauth_invalid_token():
    client = TestClient(_make_oauth_app())
    r = client.get("/whoami", headers={"Authorization": "Bearer invalid"})
    assert r.status_code == 401
    assert "Invalid bearer token" in r.json()["error"]


def test_oauth_no_header_passes_through():
    client = TestClient(_make_oauth_app())
    r = client.get("/whoami")
    assert r.status_code == 200
    assert r.json()["email"] is None  # no auth, pass-through
