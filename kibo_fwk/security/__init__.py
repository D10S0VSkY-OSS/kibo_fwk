"""Seguridad por defecto para servicios FastAPI.

- :class:`FailClosedGuard`: middleware ASGI; fuera de la :class:`PublicSurface`
  declarada, sin principal no hay router (401), y un fallo de la propia
  infraestructura (clave interna sin configurar, autorizador caído) es 503.
- :func:`current_principal`: ``Security(current_principal, scopes=[...])`` en
  cada endpoint; los scopes son permisos del catálogo y se comprueban con
  el :class:`PermissionChecker` que aporta cada servicio.
- Resolutores para bearer OAuth, cookie de sesión opaca, clave interna y
  clave de servicio; los productos añaden los suyos (PAT) con el mismo protocolo.
- :mod:`kibo_fwk.security.testing`: ``assert_public_surface`` para que la
  superficie pública sea una lista cerrada verificada por tests.
"""

from kibo_fwk.security.dependencies import (
    current_principal,
    oauth2_scheme,
    principal_of,
    require_internal,
    require_kinds,
    require_person,
    require_service,
)
from kibo_fwk.security.guard import (
    FailClosedGuard,
    PublicRoute,
    PublicSurface,
    install_guard,
)
from kibo_fwk.security.permissions import PermissionChecker
from kibo_fwk.security.principal import Principal, PrincipalKind
from kibo_fwk.security.resolvers import (
    BearerResolver,
    InternalKeyResolver,
    PrincipalResolver,
    Resolver,
    SecurityError,
    ServiceKeyResolver,
    SessionCookieResolver,
)

from kibo_fwk.security.tokens import hash_token

__all__ = [
    "hash_token",
    "BearerResolver",
    "FailClosedGuard",
    "InternalKeyResolver",
    "PermissionChecker",
    "Principal",
    "PrincipalKind",
    "PrincipalResolver",
    "PublicRoute",
    "PublicSurface",
    "Resolver",
    "SecurityError",
    "ServiceKeyResolver",
    "SessionCookieResolver",
    "current_principal",
    "install_guard",
    "oauth2_scheme",
    "principal_of",
    "require_internal",
    "require_kinds",
    "require_person",
    "require_service",
]
