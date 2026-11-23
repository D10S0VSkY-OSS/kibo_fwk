"""``TokenVault``: emisión, carga, rotación y revocación de tokens opacos."""

from __future__ import annotations

import secrets
from collections.abc import Callable

from mcp.server.auth.provider import AccessToken, RefreshToken, TokenError
from mcp.shared.auth import OAuthToken

from kibo_fwk.mcp.authz.models import (
    StoredToken,
    SubjectAccessToken,
    SubjectRefreshToken,
    TokenLifetimes,
    hash_token,
)
from kibo_fwk.mcp.authz.ports import AuthzStore

Clock = Callable[[], float]
ACCESS_PREFIX = "qat_"
REFRESH_PREFIX = "qrt_"


class TokenVault:
    def __init__(self, store: AuthzStore, lifetimes: TokenLifetimes, clock: Clock) -> None:
        self._store = store
        self._lifetimes = lifetimes
        self._clock = clock

    async def issue(
        self,
        client_id: str,
        subject: str,
        scopes: tuple[str, ...],
        resource: str | None,
        family: str,
    ) -> OAuthToken:
        now = self._clock()
        access = ACCESS_PREFIX + secrets.token_urlsafe(32)
        refresh = REFRESH_PREFIX + secrets.token_urlsafe(32)
        expiries = {
            access: ("access", now + self._lifetimes.access_token_seconds),
            refresh: ("refresh", now + self._lifetimes.refresh_token_seconds),
        }
        for value, (kind, expires_at) in expiries.items():
            await self._store.save_token(
                StoredToken(
                    hash_token(value),
                    kind,
                    client_id,
                    subject,
                    scopes,
                    family,
                    expires_at,
                    resource,
                )
            )
        return OAuthToken(
            access_token=access,
            token_type="Bearer",
            expires_in=self._lifetimes.access_token_seconds,
            refresh_token=refresh,
            scope=" ".join(scopes),
        )

    async def load_access(self, token: str) -> AccessToken | None:
        stored = await self._store.get_token(hash_token(token))
        if stored is None or stored.kind != "access" or stored.expires_at < self._clock():
            return None
        return SubjectAccessToken(
            token=token,
            client_id=stored.client_id,
            scopes=list(stored.scopes),
            expires_at=int(stored.expires_at),
            resource=stored.resource,
            subject=stored.subject,
            claims=dict(stored.claims),
        )

    async def load_refresh(self, client_id: str | None, token: str) -> RefreshToken | None:
        """Un refresh ya consumido es señal de robo: cae toda la familia."""
        stored = await self._store.get_token(hash_token(token))
        if stored is None or stored.kind != "refresh" or stored.client_id != client_id:
            return None
        if stored.consumed:
            await self._store.revoke_family(stored.family)
            return None
        if stored.expires_at < self._clock():
            await self._store.delete_token(stored.token_hash)
            return None
        return SubjectRefreshToken(
            token=token,
            client_id=stored.client_id,
            scopes=list(stored.scopes),
            expires_at=int(stored.expires_at),
            resource=stored.resource,
            subject=stored.subject,
        )

    async def rotate(self, refresh_token: RefreshToken, scopes: list[str]) -> OAuthToken:
        if not set(scopes).issubset(refresh_token.scopes):
            raise TokenError("invalid_scope", "requested scopes exceed the grant")
        stored = await self._store.get_token(hash_token(refresh_token.token))
        assert stored is not None  # load_refresh lo cargó justo antes
        stored.consumed = True
        await self._store.save_token(stored)
        return await self.issue(
            stored.client_id,
            stored.subject,
            tuple(scopes or stored.scopes),
            stored.resource,
            stored.family,
        )

    async def revoke(self, token: str) -> None:
        stored = await self._store.get_token(hash_token(token))
        if stored is not None:
            await self._store.revoke_family(stored.family)
