from __future__ import annotations

from typing import Mapping, Optional

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import JSONResponse
from starlette.testclient import TestClient

from kibo_fwk.oauth.models import JwtClaims
from kibo_fwk.oauth.ports import AuthPort
from kibo_fwk.shared.middleware import OAuthMiddleware


class _FakeAuth(AuthPort):
    async def authenticate(self, headers: Mapping[bytes, bytes]) -> Optional[JwtClaims]:
        return JwtClaims(email="user@example.com")

    def get_user_email(self, claims: JwtClaims) -> Optional[str]:
        return "user@example.com"


def test_oauth_middleware_sets_user_email() -> None:
    async def endpoint(request):
        email = request.scope.get("state", {}).get("user_email")
        return JSONResponse({"email": email})

    app = Starlette(routes=[], middleware=[Middleware(OAuthMiddleware, auth_adapter=_FakeAuth())])
    app.add_route("/whoami", endpoint, methods=["GET"])

    client = TestClient(app)
    r = client.get("/whoami", headers={"Authorization": "Bearer faketoken"})
    assert r.status_code == 200
    assert r.json()["email"] == "user@example.com"


class _RejectingAuth(AuthPort):
    """Any token is invalid (authenticate → None)."""

    async def authenticate(self, headers: Mapping[bytes, bytes]) -> Optional[JwtClaims]:
        return None

    def get_user_email(self, claims: JwtClaims) -> Optional[str]:
        return None


def _app(*, require: bool, auth: AuthPort) -> TestClient:
    async def ok(request):
        return JSONResponse({"ok": True})

    app = Starlette(
        routes=[],
        middleware=[Middleware(OAuthMiddleware, auth_adapter=auth, require=require)],
    )
    app.add_route("/protected", ok, methods=["POST"])
    app.add_route("/health", ok, methods=["GET"])
    app.add_route("/.well-known/agent.json", ok, methods=["GET"])
    return TestClient(app)


def test_optional_mode_allows_missing_token() -> None:
    # Default (require=False): no Authorization header passes through.
    r = _app(require=False, auth=_FakeAuth()).post("/protected")
    assert r.status_code == 200


def test_require_mode_rejects_missing_token() -> None:
    r = _app(require=True, auth=_FakeAuth()).post("/protected")
    assert r.status_code == 401


def test_require_mode_rejects_invalid_token() -> None:
    r = _app(require=True, auth=_RejectingAuth()).post(
        "/protected", headers={"Authorization": "Bearer garbage"}
    )
    assert r.status_code == 401


def test_require_mode_accepts_valid_token() -> None:
    r = _app(require=True, auth=_FakeAuth()).post(
        "/protected", headers={"Authorization": "Bearer good"}
    )
    assert r.status_code == 200


def test_require_mode_exempts_health_and_agent_card() -> None:
    client = _app(require=True, auth=_FakeAuth())
    assert client.get("/health").status_code == 200
    assert client.get("/.well-known/agent.json").status_code == 200


def test_public_path_does_not_open_paths_that_only_start_like_it() -> None:
    client = _app(require=True, auth=_FakeAuth())
    assert client.get("/health").status_code == 200
    assert client.get("/health-records").status_code == 401
