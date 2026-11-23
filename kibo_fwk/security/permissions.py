"""Comprobación de permisos (``recurso:acción``): el contrato que usa ``current_principal``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from starlette.requests import Request

from kibo_fwk.security.principal import Principal


class PermissionChecker(Protocol):
    """Decide si ``principal`` tiene todos los ``permissions`` en esta petición.

    Debe ser fail-closed: ante un fallo del sistema de autorización, lanzar
    ``SecurityError(503, ...)`` en vez de devolver ``True``."""

    async def allows(
        self, principal: Principal, request: Request, permissions: Sequence[str]
    ) -> bool: ...
