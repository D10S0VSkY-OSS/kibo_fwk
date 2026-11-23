"""Tests for kibo_fwk.oauth.m2m — client_credentials token client + cache."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from kibo_fwk.oauth.m2m import M2MClient, M2MConfig


def test_config_is_configured():
    assert not M2MConfig().is_configured()
    cfg = M2MConfig(token_url="http://b/oauth/token", client_id="cid", client_secret="sec")
    assert cfg.is_configured()


@pytest.mark.asyncio
async def test_token_for_unconfigured_raises():
    client = M2MClient(M2MConfig())
    with pytest.raises(RuntimeError, match="M2M not configured"):
        await client.token_for("app-1")


def _mock_post(status_code: int, json_body: dict):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json = MagicMock(return_value=json_body)
    resp.text = str(json_body)
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=resp)
    return mock_client


@pytest.mark.asyncio
async def test_token_for_fetches_and_caches():
    cfg = M2MConfig(token_url="http://b/oauth/token", client_id="cid", client_secret="sec")
    client = M2MClient(cfg)
    mock_client = _mock_post(200, {"access_token": "tok-1", "expires_in": 900})

    with patch("kibo_fwk.oauth.m2m.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        t1 = await client.token_for("app-1")
        t2 = await client.token_for("app-1")  # cache hit — no second POST

    assert t1 == t2 == "tok-1"
    assert mock_client.post.await_count == 1
    # the request carried the right client_credentials form
    _, kwargs = mock_client.post.await_args
    assert kwargs["data"]["grant_type"] == "client_credentials"
    assert kwargs["data"]["audience"] == "app-1"
    assert kwargs["data"]["client_id"] == "cid"


@pytest.mark.asyncio
async def test_token_for_different_audiences_fetch_separately():
    cfg = M2MConfig(token_url="http://b/oauth/token", client_id="cid", client_secret="sec")
    client = M2MClient(cfg)
    mock_client = _mock_post(200, {"access_token": "tok", "expires_in": 900})

    with patch("kibo_fwk.oauth.m2m.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        await client.token_for("app-1")
        await client.token_for("app-2")

    assert mock_client.post.await_count == 2  # distinct audiences → distinct calls


@pytest.mark.asyncio
async def test_token_for_broker_error_raises():
    cfg = M2MConfig(token_url="http://b/oauth/token", client_id="cid", client_secret="bad")
    client = M2MClient(cfg)
    mock_client = _mock_post(401, {"error": "invalid_client"})

    with patch("kibo_fwk.oauth.m2m.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        with pytest.raises(RuntimeError, match="M2M broker 401"):
            await client.token_for("app-1")


@pytest.mark.asyncio
async def test_token_refreshes_when_expired():
    cfg = M2MConfig(token_url="http://b/oauth/token", client_id="cid", client_secret="sec")
    client = M2MClient(cfg, refresh_skew_s=10)
    # expires_in below the skew → the cached token is always considered stale.
    mock_client = _mock_post(200, {"access_token": "tok", "expires_in": 1})

    with patch("kibo_fwk.oauth.m2m.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        await client.token_for("app-1")
        await client.token_for("app-1")  # stale → refetch

    assert mock_client.post.await_count == 2
