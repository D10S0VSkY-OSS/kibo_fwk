from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI, Request

from kibo_fwk.security import Principal, principal_of
from kibo_fwk.security.resolvers import SecurityError
from tests.security.conftest import FakeChecker, build_app

ANA = {"kibo_session": "sid-ana"}


@pytest.fixture
async def client(app: FastAPI):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        yield c


async def test_scopes_are_checked_against_the_permission_checker(
    client: httpx.AsyncClient, checker: FakeChecker
) -> None:
    assert (await client.get("/dashboards", cookies=ANA)).status_code == 200
    checker.granted.clear()
    denied = await client.get("/dashboards", cookies=ANA)
    assert denied.status_code == 403
    assert denied.json()["detail"]["message"] == "missing permission: dashboards:read"


async def test_checker_infrastructure_failures_surface_as_their_status(
    client: httpx.AsyncClient, checker: FakeChecker
) -> None:
    async def failing(principal, request, permissions):
        raise SecurityError(503, "AUTHZ_UNAVAILABLE", "down")

    checker.allows = failing  # type: ignore[method-assign]
    response = await client.get("/dashboards", cookies=ANA)
    assert response.status_code == 503 and response.json()["detail"]["code"] == "AUTHZ_UNAVAILABLE"


def test_principal_kinds() -> None:
    assert Principal.user("A@b.c").is_person and not Principal.internal("x").is_person
    assert (
        Principal.service("billing").is_machine
        and Principal.service("billing", "Ana@Corp.com").email == "ana@corp.com"
    )


async def test_machine_principals_have_no_permissions(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get("/dashboards", headers={"X-Kibo-Internal-Key": "internal-secret"})
    assert response.status_code == 403


async def test_kinds_are_enforced(client: httpx.AsyncClient) -> None:
    assert (
        await client.get("/internal/models", headers={"X-Kibo-Internal-Key": "internal-secret"})
    ).json() == {"service": "analytics"}
    assert (await client.get("/internal/models", cookies=ANA)).status_code == 403
    assert (await client.get("/people-only", cookies=ANA)).json() == {"who": "ana@corp.com"}
    assert (
        await client.get("/people-only", headers={"X-Kibo-Service-Key": "billing-key"})
    ).status_code == 403


async def test_without_checker_scoped_routes_are_503() -> None:
    app = build_app(checker=None)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        response = await client.get("/dashboards", cookies=ANA)
    assert response.status_code == 503


def test_principal_of_without_guard_is_401() -> None:
    request = Request(
        {
            "type": "http",
            "headers": [],
            "state": {},
            "app": None,
            "method": "GET",
            "path": "/",
        }
    )
    with pytest.raises(Exception) as caught:
        principal_of(request)
    assert getattr(caught.value, "status_code", None) == 401


def test_openapi_lists_scopes_per_operation(app: FastAPI) -> None:
    schema = app.openapi()
    assert schema["paths"]["/dashboards"]["get"]["security"] == [
        {"KiboSession": ["dashboards:read"]}
    ]
    assert schema["paths"]["/me"]["get"]["security"] == [{"KiboSession": []}]
