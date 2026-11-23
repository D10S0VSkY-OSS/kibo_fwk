"""Tests for kibo_fwk.oauth.obo — On-Behalf-Of token acquisition."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from kibo_fwk.oauth.config import OAuthConfig, OAuthMode
from kibo_fwk.oauth.obo import _build_token_endpoint, acquire_on_behalf_of_token


def _cfg(**kw) -> OAuthConfig:
    defaults = {
        "enabled": True,
        "mode": OAuthMode.AZURE,
        "tenant_id": "test-tenant",
        "audience": "api://test",
        "client_id": "cid",
        "client_secret": "csecret",
    }
    defaults.update(kw)
    return OAuthConfig.model_construct(**defaults)


# ---------------------------------------------------------------------------
# _build_token_endpoint
# ---------------------------------------------------------------------------


def test_build_token_endpoint_strips_v2():
    url = _build_token_endpoint("https://login.microsoftonline.com/tenant/v2.0")
    assert url == "https://login.microsoftonline.com/tenant/oauth2/v2.0/token"


def test_build_token_endpoint_plain():
    url = _build_token_endpoint("https://login.microsoftonline.com/tenant")
    assert url == "https://login.microsoftonline.com/tenant/oauth2/v2.0/token"


# ---------------------------------------------------------------------------
# acquire_on_behalf_of_token
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_obo_disabled_when_no_client_id():
    cfg = _cfg(client_id=None)
    result = await acquire_on_behalf_of_token(cfg, "assertion", "audience")
    assert result is None


@pytest.mark.asyncio
async def test_obo_disabled_when_no_secret():
    cfg = _cfg(client_secret=None)
    result = await acquire_on_behalf_of_token(cfg, "assertion", "audience")
    assert result is None


@pytest.mark.asyncio
async def test_obo_disabled_when_no_issuer():
    cfg = _cfg(tenant_id=None, authority=None)
    result = await acquire_on_behalf_of_token(cfg, "assertion", "audience")
    assert result is None


@pytest.mark.asyncio
async def test_obo_success():
    cfg = _cfg()

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"access_token": "downstream-token-xyz"}

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_resp

    with patch("kibo_fwk.oauth.obo.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await acquire_on_behalf_of_token(cfg, "user-token", "api://downstream")

    assert result == "downstream-token-xyz"
    # Verify the POST was called with expected data
    call_args = mock_client.post.call_args
    # Payload can be passed via kwargs["data"] or positional args[1]
    data = call_args.kwargs.get("data")
    if data is None and len(call_args.args) >= 2:
        data = call_args.args[1]
    assert isinstance(data, dict), "Expected POST payload dict in 'data'"
    assert "requested_token_use" in data
    assert data["requested_token_use"] == "on_behalf_of"


@pytest.mark.asyncio
async def test_obo_failure_non_200():
    cfg = _cfg()

    mock_resp = MagicMock()
    mock_resp.status_code = 400
    mock_resp.json.return_value = {"error": "invalid_grant"}

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_resp

    with patch("kibo_fwk.oauth.obo.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)

        result = await acquire_on_behalf_of_token(cfg, "user-token", "api://downstream")

    assert result is None
