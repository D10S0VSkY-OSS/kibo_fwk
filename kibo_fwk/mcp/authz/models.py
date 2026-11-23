"""Registros que el servidor de autorización persiste a través del puerto."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from mcp.server.auth.provider import AccessToken, AuthorizationCode, RefreshToken

# Re-exported: the store and the server import it from here.
from kibo_fwk.security.tokens import hash_token  # noqa: F401


@dataclass(frozen=True)
class TokenLifetimes:
    authorization_code_seconds: int = 300
    access_token_seconds: int = 600
    refresh_token_seconds: int = 30 * 24 * 3600


@dataclass(frozen=True)
class PendingAuthorization:
    """Petición ``/authorize`` esperando a que la persona inicie sesión."""

    request_id: str
    client_id: str
    redirect_uri: str
    redirect_uri_provided_explicitly: bool
    code_challenge: str
    scopes: tuple[str, ...]
    state: str | None
    resource: str | None
    expires_at: float


@dataclass
class StoredToken:
    """Access o refresh token: ``family`` agrupa todos los emitidos desde el
    mismo código para revocarlos juntos si un refresh se reutiliza."""

    token_hash: str
    kind: str
    client_id: str
    subject: str
    scopes: tuple[str, ...]
    family: str
    expires_at: float
    resource: str | None = None
    consumed: bool = False
    claims: dict[str, str] = field(default_factory=dict)


# El SDK de MCP no siempre lleva ``subject`` (quién autorizó) ni ``resource``
# en el refresh; estas subclases lo garantizan en cualquier versión.
class GrantedCode(AuthorizationCode):
    subject: str = ""


class SubjectAccessToken(AccessToken):
    subject: str = ""
    resource: str | None = None
    claims: dict[str, Any] = {}


class SubjectRefreshToken(RefreshToken):
    subject: str = ""
    resource: str | None = None
