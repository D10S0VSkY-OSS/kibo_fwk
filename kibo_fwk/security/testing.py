"""``assert_public_surface``: la superficie pública es una lista cerrada.

Recorre todas las rutas de la app (también las de routers incluidos de forma
diferida, ``_IncludedRouter`` en FastAPI ≥ 0.140), llama a cada una sin
credenciales y exige 401 fuera de la lista pública; además la lista no puede
tener entradas huérfanas. Úsalo en un test de cada producto.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from typing import Any, cast
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.routing import APIRoute

from kibo_fwk.security.guard import PublicSurface

_SKIP_METHODS = frozenset({"HEAD", "OPTIONS"})


def route_table(app: FastAPI) -> list[tuple[str, str]]:
    """Pares (método, plantilla) de toda la API publicada."""
    return [
        (method, route.path)
        for route in _effective_routes(app)
        for method in sorted(set(route.methods) - _SKIP_METHODS)
    ]


def _effective_routes(app: FastAPI) -> Iterator[Any]:
    for route in app.routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "effective_route_contexts"):
            yield from cast(Any, route).effective_route_contexts()


def concrete_path(template: str) -> str:
    return re.sub(r"\{[^}]+\}", str(uuid4()), template)


async def anonymous_statuses(
    app: FastAPI, routes: Iterable[tuple[str, str]]
) -> dict[tuple[str, str], int]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://public-surface") as client:
        return {
            (method, path): (await client.request(method, concrete_path(path))).status_code
            for method, path in routes
        }


async def assert_public_surface(
    app: FastAPI,
    public: PublicSurface | set[tuple[str, str]],
    *,
    minimum_routes: int = 1,
) -> None:
    """Falla si una ruta fuera de ``public`` responde distinto de 401 sin
    credenciales, si una pública responde 401, o si ``public`` lista rutas
    que ya no existen."""
    allowed = public.as_set() if isinstance(public, PublicSurface) else set(public)
    routes = route_table(app)
    assert len(routes) >= minimum_routes, f"solo {len(routes)} rutas; ¿app sin routers?"
    stale = sorted(f"{m} {p}" for (m, p) in allowed if (m, p) not in set(routes))
    assert stale == [], f"En la superficie pública pero ya no existen: {stale}"
    statuses = await anonymous_statuses(app, routes)
    leaks = sorted(
        f"{m} {p} -> {s}" for (m, p), s in statuses.items() if (m, p) not in allowed and s != 401
    )
    assert leaks == [], (
        f"Rutas fuera de la superficie pública que no responden 401 sin credenciales: {leaks}"
    )
    closed = sorted(f"{m} {p}" for (m, p), s in statuses.items() if (m, p) in allowed and s == 401)
    assert closed == [], f"Rutas declaradas públicas que exigen credenciales: {closed}"
