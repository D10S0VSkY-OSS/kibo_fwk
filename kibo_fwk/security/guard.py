"""Guardia ASGI cerrada por defecto: toda petición fuera de la superficie
pública declarada necesita un principal antes de llegar al router."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass

from starlette.requests import HTTPConnection
from starlette.routing import compile_path
from starlette.types import ASGIApp, Receive, Scope, Send

from kibo_fwk.security.resolvers import Resolver, SecurityError

PRINCIPAL_STATE_KEY = "kibo_principal"
_ALWAYS_OPEN_METHODS = frozenset({"OPTIONS"})


@dataclass(frozen=True)
class PublicRoute:
    method: str
    path: str
    reason: str


class PublicSurface:
    """Lista cerrada de (método, plantilla de ruta) con el motivo de cada una."""

    def __init__(self, routes: Iterable[PublicRoute]) -> None:
        self.routes = tuple(routes)
        self._compiled = tuple(
            (route.method.upper(), compile_path(route.path)[0]) for route in self.routes
        )

    @classmethod
    def declare(cls, entries: dict[tuple[str, str], str]) -> PublicSurface:
        return cls(PublicRoute(m, p, reason) for (m, p), reason in entries.items())

    def allows(self, method: str, path: str) -> bool:
        method = method.upper()
        if method in _ALWAYS_OPEN_METHODS:
            return True
        lookup = "GET" if method == "HEAD" else method
        return any(m == lookup and _full_match(regex, path) for m, regex in self._compiled)

    def as_set(self) -> set[tuple[str, str]]:
        return {(route.method.upper(), route.path) for route in self.routes}


def _full_match(regex: re.Pattern[str], path: str) -> bool:
    return regex.match(path) is not None


def problem_response(status: int, code: str, message: str) -> tuple[int, bytes]:
    body = {"error": {"code": code, "message": message, "status": status}}
    return status, json.dumps(body).encode()


class FailClosedGuard:
    """Middleware ASGI. Deja pasar la superficie pública; para el resto resuelve
    el principal y lo deja en ``scope["state"]`` o responde 401/503."""

    def __init__(self, app: ASGIApp, resolver: Resolver, public: PublicSurface) -> None:
        self._app = app
        self._resolver = resolver
        self._public = public

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return
        method = scope.get("method", "GET") if scope["type"] == "http" else "GET"
        if self._public.allows(method, scope["path"]):
            await self._optional_principal(scope)
            await self._app(scope, receive, send)
            return
        try:
            principal = await self._resolver.resolve(HTTPConnection(scope))
        except SecurityError as error:
            await _reject(scope, send, error.status, error.code, error.message)
            return
        if principal is None:
            await _reject(scope, send, 401, "UNAUTHENTICATED", "authentication required")
            return
        scope.setdefault("state", {})[PRINCIPAL_STATE_KEY] = principal
        await self._app(scope, receive, send)

    async def _optional_principal(self, scope: Scope) -> None:
        """En la superficie pública la identidad es opcional: si viene y es
        válida se deja en el scope (p. ej. para redirigir a quien ya tiene
        sesión); si falta o falla, la ruta se sirve igual."""
        try:
            principal = await self._resolver.resolve(HTTPConnection(scope))
        except SecurityError:
            return
        if principal is not None:
            scope.setdefault("state", {})[PRINCIPAL_STATE_KEY] = principal


async def _reject(scope: Scope, send: Send, status: int, code: str, message: str) -> None:
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 1008, "reason": code})
        return
    status, body = problem_response(status, code, message)
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
    ]
    if status == 401:
        headers.append((b"www-authenticate", b"Bearer"))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def install_guard(
    app, resolver: Resolver, public: PublicSurface, *, permission_checker=None
) -> None:
    """Monta la guardia en una app FastAPI/Starlette y deja la superficie
    pública y el comprobador de permisos en ``app.state`` para las dependencias
    y para ``assert_public_surface``."""
    app.add_middleware(FailClosedGuard, resolver=resolver, public=public)
    app.state.public_surface = public
    app.state.principal_resolver = resolver
    if permission_checker is not None:
        app.state.permission_checker = permission_checker
