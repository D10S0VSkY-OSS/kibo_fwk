"""An ``httpx.Auth`` works with the MCP client, which speaks ``httpx2``."""

from __future__ import annotations

import httpx
import httpx2
import pytest

pytest.importorskip("fastmcp", reason="extra mcp (fastmcp) no instalado")

from kibo_fwk.mcp.legacy_auth import as_httpx2_auth


class HeaderAuth(httpx.Auth):
    def auth_flow(self, request):
        request.headers["X-Custom"] = "abc"
        yield request


class RefreshAuth(httpx.Auth):
    """Asks for a token when the server answers 401, then repeats the request."""

    requires_response_body = True

    def auth_flow(self, request):
        response = yield request
        if response.status_code == 401:
            token = yield httpx.Request("POST", "https://test/token", content=b"refresh")
            request.headers["Authorization"] = f"Bearer {token.json()['token']}"
            yield request


async def _post(auth: httpx.Auth) -> tuple[httpx2.Response, list[tuple[str, bytes]]]:
    seen: list[tuple[str, bytes]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append((request.url.path, request.content))
        if request.url.path == "/token":
            return httpx2.Response(200, json={"token": "t1"})
        authorized = "authorization" in request.headers or "x-custom" in request.headers
        return httpx2.Response(200 if authorized else 401)

    transport = httpx2.MockTransport(handler)
    async with httpx2.AsyncClient(transport=transport, auth=as_httpx2_auth(auth)) as client:
        return await client.post("https://test/mcp", content=b"body"), seen


async def test_header_auth_is_applied() -> None:
    response, seen = await _post(HeaderAuth())
    assert response.status_code == 200
    assert seen == [("/mcp", b"body")]


async def test_flow_with_its_own_request() -> None:
    response, seen = await _post(RefreshAuth())
    assert response.status_code == 200
    assert seen == [("/mcp", b"body"), ("/token", b"refresh"), ("/mcp", b"body")]


def test_other_values_are_untouched() -> None:
    assert as_httpx2_auth("token") == "token"
    assert as_httpx2_auth(None) is None
