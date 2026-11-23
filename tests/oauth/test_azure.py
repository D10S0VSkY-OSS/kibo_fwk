"""Tests for kibo_fwk.oauth.azure — JWT parsing, claim checking, JWKS, RS256."""

from __future__ import annotations

import base64
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.hazmat.backends import default_backend

from kibo_fwk.oauth.config import OAuthConfig, OAuthMode
from kibo_fwk.oauth.azure import (
    _b64url_decode,
    _check_claims,
    _fetch_oidc_config,
    _fetch_jwks,
    _fetch_signing_key,
    _parse_jwt,
    _verify_rs256,
    _OIDC_CACHE,
    _JWKS_CACHE,
    validate_and_decode,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _make_token(header: dict, payload: dict, sig: bytes = b"sig") -> str:
    h = _b64url_encode(json.dumps(header).encode())
    p = _b64url_encode(json.dumps(payload).encode())
    s = _b64url_encode(sig)
    return f"{h}.{p}.{s}"


def _cfg(**kw) -> OAuthConfig:
    defaults = {
        "enabled": True,
        "mode": OAuthMode.AZURE,
        "tenant_id": "test-tenant",
        "audience": "api://test",
        "clock_skew_s": 60,
        "jwks_cache_ttl_s": 600,
    }
    defaults.update(kw)
    return OAuthConfig.model_construct(**defaults)


# ---------------------------------------------------------------------------
# _b64url_decode
# ---------------------------------------------------------------------------


def test_b64url_decode_no_padding():
    raw = b"hello"
    encoded = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    assert _b64url_decode(encoded) == raw


# ---------------------------------------------------------------------------
# _parse_jwt
# ---------------------------------------------------------------------------


def test_parse_jwt_valid():
    token = _make_token({"alg": "RS256", "kid": "k1"}, {"sub": "u1"})
    parts = _parse_jwt(token)
    assert parts is not None
    assert parts.header["alg"] == "RS256"
    assert parts.payload["sub"] == "u1"


def test_parse_jwt_too_few_segments():
    assert _parse_jwt("only.two") is None


def test_parse_jwt_too_many_segments():
    assert _parse_jwt("a.b.c.d") is None


# ---------------------------------------------------------------------------
# _check_claims
# ---------------------------------------------------------------------------


def test_check_claims_valid():
    now = time.time()
    payload = {
        "iss": "https://login.microsoftonline.com/test-tenant/v2.0",
        "aud": "api://test",
        "nbf": now - 10,
        "exp": now + 3600,
    }
    cfg = _cfg()
    assert _check_claims(payload, cfg.issuer(), cfg) is True


def test_check_claims_wrong_issuer():
    payload = {"iss": "https://wrong.example.com", "aud": "api://test"}
    cfg = _cfg()
    assert _check_claims(payload, cfg.issuer(), cfg) is False


def test_check_claims_wrong_audience():
    issuer = "https://login.microsoftonline.com/test-tenant/v2.0"
    payload = {"iss": issuer, "aud": "wrong-audience"}
    cfg = _cfg()
    assert _check_claims(payload, issuer, cfg) is False


def test_check_claims_expired():
    issuer = "https://login.microsoftonline.com/test-tenant/v2.0"
    payload = {"iss": issuer, "aud": "api://test", "exp": time.time() - 3600}
    cfg = _cfg(clock_skew_s=0)
    assert _check_claims(payload, issuer, cfg) is False


def test_check_claims_not_before_future():
    issuer = "https://login.microsoftonline.com/test-tenant/v2.0"
    payload = {"iss": issuer, "aud": "api://test", "nbf": time.time() + 9999}
    cfg = _cfg(clock_skew_s=0)
    assert _check_claims(payload, issuer, cfg) is False


def test_check_claims_no_audience_required():
    issuer = "https://login.microsoftonline.com/test-tenant/v2.0"
    payload = {"iss": issuer}
    cfg = _cfg(audience=None)
    assert _check_claims(payload, issuer, cfg) is True


# ---------------------------------------------------------------------------
# _fetch_oidc_config / _fetch_jwks (mock httpx)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _clear_caches():
    _OIDC_CACHE.clear()
    _JWKS_CACHE.clear()
    yield
    _OIDC_CACHE.clear()
    _JWKS_CACHE.clear()


@pytest.mark.asyncio
async def test_fetch_oidc_config_caches():
    oidc_data = {"jwks_uri": "https://login.example.com/keys"}
    mock_resp = MagicMock()
    mock_resp.json.return_value = oidc_data
    mock_resp.raise_for_status = MagicMock()

    mock_client = AsyncMock()
    mock_client.get.return_value = mock_resp

    with patch("kibo_fwk.oauth.azure.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        result1 = await _fetch_oidc_config("https://issuer")
        result2 = await _fetch_oidc_config("https://issuer")

    assert result1 == oidc_data
    assert result2 == oidc_data
    # Second call should use cache — only one HTTP request
    assert mock_client.get.call_count == 1


@pytest.mark.asyncio
async def test_fetch_jwks_caches():
    jwks_data = {"keys": [{"kid": "k1", "kty": "RSA", "n": "abc", "e": "AQAB"}]}
    mock_resp = MagicMock()
    mock_resp.json.return_value = jwks_data
    mock_resp.raise_for_status = MagicMock()

    mock_client = AsyncMock()
    mock_client.get.return_value = mock_resp

    with patch("kibo_fwk.oauth.azure.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await _fetch_jwks("https://keys", ttl_s=600)

    assert result == jwks_data


@pytest.mark.asyncio
async def test_fetch_signing_key_found():
    oidc_data = {"jwks_uri": "https://keys"}
    jwks_data = {"keys": [{"kid": "k1", "kty": "RSA", "n": "x", "e": "y"}]}

    mock_resp_oidc = MagicMock()
    mock_resp_oidc.json.return_value = oidc_data
    mock_resp_oidc.raise_for_status = MagicMock()

    mock_resp_jwks = MagicMock()
    mock_resp_jwks.json.return_value = jwks_data
    mock_resp_jwks.raise_for_status = MagicMock()

    mock_client = AsyncMock()
    mock_client.get.side_effect = [mock_resp_oidc, mock_resp_jwks]

    with patch("kibo_fwk.oauth.azure.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        key = await _fetch_signing_key("k1", "https://issuer", ttl_s=600)

    assert key is not None
    assert key["kid"] == "k1"


@pytest.mark.asyncio
async def test_fetch_signing_key_not_found():
    oidc_data = {"jwks_uri": "https://keys"}
    jwks_data = {"keys": [{"kid": "other", "kty": "RSA"}]}

    mock_resp_oidc = MagicMock()
    mock_resp_oidc.json.return_value = oidc_data
    mock_resp_oidc.raise_for_status = MagicMock()

    mock_resp_jwks = MagicMock()
    mock_resp_jwks.json.return_value = jwks_data
    mock_resp_jwks.raise_for_status = MagicMock()

    mock_client = AsyncMock()
    # Tras fallar el kid se recarga el JWKS una vez (rotación de clave): tres GET.
    mock_client.get.side_effect = [mock_resp_oidc, mock_resp_jwks, mock_resp_jwks]

    with patch("kibo_fwk.oauth.azure.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        key = await _fetch_signing_key("missing", "https://issuer", ttl_s=600)

    assert key is None
    assert mock_client.get.await_count == 3


# ---------------------------------------------------------------------------
# _verify_rs256 (with real RSA key pair)
# ---------------------------------------------------------------------------


def _generate_rsa_jwk():
    """Generate a real RSA key pair and return (private_key, jwk_dict)."""
    from cryptography.hazmat.primitives.asymmetric import rsa as rsa_module

    private_key = rsa_module.generate_private_key(65537, 2048, default_backend())
    pub = private_key.public_key().public_numbers()
    n_bytes = pub.n.to_bytes((pub.n.bit_length() + 7) // 8, "big")
    e_bytes = pub.e.to_bytes((pub.e.bit_length() + 7) // 8, "big")
    jwk = {
        "kid": "test-kid",
        "kty": "RSA",
        "n": _b64url_encode(n_bytes),
        "e": _b64url_encode(e_bytes),
    }
    return private_key, jwk


def _sign_rs256(header_b64: str, payload_b64: str, private_key) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    data = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = private_key.sign(data, padding.PKCS1v15(), hashes.SHA256())
    return _b64url_encode(sig)


def test_verify_rs256_valid():
    private_key, jwk = _generate_rsa_jwk()
    header = {"alg": "RS256", "kid": "test-kid"}
    payload = {"sub": "user1"}
    h_b64 = _b64url_encode(json.dumps(header).encode())
    p_b64 = _b64url_encode(json.dumps(payload).encode())
    s_b64 = _sign_rs256(h_b64, p_b64, private_key)
    assert _verify_rs256(h_b64, p_b64, s_b64, jwk) is True


def test_verify_rs256_invalid_signature():
    _, jwk = _generate_rsa_jwk()
    h_b64 = _b64url_encode(b'{"alg":"RS256"}')
    p_b64 = _b64url_encode(b'{"sub":"x"}')
    bad_sig = _b64url_encode(b"not-a-valid-signature")
    assert _verify_rs256(h_b64, p_b64, bad_sig, jwk) is False


# ---------------------------------------------------------------------------
# validate_and_decode (integration, mocked network)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_validate_and_decode_no_issuer():
    cfg = _cfg(tenant_id=None, authority=None)
    result = await validate_and_decode("some.token.here", cfg)
    assert result is None


@pytest.mark.asyncio
async def test_validate_and_decode_bad_token():
    cfg = _cfg()
    result = await validate_and_decode("not-a-jwt", cfg)
    assert result is None


@pytest.mark.asyncio
async def test_validate_and_decode_full_pipeline():
    """End-to-end with real RSA signing, mocked OIDC/JWKS fetches."""
    private_key, jwk = _generate_rsa_jwk()
    jwk["kid"] = "real-kid"

    now = time.time()
    issuer = "https://login.microsoftonline.com/test-tenant/v2.0"
    header = {"alg": "RS256", "kid": "real-kid", "typ": "JWT"}
    payload = {
        "iss": issuer,
        "aud": "api://test",
        "sub": "user@example.com",
        "email": "user@example.com",
        "nbf": now - 10,
        "exp": now + 3600,
    }
    h_b64 = _b64url_encode(json.dumps(header).encode())
    p_b64 = _b64url_encode(json.dumps(payload).encode())
    s_b64 = _sign_rs256(h_b64, p_b64, private_key)
    token = f"{h_b64}.{p_b64}.{s_b64}"

    oidc_data = {"jwks_uri": "https://keys.example.com/keys"}
    jwks_data = {"keys": [jwk]}

    mock_resp_oidc = MagicMock()
    mock_resp_oidc.json.return_value = oidc_data
    mock_resp_oidc.raise_for_status = MagicMock()

    mock_resp_jwks = MagicMock()
    mock_resp_jwks.json.return_value = jwks_data
    mock_resp_jwks.raise_for_status = MagicMock()

    mock_client = AsyncMock()
    mock_client.get.side_effect = [mock_resp_oidc, mock_resp_jwks]

    cfg = _cfg()

    with patch("kibo_fwk.oauth.azure.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        claims = await validate_and_decode(token, cfg)

    assert claims is not None
    assert claims.email == "user@example.com"
    assert claims.sub == "user@example.com"
