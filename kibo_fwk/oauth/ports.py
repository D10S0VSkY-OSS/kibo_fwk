from __future__ import annotations

from typing import Protocol, Optional, Mapping

from kibo_fwk.oauth.models import JwtClaims


class AuthPort(Protocol):
    """Authentication port to validate/decode an incoming bearer token."""

    async def authenticate(self, headers: Mapping[bytes, bytes]) -> Optional[JwtClaims]:
        """Validate/Decode Authorization header and return claims or None (unauthenticated)."""
        ...

    def get_user_email(self, claims: JwtClaims) -> Optional[str]:
        """Extract preferred user email from claims."""
        ...

    async def acquire_on_behalf_of(
        self, audience: str, *, assertion: Optional[str] = None
    ) -> Optional[str]:
        """Acquire downstream access token (OBO) for the given audience/resource."""
        ...
