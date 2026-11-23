"""Servidor de autorización OAuth 2.1 para servidores MCP.

Sobre ``fastmcp.server.auth.OAuthProvider`` (metadatos RFC 8414 y 9728,
registro dinámico RFC 7591, PKCE obligatorio, indicadores de recurso RFC
8707) añade lo que fastmcp deja al producto: dónde viven clientes, códigos y
tokens (:class:`AuthzStore`), cómo se autentica la persona (redirección a la
pantalla de login del producto y :meth:`complete_authorization` al volver),
tokens opacos guardados por hash, access tokens cortos y refresh rotativo con
detección de reutilización (se revoca toda la familia).

Requiere ``kibo_fwk[mcp]``.
"""

from kibo_fwk.mcp.authz.memory import InMemoryAuthzStore
from kibo_fwk.mcp.authz.models import (
    PendingAuthorization,
    StoredToken,
    TokenLifetimes,
    hash_token,
)
from kibo_fwk.mcp.authz.ports import AuthzStore
from kibo_fwk.mcp.authz.server import KiboAuthorizationServer

__all__ = [
    "AuthzStore",
    "InMemoryAuthzStore",
    "PendingAuthorization",
    "KiboAuthorizationServer",
    "StoredToken",
    "TokenLifetimes",
    "hash_token",
]
