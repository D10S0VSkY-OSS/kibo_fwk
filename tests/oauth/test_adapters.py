"""Tests for kibo_fwk.oauth.adapters — build_auth, _extract_bearer, registry."""

from __future__ import annotations

import pytest

from kibo_fwk.oauth.adapters import (
    AzureAuthAdapter,
    LocalAuthAdapter,
    _extract_bearer,
    build_auth,
)
from kibo_fwk.oauth.config import OAuthConfig, OAuthMode


def _cfg(**kw) -> OAuthConfig:
    defaults = {"enabled": True, "mode": OAuthMode.LOCAL}
    defaults.update(kw)
    return OAuthConfig.model_construct(**defaults)


# ---------------------------------------------------------------------------
# _extract_bearer
# ---------------------------------------------------------------------------


def test_extract_bearer_valid():
    headers = {b"authorization": b"Bearer my-token-123"}
    assert _extract_bearer(headers) == "my-token-123"


def test_extract_bearer_case_insensitive():
    headers = {b"Authorization": b"Bearer tok"}
    assert _extract_bearer(headers) == "tok"


def test_extract_bearer_missing():
    assert _extract_bearer({}) is None


def test_extract_bearer_not_bearer_scheme():
    headers = {b"authorization": b"Basic dXNlcjpwYXNz"}
    assert _extract_bearer(headers) is None


def test_extract_bearer_malformed():
    headers = {b"authorization": b"BearerNoSpace"}
    assert _extract_bearer(headers) is None


# ---------------------------------------------------------------------------
# build_auth — registry
# ---------------------------------------------------------------------------


def test_build_auth_local():
    cfg = _cfg(mode=OAuthMode.LOCAL)
    adapter = build_auth(cfg)
    assert isinstance(adapter, LocalAuthAdapter)


def test_build_auth_azure():
    cfg = _cfg(mode=OAuthMode.AZURE)
    adapter = build_auth(cfg)
    assert isinstance(adapter, AzureAuthAdapter)


def test_build_auth_unknown_mode():
    cfg = _cfg(mode="unknown")
    with pytest.raises(ValueError, match="Unknown OAuth mode"):
        build_auth(cfg)


# ---------------------------------------------------------------------------
# LocalAuthAdapter.authenticate + get_user_email
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_local_adapter_authenticate():
    import base64
    import json
    import time

    payload = {"sub": "u1", "email": "u@b.com", "exp": time.time() + 3600}
    header = {"alg": "none", "typ": "JWT"}

    def _b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    token = f"{_b64(header)}.{_b64(payload)}."
    cfg = _cfg(allow_expired_local=False)
    adapter = LocalAuthAdapter(cfg)

    headers = {b"authorization": f"Bearer {token}".encode()}
    claims = await adapter.authenticate(headers)
    assert claims is not None
    assert adapter.get_user_email(claims) == "u@b.com"


@pytest.mark.asyncio
async def test_local_adapter_no_bearer():
    cfg = _cfg()
    adapter = LocalAuthAdapter(cfg)
    result = await adapter.authenticate({})
    assert result is None


# ---------------------------------------------------------------------------
# LocalAuthAdapter.acquire_on_behalf_of — passthrough
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_local_adapter_obo_passthrough():
    cfg = _cfg()
    adapter = LocalAuthAdapter(cfg)
    result = await adapter.acquire_on_behalf_of("audience", assertion="original-token")
    assert result == "original-token"


@pytest.mark.asyncio
async def test_local_adapter_obo_no_assertion():
    """Without an explicit assertion, OBO returns None (no shared state)."""
    cfg = _cfg()
    adapter = LocalAuthAdapter(cfg)
    result = await adapter.acquire_on_behalf_of("audience")
    assert result is None


@pytest.mark.asyncio
async def test_local_adapter_obo_with_assertion():
    cfg = _cfg()
    adapter = LocalAuthAdapter(cfg)
    result = await adapter.acquire_on_behalf_of("audience", assertion="custom-tok")
    assert result == "custom-tok"
