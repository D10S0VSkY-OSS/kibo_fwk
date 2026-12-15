"""Dependencias FastAPI: ``Security(current_principal, scopes=[...])``.

Los scopes son permisos del catálogo (``dashboards:read``); quedan en OpenAPI
y se comprueban con el ``PermissionChecker`` configurado. ``require_kinds`` acota
qué clases de principal admite un endpoint (una clave interna no entra en rutas de personas).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2AuthorizationCodeBearer, SecurityScopes

from kibo_fwk.security.guard import PRINCIPAL_STATE_KEY
from kibo_fwk.security.permissions import PermissionChecker
from kibo_fwk.security.principal import Principal, PrincipalKind
from kibo_fwk.security.resolvers import SecurityError

# Esquema OAuth2 solo para que OpenAPI pinte candado y scopes; la credencial
# real la resuelve la guardia (bearer, cookie opaca, claves).
oauth2_scheme = OAuth2AuthorizationCodeBearer(
    authorizationUrl="/auth/sso/start",
    tokenUrl="/auth/token",
    scheme_name="KiboSession",
    auto_error=False,
)

PERSON_KINDS: tuple[PrincipalKind, ...] = ("user", "pat")


def _problem(error: SecurityError) -> HTTPException:
    return HTTPException(error.status, {"code": error.code, "message": error.message})


def principal_of(request: Request) -> Principal:
    """El principal que dejó la guardia; 401 si la ruta se sirvió sin ella."""
    principal = getattr(request.state, PRINCIPAL_STATE_KEY, None)
    if principal is None:
        raise HTTPException(401, {"code": "UNAUTHENTICATED", "message": "authentication required"})
    return principal


async def current_principal(
    request: Request,
    scopes: SecurityScopes,
    _token: Annotated[str | None, Depends(oauth2_scheme)] = None,
) -> Principal:
    """Principal autenticado con todos los ``scopes`` (permisos) pedidos.

    Sin scopes basta con estar autenticado. Los principales de máquina no
    tienen permisos de catálogo: si el endpoint pide scopes, se rechazan (403).
    """
    principal = principal_of(request)
    if not scopes.scopes:
        return principal
    if principal.is_machine:
        raise HTTPException(
            403,
            {"code": "FORBIDDEN", "message": "machine principals have no permissions"},
        )
    checker: PermissionChecker | None = getattr(request.app.state, "permission_checker", None)
    if checker is None:
        raise HTTPException(
            503,
            {"code": "PERMISSIONS_NOT_CONFIGURED", "message": "no permission checker"},
        )
    try:
        allowed = await checker.allows(principal, request, scopes.scopes)
    except SecurityError as error:
        raise _problem(error) from error
    if not allowed:
        raise HTTPException(
            403,
            {
                "code": "FORBIDDEN",
                "message": f"missing permission: {' '.join(scopes.scopes)}",
            },
        )
    return principal


def require_kinds(*kinds: PrincipalKind):
    """Dependencia que solo admite las clases de principal indicadas."""

    def dependency(
        principal: Annotated[Principal, Depends(current_principal)],
    ) -> Principal:
        if principal.kind not in kinds:
            raise HTTPException(
                403,
                {
                    "code": "FORBIDDEN",
                    "message": f"{principal.kind} principals not allowed",
                },
            )
        return principal

    return dependency


require_person = require_kinds(*PERSON_KINDS)
require_internal = require_kinds("internal")
require_service = require_kinds("service", "user")
