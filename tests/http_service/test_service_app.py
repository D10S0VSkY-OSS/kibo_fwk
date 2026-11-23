from __future__ import annotations

import logging
from typing import Annotated

import httpx
import pytest
from fastapi import FastAPI, HTTPException, Security
from pydantic import BaseModel

from kibo_fwk.http.service import ServiceError, create_service_app
from kibo_fwk.security import (
    Principal,
    PrincipalResolver,
    PublicSurface,
    SessionCookieResolver,
    current_principal,
)

SESSIONS = {"sid": Principal.user("ana@corp.com")}


class Item(BaseModel):
    name: str
    qty: int


async def _lookup(session_id: str) -> Principal | None:
    return SESSIONS.get(session_id)


def build() -> FastAPI:
    app = create_service_app(
        title="svc",
        resolver=PrincipalResolver([SessionCookieResolver("s", _lookup)]),
        public_surface=PublicSurface.declare(
            {("POST", "/items"): "demo", ("GET", "/boom/{kind}"): "demo"}
        ),
        checks={"db": lambda: True, "cache": _async_false},
        report_url="https://issues.example/new",
    )

    @app.get("/me")
    def me(
        principal: Annotated[Principal, Security(current_principal)],
    ) -> dict[str, str | None]:
        return {"email": principal.email}

    @app.post("/items")
    def items(item: Item) -> Item:
        return item

    @app.get("/boom/{kind}")
    def boom(kind: str) -> None:
        if kind == "service":
            raise ServiceError(409, "ALREADY_MEMBER", "already a member", headers={"X-Extra": "1"})
        if kind == "unsafe":
            raise ServiceError(502, "UPSTREAM", "postgres said: secret", safe_for_client=False)
        if kind == "http-dict":
            raise HTTPException(403, {"code": "CAPTCHA_REQUIRED", "message": "solve it"})
        if kind == "http-500":
            raise HTTPException(500, "stack trace here")
        if kind == "http-str":
            raise HTTPException(404, "no such thing")
        raise RuntimeError("kaboom")

    return app


async def _async_false() -> bool:
    return False


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=build(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://svc") as c:
        yield c


async def test_probes_are_public_and_carry_check_results(
    client: httpx.AsyncClient,
) -> None:
    assert (await client.get("/health")).json() == {"status": "ok"}
    ready = await client.get("/ready")
    assert ready.status_code == 503
    assert ready.json() == {
        "status": "degraded",
        "checks": {"db": True, "cache": False},
    }


async def test_guard_and_request_id_are_wired(client: httpx.AsyncClient) -> None:
    anonymous = await client.get("/me")
    assert anonymous.status_code == 401
    assert anonymous.headers["x-request-id"].startswith("req_")
    mine = await client.get("/me", cookies={"s": "sid"}, headers={"X-Request-ID": "req_abc"})
    assert mine.json() == {"email": "ana@corp.com"} and mine.headers["x-request-id"] == "req_abc"


async def test_validation_errors_list_fields(client: httpx.AsyncClient) -> None:
    response = await client.post("/items", json={"name": "x", "qty": "many"})
    body = response.json()["error"]
    assert response.status_code == 422 and body["code"] == "VALIDATION_ERROR"
    assert body["fields"][0]["loc"] == ["body", "qty"]
    assert body["message"].startswith("Validation failed: qty:")
    assert body["report_url"] == "https://issues.example/new"


async def test_service_errors_keep_code_headers_and_sanitize_unsafe(
    client: httpx.AsyncClient,
) -> None:
    conflict = await client.get("/boom/service")
    assert conflict.status_code == 409 and conflict.headers["x-extra"] == "1"
    assert (
        conflict.json()["error"]["code"] == "ALREADY_MEMBER"
        and conflict.json()["detail"] == "already a member"
    )
    unsafe = await client.get("/boom/unsafe")
    assert unsafe.status_code == 502 and "secret" not in unsafe.text


async def test_http_exceptions_are_wrapped(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    structured = await client.get("/boom/http-dict")
    assert structured.json()["error"]["code"] == "CAPTCHA_REQUIRED"
    assert structured.json()["detail"] == {
        "code": "CAPTCHA_REQUIRED",
        "message": "solve it",
    }
    plain = await client.get("/boom/http-str")
    assert plain.json()["error"] == {
        **plain.json()["error"],
        "code": "NOT_FOUND",
        "message": "no such thing",
        "status": 404,
    }
    with caplog.at_level(logging.ERROR, logger="kibo_fwk.http.errors"):
        sanitized = await client.get("/boom/http-500")
    assert (
        sanitized.json()["error"]["code"] == "INTERNAL_ERROR"
        and "stack trace" not in sanitized.text
    )
    assert "stack trace here" in caplog.text


async def test_unexpected_exceptions_become_sanitized_500_with_traceback_logged(
    client: httpx.AsyncClient, caplog
) -> None:
    with caplog.at_level(logging.ERROR, logger="kibo_fwk.http.errors"):
        response = await client.get("/boom/runtime")
    assert response.status_code == 500 and "kaboom" not in response.text
    assert "RuntimeError" in caplog.text and response.json()["error"]["request_id"].startswith(
        "req_"
    )
