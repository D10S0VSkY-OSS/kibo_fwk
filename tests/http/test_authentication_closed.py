"""With api_keys or OAuth configured, nothing gets in without a credential."""

from __future__ import annotations

import base64
import json

import pytest
from pydantic import ValidationError
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from kibo_fwk import HttpServerParams, KiboFwkRestApp
from kibo_fwk.oauth.config import OAuthConfig

PREFLIGHT = {"Origin": "https://web.test", "Access-Control-Request-Method": "POST"}
CORS = Middleware(CORSMiddleware, allow_origins=["https://web.test"], allow_methods=["POST"])


def _bearer(email: str = "user@example.com") -> dict[str, str]:
    claims = base64.urlsafe_b64encode(json.dumps({"email": email}).encode()).decode().rstrip("=")
    return {"Authorization": f"Bearer e30.{claims}."}


def _client(**params) -> TestClient:
    app = KiboFwkRestApp(HttpServerParams(**params))

    @app.entrypoint
    async def invoke(payload, context):
        return {"user": context.user_email}

    @app.websocket
    async def ws(websocket, context):
        await websocket.accept()
        await websocket.send_text("in")

    return TestClient(app)


def _oauth(**extra) -> OAuthConfig:
    return OAuthConfig(enabled=True, mode="local", **extra)


def test_oauth_rejects_a_request_without_token() -> None:
    client = _client(oauth=_oauth())
    assert client.post("/invoke", json={"input": {}}).status_code == 401
    assert client.get("/ping").status_code == 200
    response = client.post("/invoke", json={"input": {}}, headers=_bearer())
    assert response.json()["output"] == {"user": "user@example.com"}


def test_oauth_not_required_leaves_the_check_to_the_gateway() -> None:
    client = _client(oauth=_oauth(required=False))
    assert client.post("/invoke", json={"input": {}}).status_code == 200


def test_api_key_is_enough_when_both_are_configured() -> None:
    client = _client(oauth=_oauth(), api_keys={"k": "web"})
    assert client.post("/invoke", json={"input": {}}).status_code == 401
    ok = client.post("/invoke", json={"input": {}}, headers={"X-Kibo-Api-Key": "k"})
    assert ok.status_code == 200


def test_a_bad_oauth_configuration_does_not_start() -> None:
    with pytest.raises(ValidationError):
        KiboFwkRestApp(HttpServerParams(oauth={"enabled": True, "clock_skew_s": "soon"}))


@pytest.mark.parametrize(
    ("params", "headers"),
    [({"oauth": _oauth()}, _bearer()), ({"api_keys": {"k": "web"}}, {"X-Api-Key": "k"})],
)
def test_websocket_needs_the_credential(params, headers) -> None:
    client = _client(**params)
    with pytest.raises(WebSocketDisconnect) as closed, client.websocket_connect("/ws"):
        pass
    assert closed.value.code == 1008
    with client.websocket_connect("/ws", headers=headers) as socket:
        assert socket.receive_text() == "in"


@pytest.mark.parametrize("params", [{"oauth": _oauth()}, {"api_keys": {"k": "web"}}])
def test_cors_preflight_reaches_the_cors_middleware(params) -> None:
    client = _client(middleware=[CORS], **params)
    response = client.options("/invoke", headers=PREFLIGHT)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://web.test"
