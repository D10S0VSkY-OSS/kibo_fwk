"""``KiboAuthorizationServer``: el ``OAuthProvider`` de fastmcp con
persistencia por puerto, login del producto y refresh rotativo."""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from urllib.parse import urlencode

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl

from fastmcp.server.auth import OAuthProvider
from fastmcp.server.auth.auth import ClientRegistrationOptions, RevocationOptions
from kibo_fwk.mcp.authz.models import (
    GrantedCode,
    PendingAuthorization,
    TokenLifetimes,
    hash_token,
)
from kibo_fwk.mcp.authz.ports import AuthzStore
from kibo_fwk.mcp.authz.tokens import TokenVault

Clock = Callable[[], float]
PENDING_SECONDS = 600


class KiboAuthorizationServer(OAuthProvider):
    """``login_url`` es la pantalla del producto: recibe ``?authz=<request_id>``
    y, con la persona autenticada, llama a :meth:`complete_authorization`."""

    def __init__(
        self,
        *,
        base_url: str,
        login_url: str,
        store: AuthzStore,
        valid_scopes: list[str],
        lifetimes: TokenLifetimes | None = None,
        clock: Clock = time.time,
        issuer_url: str | None = None,
    ) -> None:
        super().__init__(
            base_url=base_url,
            issuer_url=issuer_url,
            client_registration_options=ClientRegistrationOptions(
                enabled=True, valid_scopes=valid_scopes, default_scopes=valid_scopes
            ),
            revocation_options=RevocationOptions(enabled=True),
            required_scopes=None,
        )
        self._login_url = login_url
        self._store = store
        self._valid_scopes = set(valid_scopes)
        self._lifetimes = lifetimes or TokenLifetimes()
        self._clock = clock
        self._vault = TokenVault(store, self._lifetimes, clock)

    # ── clientes (RFC 7591) ───────────────────────────────────────────────
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return await self._store.get_client(client_id)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        requested = set((client_info.scope or "").split())
        unknown = requested - self._valid_scopes
        if unknown:
            raise ValueError(f"Requested scopes are not valid: {', '.join(sorted(unknown))}")
        await self._store.save_client(client_info)

    # ── autorización ──────────────────────────────────────────────────────
    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        request_id = secrets.token_urlsafe(24)
        await self._store.save_pending(
            PendingAuthorization(
                request_id,
                client.client_id or "",
                str(params.redirect_uri),
                params.redirect_uri_provided_explicitly,
                params.code_challenge,
                tuple(params.scopes or sorted(self._valid_scopes)),
                params.state,
                params.resource,
                self._clock() + PENDING_SECONDS,
            )
        )
        return f"{self._login_url}?{urlencode({'authz': request_id})}"

    async def complete_authorization(self, request_id: str, subject: str) -> str:
        """Tras el login del producto: emite el código y devuelve la URL de
        vuelta al cliente. ``request_id`` caducado o desconocido es error."""
        pending = await self._store.pop_pending(request_id)
        if pending is None or pending.expires_at < self._clock():
            raise AuthorizeError("invalid_request", "authorization request expired")
        code = secrets.token_urlsafe(32)
        await self._store.save_code(
            hash_token(code),
            GrantedCode(
                code=code,
                scopes=list(pending.scopes),
                expires_at=self._clock() + self._lifetimes.authorization_code_seconds,
                client_id=pending.client_id,
                code_challenge=pending.code_challenge,
                redirect_uri=AnyUrl(pending.redirect_uri),
                redirect_uri_provided_explicitly=pending.redirect_uri_provided_explicitly,
                resource=pending.resource,
                subject=subject,
            ),
        )
        return construct_redirect_uri(pending.redirect_uri, code=code, state=pending.state)

    async def deny_authorization(self, request_id: str) -> str | None:
        """La persona rechaza: se avisa al cliente con ``access_denied``."""
        pending = await self._store.pop_pending(request_id)
        if pending is None:
            return None
        return construct_redirect_uri(
            pending.redirect_uri, error="access_denied", state=pending.state
        )

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        code = await self._store.pop_code(hash_token(authorization_code))
        if code is None or code.client_id != client.client_id:
            return None
        return code if code.expires_at >= self._clock() else None

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        family = secrets.token_urlsafe(16)
        return await self._vault.issue(
            client.client_id or "",
            getattr(authorization_code, "subject", ""),
            tuple(authorization_code.scopes),
            authorization_code.resource,
            family,
        )

    # ── tokens: delegados en TokenVault ──────────────────────────────────
    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        return await self._vault.load_refresh(client.client_id, refresh_token)

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        return await self._vault.rotate(refresh_token, scopes)

    async def load_access_token(self, token: str) -> AccessToken | None:
        return await self._vault.load_access(token)

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        await self._vault.revoke(token.token)
