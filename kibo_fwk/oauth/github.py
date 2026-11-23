"""GitHub como proveedor de SSO (OAuth 2.0 sin OpenID Connect).

GitHub no emite ``id_token`` ni ``nonce``: la identidad se lee de la API con
el ``access_token`` y el email tiene que estar verificado en GitHub. El
``code_challenge`` se envía igualmente (GitHub ignora lo que no soporta) para
que el flujo del producto sea el mismo que con Google o Entra ID.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from kibo_fwk.oauth.providers import SsoError, SsoIdentity, TokenSet

GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_API_URL = "https://api.github.com"
GITHUB_SCOPES: tuple[str, ...] = ("read:user", "user:email")
_API_HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}


@dataclass
class GitHubProvider:
    name: str
    label: str
    client_id: str
    client_secret: str
    scopes: tuple[str, ...] = GITHUB_SCOPES
    transport: httpx.AsyncBaseTransport | None = None

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=timeout, transport=self.transport)

    async def authorize_url(
        self, redirect_uri: str, state: str, nonce: str, code_challenge: str
    ) -> str:
        query = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(self.scopes),
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "allow_signup": "true",
        }
        return f"{GITHUB_AUTHORIZE_URL}?{urlencode(query)}"

    async def exchange_code(self, code: str, redirect_uri: str, code_verifier: str) -> TokenSet:
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        }
        async with self._client(15) as client:
            response = await client.post(
                GITHUB_TOKEN_URL, data=data, headers={"Accept": "application/json"}
            )
        body = response.json() if response.status_code == 200 else {}
        if not body.get("access_token"):
            raise SsoError(f"{self.label} rejected the authorization code")
        return TokenSet(access_token=body["access_token"])

    async def identity(self, tokens: TokenSet, nonce: str) -> SsoIdentity:
        """``nonce`` no aplica en GitHub; el ``state`` ya protege el flujo."""
        if not tokens.access_token:
            raise SsoError(f"{self.label} returned no access_token")
        headers = {**_API_HEADERS, "Authorization": f"Bearer {tokens.access_token}"}
        async with self._client(10) as client:
            user = await _get_json(client, f"{GITHUB_API_URL}/user", headers, self.label)
            emails = await _get_json(client, f"{GITHUB_API_URL}/user/emails", headers, self.label)
        return SsoIdentity(
            self.name,
            str(user["id"]),
            verified_email(emails, self.label),
            user.get("name") or user.get("login"),
            user.get("avatar_url") or None,
        )


async def _get_json(
    client: httpx.AsyncClient, url: str, headers: dict[str, str], label: str
) -> Any:
    response = await client.get(url, headers=headers)
    if response.status_code != 200:
        raise SsoError(f"{label} did not return the user profile")
    return response.json()


def verified_email(emails: list[dict[str, Any]], label: str) -> str:
    """El email primario verificado; si no, cualquier verificado; si no, error."""
    verified = [entry for entry in emails if entry.get("verified")]
    primary = [entry for entry in verified if entry.get("primary")]
    chosen = (primary or verified or [None])[0]
    if chosen is None:
        raise SsoError(f"{label} account has no verified email")
    return str(chosen["email"]).lower()


def github_provider(client_id: str, client_secret: str) -> GitHubProvider:
    return GitHubProvider("github", "GitHub", client_id, client_secret)
