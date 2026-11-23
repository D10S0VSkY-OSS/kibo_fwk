"""Defaults, aliases and precedence for ``McpServerConfig`` / ``McpClientConfig``.

Skipped when the ``[mcp]`` extra (and therefore ``fastmcp``) is not installed —
``kibo_fwk.mcp.config`` does not depend on it directly, but in practice no one
runs these tests without the extra wired in. We keep them runnable either way
because the configs are pure-pydantic.
"""

from __future__ import annotations

import pytest

from kibo_fwk.mcp.config import McpClientConfig, McpServerConfig

ENV_KEYS = [
    "KIBO_MCP_TRANSPORT",
    "KIBO_MCP_HOST",
    "KIBO_MCP_PORT",
    "KIBO_MCP_SSE_PATH",
    "KIBO_MCP_STREAMABLE_HTTP_PATH",
    "KIBO_MCP_LOG_LEVEL",
    "KIBO_MCP_JSON_RESPONSE",
    "KIBO_MCP_STATELESS_HTTP",
    "FASTMCP_TRANSPORT",
    "FASTMCP_HOST",
    "FASTMCP_PORT",
    "FASTMCP_SSE_PATH",
    "FASTMCP_STREAMABLE_HTTP_PATH",
    "FASTMCP_LOG_LEVEL",
    "FASTMCP_JSON_RESPONSE",
    "FASTMCP_STATELESS_HTTP",
    "KIBO_MCP_CLIENT_URL",
    "FASTMCP_CLIENT_URL",
    "KIBO_MCP_CLIENT_API_KEY",
    "FASTMCP_CLIENT_API_KEY",
]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure each test starts without MCP-related env vars leaking in."""
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_server_defaults_match_streamable_http_on_mcp() -> None:
    cfg = McpServerConfig()
    assert cfg.transport == "streamable-http"
    assert cfg.host == "0.0.0.0"
    assert cfg.port == 8000
    assert cfg.streamable_http_path == "/mcp"
    assert cfg.sse_path == "/sse"
    assert cfg.message_path == "/messages/"
    assert cfg.effective_path() == "/mcp"


def test_server_effective_path_follows_transport() -> None:
    assert McpServerConfig(transport="sse").effective_path() == "/sse"
    assert McpServerConfig(transport="streamable-http").effective_path() == "/mcp"
    assert McpServerConfig(transport="http").effective_path() == "/mcp"
    assert McpServerConfig(transport="stdio").effective_path() == ""


def test_client_default_url_targets_streamable_http() -> None:
    assert McpClientConfig().url == "http://localhost:8000/mcp"
    assert McpClientConfig().api_key == ""


def test_kibo_env_var_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KIBO_MCP_PORT", "1234")
    monkeypatch.setenv("KIBO_MCP_TRANSPORT", "sse")
    cfg = McpServerConfig()
    assert cfg.port == 1234
    assert cfg.transport == "sse"
    assert cfg.effective_path() == "/sse"


def test_fastmcp_env_var_acts_as_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FASTMCP_PORT", "9999")
    monkeypatch.setenv("FASTMCP_STREAMABLE_HTTP_PATH", "/api/mcp")
    cfg = McpServerConfig()
    assert cfg.port == 9999
    assert cfg.streamable_http_path == "/api/mcp"
    assert cfg.effective_path() == "/api/mcp"


def test_kibo_prefix_wins_over_fastmcp(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KIBO_MCP_PORT", "1234")
    monkeypatch.setenv("FASTMCP_PORT", "9999")
    monkeypatch.setenv("KIBO_MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("FASTMCP_TRANSPORT", "sse")
    monkeypatch.setenv("KIBO_MCP_STREAMABLE_HTTP_PATH", "/api/v1/mcp")
    monkeypatch.setenv("FASTMCP_STREAMABLE_HTTP_PATH", "/legacy/mcp")
    cfg = McpServerConfig()
    assert cfg.port == 1234
    assert cfg.transport == "streamable-http"
    assert cfg.streamable_http_path == "/api/v1/mcp"


def test_client_env_var_alias_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FASTMCP_CLIENT_URL", "http://mcp:9000/mcp")
    monkeypatch.setenv("FASTMCP_CLIENT_API_KEY", "sk-x")
    cfg = McpClientConfig()
    assert cfg.url == "http://mcp:9000/mcp"
    assert cfg.api_key == "sk-x"


def test_client_kibo_prefix_wins_over_fastmcp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("KIBO_MCP_CLIENT_URL", "http://kibo:9001/mcp")
    monkeypatch.setenv("FASTMCP_CLIENT_URL", "http://legacy:9000/sse")
    cfg = McpClientConfig()
    assert cfg.url == "http://kibo:9001/mcp"


def test_boolean_env_var_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KIBO_MCP_JSON_RESPONSE", "true")
    monkeypatch.setenv("FASTMCP_STATELESS_HTTP", "true")
    cfg = McpServerConfig()
    assert cfg.json_response is True
    assert cfg.stateless_http is True


def test_constructor_kwarg_beats_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KIBO_MCP_PORT", "1234")
    cfg = McpServerConfig(port=4321)
    assert cfg.port == 4321
