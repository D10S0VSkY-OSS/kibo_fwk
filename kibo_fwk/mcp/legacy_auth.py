"""Use an ``httpx.Auth`` class with the MCP client of FastMCP 4, which speaks ``httpx2``."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

import httpx
import httpx2

__all__ = ["LegacyAuth", "as_httpx2_auth"]


def as_httpx2_auth(auth: Any) -> Any:
    """Wrap an ``httpx.Auth``; anything else is returned as it came."""
    return LegacyAuth(auth) if isinstance(auth, httpx.Auth) else auth


class LegacyAuth(httpx2.Auth):
    """Runs the flow of an ``httpx.Auth`` over ``httpx2`` requests and responses."""

    def __init__(self, auth: httpx.Auth) -> None:
        self._auth = auth
        self.requires_request_body = auth.requires_request_body
        self.requires_response_body = auth.requires_response_body

    async def async_auth_flow(
        self, request: httpx2.Request
    ) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        body = request.content if self.requires_request_body else None
        original = httpx.Request(
            request.method, str(request.url), headers=request.headers.raw, content=body
        )
        flow = self._auth.async_auth_flow(original)
        try:
            outgoing = await anext(flow)
            while True:
                response = yield self._to_httpx2(outgoing, original, request)
                outgoing = await flow.asend(self._to_httpx(response, outgoing))
        except StopAsyncIteration:
            return
        finally:
            await flow.aclose()

    @staticmethod
    def _to_httpx2(
        outgoing: httpx.Request, original: httpx.Request, request: httpx2.Request
    ) -> httpx2.Request:
        if outgoing is not original:  # a request of the flow itself, such as a token refresh
            return httpx2.Request(
                outgoing.method,
                str(outgoing.url),
                headers=outgoing.headers.raw,
                content=outgoing.read(),
            )
        request.headers = httpx2.Headers(outgoing.headers.raw)
        request.url = httpx2.URL(str(outgoing.url))
        return request

    def _to_httpx(self, response: httpx2.Response, outgoing: httpx.Request) -> httpx.Response:
        # The body is already decoded, so the headers that describe its encoding go.
        headers = [
            (name, value)
            for name, value in response.headers.raw
            if name.lower() not in (b"content-encoding", b"content-length")
        ]
        body = response.content if self.requires_response_body else None
        return httpx.Response(response.status_code, headers=headers, content=body, request=outgoing)
