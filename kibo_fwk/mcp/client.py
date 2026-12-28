"""KiboFwkMcpClient - MCP protocol client wrapper."""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional, Union

try:
    import httpx2 as httpx
    from fastmcp.client import Client as FastMCPClient
except ModuleNotFoundError as exc:
    raise ImportError(
        'MCP support requires optional dependencies. Install with: uv add "kibo-fwk[mcp]".'
    ) from exc

from kibo_fwk.mcp.client_features import McpClientFeatures, client_extensions
from kibo_fwk.mcp.config import McpClientConfig
from kibo_fwk.mcp.legacy_auth import as_httpx2_auth
from kibo_fwk.shared.logger import create_logger
from kibo_fwk.shared.tls import CertManager, MTLSConfig

__all__ = ["KiboFwkMcpClient"]


DEFAULT_API_KEY_HEADER = "X-API-Key"


class _ApiKeyAuth(httpx.Auth):
    """Injects the API key into a configurable header (httpx2, as FastMCP 4 uses)."""

    def __init__(self, api_key: str, header: str = DEFAULT_API_KEY_HEADER):
        self._api_key = api_key
        self._header = header

    def auth_flow(self, request: httpx.Request):
        request.headers[self._header] = self._api_key
        yield request


class KiboFwkMcpClient(McpClientFeatures):
    """Client for MCP servers.

    Security:
        Pass ``auth`` to authenticate with the MCP server:
        - A string is treated as a Bearer token
        - ``"oauth"`` triggers the FastMCP OAuth PKCE flow (browser-based)
        - An ``httpx2.Auth`` or ``httpx.Auth`` instance for custom auth

        Pass ``api_key`` for header-based key auth. The header defaults to
        ``X-API-Key``; set ``api_key_header="X-Kibo-Api-Key"`` to talk to Kibo
        ecosystem MCP servers (the Kibo chat platform / KiboFwkMcp accept both).

    Example:
        async with KiboFwkMcpClient("http://localhost:8000/mcp", auth="my-bearer-token") as client:
            tools = await client.list_tools()
    """

    def __init__(
        self,
        url: str = "",
        auth: Union[str, httpx.Auth, None] = None,
        api_key: Optional[str] = None,
        *,
        api_key_header: str = DEFAULT_API_KEY_HEADER,
        mtls: Union[bool, MTLSConfig, CertManager] = False,
        config: Optional[McpClientConfig] = None,
        elicitation_handler: Optional[Any] = None,
        log_handler: Optional[Any] = None,
        progress_handler: Optional[Any] = None,
        extensions: Optional[List[Any]] = None,
        **client_kwargs: Any,
    ):
        cfg = config or McpClientConfig()
        self._url = url or cfg.url
        self.logger = create_logger("kibo_fwk.mcp_client")

        effective_api_key = api_key or cfg.api_key or None
        if effective_api_key is not None and auth is not None:
            self.logger.warning("Both api_key and auth provided; api_key will be ignored")
        if effective_api_key is not None and auth is None:
            self._auth: Union[str, httpx.Auth, None] = _ApiKeyAuth(
                effective_api_key, api_key_header
            )
        else:
            self._auth = as_httpx2_auth(auth)

        self._mtls = mtls
        handlers = {
            "elicitation_handler": elicitation_handler,
            "log_handler": log_handler,
            "progress_handler": progress_handler,
        }
        self._client_kwargs: Dict[str, Any] = {
            **client_kwargs,
            **{name: handler for name, handler in handlers.items() if handler is not None},
            "extensions": client_extensions(extensions),
        }
        self._client: Optional[FastMCPClient] = None

    async def __aenter__(self):
        from kibo_fwk.shared.tls import _resolve_mtls

        client_kwargs: Dict[str, Any] = dict(self._client_kwargs)
        cert_manager = await asyncio.to_thread(_resolve_mtls, self._mtls)
        if cert_manager is not None:
            # FastMCP 4 takes the TLS context itself: {"verify": ssl.SSLContext}.
            client_kwargs.update(cert_manager.client_ssl_kwargs())
        if self._auth is not None:
            client_kwargs["auth"] = self._auth
        self._client = FastMCPClient(self._url, **client_kwargs)
        # Enter underlying client context if it supports it
        enter = getattr(self._client, "__aenter__", None)
        if callable(enter):
            await enter()
        return self

    async def __aexit__(self, *args):
        try:
            if self._client is not None:
                exit_ = getattr(self._client, "__aexit__", None)
                if callable(exit_):
                    await exit_(*args)
        finally:
            self._client = None

    def _ensure_connected(self) -> FastMCPClient:
        """Return the underlying client or raise if not connected."""
        if self._client is None:
            raise RuntimeError("Not connected. Use 'async with KiboFwkMcpClient(...) as client:'.")
        return self._client

    async def list_tools(self) -> List[Dict[str, Any]]:
        """List available tools (name + description) on the MCP server."""
        client = self._ensure_connected()
        tools = await client.list_tools()
        return [{"name": t.name, "description": t.description} for t in tools]

    async def list_tools_raw(self) -> List[Any]:
        """List available tools with full metadata from the MCP server."""
        client = self._ensure_connected()
        return await client.list_tools()

    async def call_tool(
        self, name: str, arguments: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> Any:
        """Call a tool by name with arguments; ``kwargs`` go to FastMCP (``timeout``...)."""
        client = self._ensure_connected()
        return await client.call_tool(name, arguments or {}, **kwargs)
