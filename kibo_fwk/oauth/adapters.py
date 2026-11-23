from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional, Mapping

from typing import cast
from kibo_fwk.oauth.config import OAuthConfig, OAuthMode
from kibo_fwk.oauth.models import JwtClaims
from kibo_fwk.oauth.ports import AuthPort
from kibo_fwk.oauth.obo import acquire_on_behalf_of_token


# ---------------------------------------------------------------------------
# Shared bearer extraction
# ---------------------------------------------------------------------------

_BEARER_SCHEME = "bearer"


def _extract_bearer(headers: Mapping[bytes, bytes]) -> str | None:
    """Extract the raw token from an ``Authorization: Bearer <token>`` header.

    Returns ``None`` if the header is missing, malformed, or not Bearer.
    """
    raw = headers.get(b"authorization") or headers.get(b"Authorization")
    if not raw:
        return None
    try:
        scheme, token = raw.decode("utf-8").split(" ", 1)
    except (ValueError, UnicodeDecodeError):
        return None
    return token if scheme.lower() == _BEARER_SCHEME else None


# ---------------------------------------------------------------------------
# Base adapter (DRY: authenticate + get_user_email shared logic)
# ---------------------------------------------------------------------------


class _BaseAuthAdapter(ABC):
    """Template for AuthPort adapters — handles bearer extraction and caching."""

    def __init__(self, cfg: OAuthConfig) -> None:
        self._cfg = cfg

    async def authenticate(self, headers: Mapping[bytes, bytes]) -> Optional[JwtClaims]:
        token = _extract_bearer(headers)
        if not token:
            return None
        return await self._decode(token)

    @abstractmethod
    async def _decode(self, token: str) -> Optional[JwtClaims]:
        """Decode/validate the raw JWT string. Subclasses implement the strategy."""

    def get_user_email(self, claims: JwtClaims) -> Optional[str]:
        return claims.primary_email()


# ---------------------------------------------------------------------------
# Concrete adapters
# ---------------------------------------------------------------------------


class AzureAuthAdapter(_BaseAuthAdapter):
    """Validates Azure Entra ID JWTs (RS256, JWKS, issuer/audience checks)."""

    async def _decode(self, token: str) -> Optional[JwtClaims]:
        from kibo_fwk.oauth.azure import validate_and_decode

        return await validate_and_decode(token, self._cfg)

    async def acquire_on_behalf_of(
        self, audience: str, *, assertion: str | None = None
    ) -> Optional[str]:
        if not assertion:
            return None
        return await acquire_on_behalf_of_token(self._cfg, assertion, audience)


class LocalAuthAdapter(_BaseAuthAdapter):
    """Decodes JWTs without signature verification (development only)."""

    async def _decode(self, token: str) -> Optional[JwtClaims]:
        from kibo_fwk.oauth.local import decode_without_verify

        return decode_without_verify(token, self._cfg)

    async def acquire_on_behalf_of(
        self, audience: str, *, assertion: str | None = None
    ) -> Optional[str]:
        # In local mode just pass through the existing token (no exchange).
        return assertion


# ---------------------------------------------------------------------------
# Factory (registry instead of if/else chain)
# ---------------------------------------------------------------------------

_ADAPTER_REGISTRY: dict[str, type[_BaseAuthAdapter]] = {
    OAuthMode.AZURE: AzureAuthAdapter,
    OAuthMode.LOCAL: LocalAuthAdapter,
}


def build_auth(cfg: OAuthConfig) -> AuthPort:
    """Build the correct AuthPort adapter for the configured OAuth mode."""
    adapter_cls = _ADAPTER_REGISTRY.get(cfg.mode)
    if adapter_cls is None:
        raise ValueError(
            f"Unknown OAuth mode '{cfg.mode}'. Supported: {', '.join(_ADAPTER_REGISTRY)}"
        )
    return cast(AuthPort, adapter_cls(cfg))
