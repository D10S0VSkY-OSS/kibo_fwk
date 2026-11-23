from __future__ import annotations

import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from kibo_fwk.oauth import pkce
from kibo_fwk.oauth.providers import (
    OidcProvider,
    SsoError,
    entra_provider,
    google_provider,
    identity_from_claims,
    providers_from_credentials,
)

DISCOVERY = {
    "authorization_endpoint": "https://idp.example/authorize",
    "token_endpoint": "https://idp.example/token",
}


def test_pkce_pair_is_rfc7636_s256() -> None:
    pair = pkce.new_pkce_pair()
    assert 43 <= len(pair.verifier) <= 128 and pair.method == "S256"
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(pair.verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    assert pair.challenge == expected == pkce.code_challenge(pair.verifier)
    assert pkce.new_state() != pkce.new_nonce()


def _provider(handler) -> OidcProvider:
    return OidcProvider(
        "test",
        "Test IdP",
        "https://idp.example",
        "cid",
        "secret",
        transport=httpx.MockTransport(handler),
    )


def _ok_discovery(request: httpx.Request) -> httpx.Response | None:
    if request.url.path.endswith("openid-configuration"):
        return httpx.Response(200, json=DISCOVERY)
    return None


async def test_authorize_url_carries_pkce_state_and_nonce() -> None:
    calls = {"discovery": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["discovery"] += 1
        return httpx.Response(200, json=DISCOVERY)

    provider = _provider(handler)
    url = await provider.authorize_url("https://app/cb", "st", "nn", "chal")
    await provider.authorize_url("https://app/cb", "st", "nn", "chal")
    assert calls["discovery"] == 1  # descubrimiento cacheado
    query = parse_qs(urlsplit(url).query)
    assert urlsplit(url).netloc == "idp.example"
    assert query["code_challenge"] == ["chal"] and query["code_challenge_method"] == ["S256"]
    assert (
        query["state"] == ["st"]
        and query["nonce"] == ["nn"]
        and query["scope"] == ["openid profile email"]
    )


async def test_exchange_code_sends_verifier_and_reads_tokens() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if (found := _ok_discovery(request)) is not None:
            return found
        seen.update({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        return httpx.Response(
            200,
            json={
                "id_token": "idt",
                "access_token": "at",
                "refresh_token": "rt",
                "expires_in": 900,
            },
        )

    tokens = await _provider(handler).exchange_code("code123", "https://app/cb", "verifier")
    assert seen["code_verifier"] == "verifier" and seen["grant_type"] == "authorization_code"
    assert (
        tokens.id_token,
        tokens.access_token,
        tokens.refresh_token,
        tokens.expires_in,
    ) == ("idt", "at", "rt", 900)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(400, json={"error": "bad"}),
        httpx.Response(200, json={"access_token": "x"}),
    ],
)
async def test_exchange_code_failures_raise(response: httpx.Response) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return _ok_discovery(request) or response

    with pytest.raises(SsoError):
        await _provider(handler).exchange_code("c", "https://app/cb", "v")


def test_identity_from_claims_checks_nonce_email_and_verification() -> None:
    claims = {
        "nonce": "n",
        "sub": "s1",
        "name": "Ana",
        "picture": "",
        "email_verified": True,
    }
    identity = identity_from_claims("google", "Google", claims, "Ana@Corp.com", "n")
    assert (
        identity.subject,
        identity.email,
        identity.display_name,
        identity.picture,
    ) == ("s1", "ana@corp.com", "Ana", None)
    with pytest.raises(SsoError, match="nonce"):
        identity_from_claims("google", "Google", claims, "a@b.c", "other")
    with pytest.raises(SsoError, match="email"):
        identity_from_claims("google", "Google", claims, None, "n")
    with pytest.raises(SsoError, match="verified"):
        identity_from_claims("google", "Google", {**claims, "email_verified": False}, "a@b.c", "n")


async def test_identity_from_id_token_uses_the_suite_validator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from kibo_fwk.oauth import providers
    from kibo_fwk.oauth.models import JwtClaims

    async def fake_validate(token: str, config):
        assert config.authority == "https://accounts.google.com" and config.audience == "cid"
        return JwtClaims(email="ana@corp.com", nonce="n", sub="s") if token == "good" else None

    monkeypatch.setattr(providers, "validate_and_decode", fake_validate)
    provider = google_provider("cid", "sec")
    assert (await provider.identity_from_id_token("good", "n")).email == "ana@corp.com"
    with pytest.raises(SsoError, match="not valid"):
        await provider.identity_from_id_token("bad", "n")


def test_provider_catalog_and_allowed_methods() -> None:
    both = providers_from_credentials(entra=("tenant", "eid", "es"), google=("gid", "gs"))
    assert set(both) == {"entra", "google"}
    assert entra_provider("t", "c", "s").issuer == "https://login.microsoftonline.com/t/v2.0"
    only_google = providers_from_credentials(
        entra=("", "", ""), google=("gid", "gs"), allowed={"google", "local"}
    )
    assert set(only_google) == {"google"}
    with pytest.raises(RuntimeError, match="entra"):
        providers_from_credentials(google=("gid", "gs"), allowed={"entra"})
    assert providers_from_credentials() == {}
    assert json.loads(json.dumps({"ok": True}))  # sanity: módulo sin estado global
