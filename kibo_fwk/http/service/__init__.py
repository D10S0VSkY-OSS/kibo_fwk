"""App factory de servicio: FastAPI con seguridad cerrada por defecto,
envoltura de errores, identificador de petición y sondas de salud.

    app = create_service_app(
        title="orders-api",
        resolver=PrincipalResolver([...]),
        public_surface=PublicSurface.declare({("GET", "/auth/login"): "SSO"}),
        permission_checker=MyPermissionChecker(),
        checks={"database": database.ping},
    )

``/health`` y ``/ready`` se añaden a la superficie pública automáticamente.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI

from kibo_fwk.http.service.errors import (
    ServiceError,
    error_body,
    error_response,
    install_error_handlers,
)
from kibo_fwk.http.service.health import (
    HEALTH_PATH,
    READY_PATH,
    Check,
    build_health_router,
)
from kibo_fwk.http.service.request_id import RequestIdMiddleware, request_id_of
from kibo_fwk.security import PublicRoute, PublicSurface, Resolver, install_guard
from kibo_fwk.security.permissions import PermissionChecker

_PROBES = (
    PublicRoute("GET", HEALTH_PATH, "sonda de vida del proceso"),
    PublicRoute("GET", READY_PATH, "sonda de disponibilidad"),
)


def create_service_app(
    *,
    title: str,
    resolver: Resolver,
    public_surface: PublicSurface,
    permission_checker: PermissionChecker | None = None,
    checks: Mapping[str, Check] | None = None,
    report_url: str | None = None,
    **fastapi_kwargs: Any,
) -> FastAPI:
    app = FastAPI(title=title, **fastapi_kwargs)
    surface = PublicSurface((*public_surface.routes, *_PROBES))
    install_error_handlers(app, report_url=report_url)
    install_guard(app, resolver, surface, permission_checker=permission_checker)
    app.add_middleware(RequestIdMiddleware)
    app.include_router(build_health_router(checks))
    return app


__all__ = [
    "Check",
    "RequestIdMiddleware",
    "ServiceError",
    "build_health_router",
    "create_service_app",
    "error_body",
    "error_response",
    "install_error_handlers",
    "request_id_of",
]
