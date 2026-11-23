"""Sondas de vida y disponibilidad sin configuración dentro.

``/health`` responde ``{"status": "ok"}`` si el proceso atiende; ``/ready``
ejecuta los ``checks`` con nombre (funciones sync o async que devuelven
``bool``) y responde 200 o 503 con el resultado de cada uno, nada más.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Mapping

from fastapi import APIRouter
from starlette.responses import JSONResponse

Check = Callable[[], bool | Awaitable[bool]]
HEALTH_PATH = "/health"
READY_PATH = "/ready"


async def run_checks(checks: Mapping[str, Check]) -> dict[str, bool]:
    results: dict[str, bool] = {}
    for name, check in checks.items():
        try:
            outcome = check()
            results[name] = bool(await outcome) if inspect.isawaitable(outcome) else bool(outcome)
        except Exception:  # noqa: BLE001 — una sonda rota es "no listo", no un 500
            results[name] = False
    return results


def build_health_router(checks: Mapping[str, Check] | None = None) -> APIRouter:
    router = APIRouter(tags=["health"])
    named_checks = dict(checks or {})

    @router.get(HEALTH_PATH, include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @router.get(READY_PATH, include_in_schema=False)
    async def ready() -> JSONResponse:
        results = await run_checks(named_checks)
        healthy = all(results.values())
        body = {"status": "ok" if healthy else "degraded", "checks": results}
        return JSONResponse(body, status_code=200 if healthy else 503)

    return router
