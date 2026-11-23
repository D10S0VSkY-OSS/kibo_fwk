"""Tests for KiboFwkMcpClient API-key header injection."""

from __future__ import annotations

import httpx
import pytest

# Skip if fastmcp isn't installed (mcp.client imports it at module load).
pytest.importorskip("fastmcp")

from kibo_fwk.mcp.client import _ApiKeyAuth  # noqa: E402


def _header_for(auth: _ApiKeyAuth) -> dict[str, str]:
    request = httpx.Request("POST", "http://localhost/mcp")
    next(auth.auth_flow(request))  # run one auth step
    return dict(request.headers)


def test_api_key_default_header_is_x_api_key():
    headers = _header_for(_ApiKeyAuth("sk-123"))
    assert headers.get("x-api-key") == "sk-123"
    assert "x-kibo-api-key" not in headers


def test_api_key_custom_header_kibo():
    headers = _header_for(_ApiKeyAuth("sk-123", "X-Kibo-Api-Key"))
    assert headers.get("x-kibo-api-key") == "sk-123"
    assert "x-api-key" not in headers
