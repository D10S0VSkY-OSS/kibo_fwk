"""Proveedores de SSO: Google y Microsoft Entra ID (OpenID
Connect) y GitHub (OAuth 2.0, en :mod:`kibo_fwk.oauth.github`).

Flujo de código de autorización con PKCE, ``state`` y ``nonce``; el
``id_token`` se valida con la misma verificación RS256 + descubrimiento de
``kibo_fwk.oauth.azure``. Todos cumplen :class:`SsoProvider`, así que un
producto guarda un ``dict[str, SsoProvider]`` sin distinguir protocolos.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx

from kibo_fwk.oauth.azure import validate_and_decode
from kibo_fwk.oauth.config import OAuthConfig

GOOGLE_ISSUER = "https://accounts.google.com"
DEFAULT_SCOPES: tuple[str, ...] = ("openid", "profile", "email")


class SsoError(Exception):
    """El IdP rechazó el flujo o devolvió algo inutilizable; nunca se degrada."""


@dataclass(frozen=True)
class SsoIdentity:
    provider: str
    subject: str
    email: str
    display_name: str | None = None
    picture: str | None = None


@dataclass(frozen=True)
class TokenSet:
    id_token: str | None = None
    access_token: str | None = None
    refresh_token: str | None = None
    expires_in: int | None = None


class SsoProvider(Protocol):
    """Lo que un producto necesita de cualquier proveedor de SSO."""

    name: str
    label: str

    async def authorize_url(
        self, redirect_uri: str, state: str, nonce: str, code_challenge: str
    ) -> str: ...

    async def exchange_code(self, code: str, redirect_uri: str, code_verifier: str) -> TokenSet: ...

    async def identity(self, tokens: TokenSet, nonce: str) -> SsoIdentity: ...


@dataclass
class OidcProvider:
    name: str
    label: str
    issuer: str
    client_id: str
    client_secret: str
    scopes: tuple[str, ...] = DEFAULT_SCOPES
    transport: httpx.AsyncBaseTransport | None = None
    _discovery: dict[str, Any] | None = field(default=None, init=False, repr=False)

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, transport=self.transport)

    async def discovery(self) -> dict[str, Any]:
        if self._discovery is None:
            async with self._client(10) as client:
                response = await client.get(
                    f"{self.issuer.rstrip('/')}/.well-known/openid-configuration"
                )
                response.raise_for_status()
                self._discovery = response.json()
        return self._discovery

    async def authorize_url(
        self, redirect_uri: str, state: str, nonce: str, code_challenge: str
    ) -> str:
        discovery = await self.discovery()
        query = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "response_mode": "query",
            "scope": " ".join(self.scopes),
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{discovery['authorization_endpoint']}?{urlencode(query)}"

    async def exchange_code(self, code: str, redirect_uri: str, code_verifier: str) -> TokenSet:
        discovery = await self.discovery()
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code_verifier": code_verifier,
        }
        async with self._client(15) as client:
            response = await client.post(discovery["token_endpoint"], data=data)
        if response.status_code != 200:
            raise SsoError(f"{self.label} rejected the authorization code")
        body = response.json()
        if not body.get("id_token"):
            raise SsoError(f"{self.label} returned no id_token")
        return TokenSet(
            body["id_token"],
            body.get("access_token"),
            body.get("refresh_token"),
            body.get("expires_in"),
        )

    async def identity(self, tokens: TokenSet, nonce: str) -> SsoIdentity:
        """La identidad sale del ``id_token`` validado contra el emisor."""
        if not tokens.id_token:
            raise SsoError(f"{self.label} returned no id_token")
        return await self.identity_from_id_token(tokens.id_token, nonce)

    async def identity_from_id_token(self, id_token: str, nonce: str) -> SsoIdentity:
        config = OAuthConfig.model_validate(
            {
                "KIBO_OAUTH_ENABLED": True,
                "KIBO_OAUTH_MODE": "azure",
                "KIBO_OAUTH_AUTHORITY": self.issuer,
                "KIBO_OAUTH_AUDIENCE": self.client_id,
            }
        )
        claims = await validate_and_decode(id_token, config)
        if claims is None:
            raise SsoError(f"{self.label} id_token is not valid for this application")
        return identity_from_claims(
            self.name, self.label, claims.model_dump(), claims.primary_email(), nonce
        )


def identity_from_claims(
    provider: str, label: str, claims: Mapping[str, Any], email: str | None, nonce: str
) -> SsoIdentity:
    if claims.get("nonce") != nonce:
        raise SsoError("SSO nonce mismatch")
    if not email:
        raise SsoError(f"{label} did not return an email")
    if claims.get("email_verified") is False:
        raise SsoError(f"{label} email is not verified")
    subject = str(claims.get("oid") or claims.get("sub") or "")
    return SsoIdentity(
        provider,
        subject,
        email.lower(),
        claims.get("name"),
        claims.get("picture") or None,
    )


def google_provider(client_id: str, client_secret: str) -> OidcProvider:
    return OidcProvider("google", "Google", GOOGLE_ISSUER, client_id, client_secret)


def entra_provider(tenant_id: str, client_id: str, client_secret: str) -> OidcProvider:
    issuer = f"https://login.microsoftonline.com/{tenant_id}/v2.0"
    return OidcProvider("entra", "Microsoft Entra ID", issuer, client_id, client_secret)


def providers_from_credentials(
    *,
    entra: tuple[str, str, str] | None = None,
    google: tuple[str, str] | None = None,
    github: tuple[str, str] | None = None,
    allowed: Iterable[str] | None = None,
) -> dict[str, SsoProvider]:
    """Catálogo de proveedores con credenciales. Con ``allowed`` (métodos de
    acceso pedidos explícitamente; ``local`` se ignora) solo esos, y si a uno
    le faltan credenciales se falla al arrancar en vez de levantarse sin él."""
    catalog: dict[str, SsoProvider] = {}
    if entra and entra[0] and entra[1]:
        catalog["entra"] = entra_provider(*entra)
    if google and google[0]:
        catalog["google"] = google_provider(*google)
    if github and github[0]:
        from kibo_fwk.oauth.github import github_provider

        catalog["github"] = github_provider(*github)
    if allowed is None:
        return catalog
    wanted = {name for name in allowed if name != "local"}
    missing = sorted(wanted - catalog.keys())
    if missing:
        raise RuntimeError(f"login methods {missing} requested but their credentials are missing")
    return {name: provider for name, provider in catalog.items() if name in wanted}
