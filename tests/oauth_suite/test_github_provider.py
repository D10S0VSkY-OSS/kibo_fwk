from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from kibo_fwk.oauth.github import GitHubProvider, github_provider, verified_email
from kibo_fwk.oauth.providers import (
    OidcProvider,
    SsoError,
    TokenSet,
    providers_from_credentials,
)

USER = {"id": 42, "login": "octo", "name": "Octo Cat", "avatar_url": "https://a/x.png"}
EMAILS = [
    {"email": "OLD@example.com", "primary": False, "verified": True},
    {"email": "Octo@example.com", "primary": True, "verified": True},
]


def _provider(handler) -> GitHubProvider:
    return GitHubProvider(
        "github", "GitHub", "cid", "secret", transport=httpx.MockTransport(handler)
    )


def _api(user=USER, emails=EMAILS, token_status=200, user_status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            return httpx.Response(token_status, json={"access_token": "gho_x"})
        if request.url.path == "/user":
            return httpx.Response(user_status, json=user)
        return httpx.Response(200, json=emails)

    return handler


async def test_authorize_url_carries_state_scopes_and_pkce() -> None:
    url = await _provider(_api()).authorize_url("https://app/cb", "st", "nn", "chal")
    query = parse_qs(urlsplit(url).query)
    assert urlsplit(url).netloc == "github.com"
    assert query["state"] == ["st"] and query["code_challenge"] == ["chal"]
    assert query["scope"] == ["read:user user:email"]
    assert "nonce" not in query


async def test_exchange_code_reads_access_token() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        assert request.headers["accept"] == "application/json"
        return httpx.Response(200, json={"access_token": "gho_x", "scope": ""})

    tokens = await _provider(handler).exchange_code("c", "https://app/cb", "ver")
    assert tokens == TokenSet(access_token="gho_x")
    assert seen["code_verifier"] == "ver" and seen["client_secret"] == "secret"


@pytest.mark.parametrize(
    "response",
    [httpx.Response(400, json={"error": "bad"}), httpx.Response(200, json={})],
)
async def test_exchange_code_failures_raise(response: httpx.Response) -> None:
    with pytest.raises(SsoError):
        await _provider(lambda request: response).exchange_code("c", "https://app/cb", "ver")


async def test_identity_prefers_primary_verified_email() -> None:
    identity = await _provider(_api()).identity(TokenSet(access_token="gho_x"), "")
    assert (identity.provider, identity.subject) == ("github", "42")
    assert identity.email == "octo@example.com"
    assert identity.display_name == "Octo Cat" and identity.picture == "https://a/x.png"


async def test_identity_falls_back_to_login_and_any_verified_email() -> None:
    user = {"id": 7, "login": "octo", "name": None, "avatar_url": ""}
    emails = [{"email": "second@example.com", "primary": False, "verified": True}]
    identity = await _provider(_api(user, emails)).identity(TokenSet(access_token="gho_x"), "")
    assert identity.display_name == "octo" and identity.picture is None
    assert identity.email == "second@example.com"


async def test_identity_requires_access_token_and_verified_email() -> None:
    provider = _provider(_api(emails=[{"email": "x@y", "verified": False}]))
    with pytest.raises(SsoError, match="no access_token"):
        await provider.identity(TokenSet(), "")
    with pytest.raises(SsoError, match="no verified email"):
        await provider.identity(TokenSet(access_token="gho_x"), "")


async def test_identity_fails_when_profile_is_unavailable() -> None:
    provider = _provider(_api(user_status=401))
    with pytest.raises(SsoError, match="user profile"):
        await provider.identity(TokenSet(access_token="gho_x"), "")


def test_verified_email_helper_lowercases() -> None:
    assert verified_email(EMAILS, "GitHub") == "octo@example.com"


def test_catalog_includes_github_with_credentials() -> None:
    catalog = providers_from_credentials(google=("g", "s"), github=("gh", "ghs"))
    assert isinstance(catalog["github"], GitHubProvider)
    assert isinstance(catalog["google"], OidcProvider)
    assert providers_from_credentials(github=("", "")) == {}
    assert github_provider("a", "b").label == "GitHub"


async def test_oidc_identity_requires_id_token() -> None:
    provider = OidcProvider("google", "Google", "https://idp", "cid", "sec")
    with pytest.raises(SsoError, match="no id_token"):
        await provider.identity(TokenSet(access_token="x"), "nonce")


async def test_oidc_identity_delegates_to_id_token_validation(monkeypatch) -> None:
    provider = OidcProvider("google", "Google", "https://idp", "cid", "sec")

    async def fake(id_token: str, nonce: str):
        return (id_token, nonce)

    monkeypatch.setattr(provider, "identity_from_id_token", fake)
    assert await provider.identity(TokenSet(id_token="idt"), "nn") == ("idt", "nn")
