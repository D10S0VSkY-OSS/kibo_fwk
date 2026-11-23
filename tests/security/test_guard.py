from __future__ import annotations

import json

import httpx
import pytest
from fastapi import FastAPI

from kibo_fwk.security import FailClosedGuard, PrincipalResolver, PublicSurface
from kibo_fwk.security.guard import PRINCIPAL_STATE_KEY
from tests.security.conftest import INTERNAL_KEY


@pytest.fixture
async def anonymous(app: FastAPI):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        yield client


async def test_public_routes_pass_and_everything_else_is_401(
    anonymous: httpx.AsyncClient,
) -> None:
    assert (await anonymous.get("/health")).status_code == 200
    assert (await anonymous.get("/items/42/card")).json() == {"item": "42"}
    assert (await anonymous.head("/health")).status_code != 401  # la guardia lo trata como GET
    assert (await anonymous.options("/me")).status_code in (200, 405)
    forgot = await anonymous.get("/forgot-the-dependency")
    assert forgot.status_code == 401
    assert forgot.headers["www-authenticate"] == "Bearer"
    assert forgot.json() == {
        "error": {
            "code": "UNAUTHENTICATED",
            "message": "authentication required",
            "status": 401,
        }
    }
    assert (await anonymous.get("/does-not-exist")).status_code == 401


async def test_each_credential_kind_is_resolved(anonymous: httpx.AsyncClient) -> None:
    me = await anonymous.get("/me", cookies={"kibo_session": "sid-ana"})
    assert me.json() == {"kind": "user", "email": "ana@corp.com"}
    bearer = await anonymous.get("/me", headers={"Authorization": "Bearer good"})
    assert bearer.json() == {"kind": "user", "email": "bea@corp.com"}
    assert (await anonymous.get("/me", headers={"Authorization": "Bearer bad"})).status_code == 401
    internal = await anonymous.get("/me", headers={"X-Kibo-Internal-Key": "internal-secret"})
    assert internal.json() == {"kind": "internal", "email": None}
    service = await anonymous.get("/me", headers={"X-Kibo-Service-Key": "billing-key"})
    assert service.json() == {"kind": "service", "email": None}
    on_behalf = await anonymous.get(
        "/me",
        headers={"X-Kibo-Service-Key": "billing-key", "X-Kibo-On-Behalf-Of": "Ana@Corp.com"},
    )
    assert on_behalf.json() == {"kind": "user", "email": "ana@corp.com"}


async def test_bad_keys_fail_closed(
    anonymous: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await anonymous.get("/me", headers={"X-Kibo-Internal-Key": "nope"})).status_code == 401
    wrong = await anonymous.get("/me", headers={"X-Kibo-Service-Key": "nope"})
    assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "SERVICE_KEY_INVALID"
    monkeypatch.setitem(INTERNAL_KEY, "value", "")
    unset = await anonymous.get("/me", headers={"X-Kibo-Internal-Key": "anything"})
    assert (
        unset.status_code == 503 and unset.json()["error"]["code"] == "INTERNAL_KEY_NOT_CONFIGURED"
    )
    assert (await anonymous.get("/me", cookies={"kibo_session": "unknown"})).status_code == 401


def test_public_surface_matches_templates_and_methods() -> None:
    surface = PublicSurface.declare({("post", "/auth/{provider}/callback"): "IdP"})
    assert surface.allows("POST", "/auth/google/callback")
    assert not surface.allows("POST", "/auth/google/callback/extra")
    assert not surface.allows("GET", "/auth/google/callback")
    assert surface.allows("OPTIONS", "/anything")
    assert surface.as_set() == {("POST", "/auth/{provider}/callback")}


async def test_websocket_and_lifespan_scopes() -> None:
    sent: list[dict] = []

    async def inner(scope, receive, send) -> None:
        sent.append(
            {
                "type": "inner",
                "principal": scope.get("state", {}).get(PRINCIPAL_STATE_KEY),
            }
        )

    async def send(message: dict) -> None:
        sent.append(message)

    guard = FailClosedGuard(inner, PrincipalResolver([]), PublicSurface([]))
    await guard({"type": "lifespan"}, None, send)
    await guard(
        {"type": "websocket", "path": "/ws", "headers": [], "query_string": b""},
        None,
        send,
    )
    assert sent[0]["type"] == "inner"
    assert sent[1] == {
        "type": "websocket.close",
        "code": 1008,
        "reason": "UNAUTHENTICATED",
    }


async def test_http_rejection_body_is_json(app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        response = await client.post("/me")
    assert json.loads(response.content)["error"]["status"] == 401


async def test_public_routes_still_learn_who_is_calling(app: FastAPI) -> None:
    from fastapi import Request

    from kibo_fwk.security.guard import PRINCIPAL_STATE_KEY as KEY

    @app.get("/items/{item_id}/card/owner")
    def owner(request: Request) -> dict[str, str | None]:
        principal = getattr(request.state, KEY, None)
        return {"email": principal.email if principal else None}

    app.state.public_surface = PublicSurface.declare(
        {("GET", "/health"): "r", ("GET", "/items/{item_id}/card"): "r"}
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        assert (await client.get("/health", cookies={"kibo_session": "sid-ana"})).status_code == 200
        assert (
            await client.get("/health", headers={"X-Kibo-Internal-Key": "wrong"})
        ).status_code == 200
        assert (await client.get("/items/1/card/owner")).status_code == 401
