"""Tests for kibo_fwk.oauth.verifier — MCP JWTVerifier from env."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from kibo_fwk.oauth.config import OAuthConfig
from kibo_fwk.oauth.verifier import mcp_jwt_verifier_from_env


def test_returns_none_when_disabled():
    assert mcp_jwt_verifier_from_env(OAuthConfig(enabled=False)) is None


def test_returns_none_without_issuer():
    # enabled but no authority/tenant → no issuer → nothing to build.
    assert mcp_jwt_verifier_from_env(OAuthConfig(enabled=True)) is None


def test_builds_verifier_with_jwks_uri_and_issuer():
    cfg = OAuthConfig(enabled=True, authority="https://portal/example-devportal", audience="app-1")
    sentinel = object()
    fake_module = MagicMock()
    fake_module.JWTVerifier = MagicMock(return_value=sentinel)

    with patch.dict("sys.modules", {"fastmcp.server.auth.providers.jwt": fake_module}):
        result = mcp_jwt_verifier_from_env(cfg)

    assert result is sentinel
    _, kwargs = fake_module.JWTVerifier.call_args
    assert kwargs["jwks_uri"] == "https://portal/example-devportal/.well-known/jwks.json"
    assert kwargs["issuer"] == "https://portal/example-devportal"
    assert kwargs["audience"] == "app-1"
    assert kwargs["algorithm"] == "RS256"
