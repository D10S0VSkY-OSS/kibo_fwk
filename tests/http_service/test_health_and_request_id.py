from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse

from kibo_fwk.http.service.health import run_checks
from kibo_fwk.http.service.request_id import RequestIdMiddleware


async def test_run_checks_treats_exceptions_as_not_ready() -> None:
    def broken() -> bool:
        raise ConnectionError("down")

    async def fine() -> bool:
        return True

    assert await run_checks({"broken": broken, "fine": fine, "sync": lambda: 1}) == {
        "broken": False,
        "fine": True,
        "sync": True,
    }


def test_request_id_middleware_dedupes_the_header() -> None:
    app = FastAPI()

    @app.get("/x")
    def x():
        return JSONResponse({"ok": True}, headers={"X-Request-ID": "stale"})

    app.add_middleware(RequestIdMiddleware)
    response = TestClient(app).get("/x", headers={"X-Request-ID": "req_given"})
    assert response.headers.get_list("x-request-id") == ["req_given"]


async def test_request_id_middleware_passes_non_http_scopes_through() -> None:
    seen: list[str] = []

    async def inner(scope, receive, send) -> None:
        seen.append(scope["type"])

    await RequestIdMiddleware(inner)({"type": "lifespan"}, None, None)
    assert seen == ["lifespan"]
