"""A simple repository for registering and using MCP servers as a client.

Follows the Repository pattern (a ``Protocol`` port + an in-memory adapter):
register MCP servers with their auth (API key, Bearer token, or OAuth), then
discover/aggregate their tools and call them — all through
:class:`~kibo_fwk.mcp.client.KiboFwkMcpClient`.

Swap :class:`InMemoryMcpRepository` for a DB/Redis-backed implementation later
without touching the agent code (it depends on the ``McpRepositoryPort``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from kibo_fwk.mcp.client import KiboFwkMcpClient


@dataclass(frozen=True)
class McpServerSpec:
    """A registered MCP server and how to authenticate to it.

    Choose the auth the server expects: ``api_key`` (X-API-Key), ``bearer_token``
    (Authorization: Bearer), or ``use_oauth`` (FastMCP OAuth PKCE flow).
    """

    name: str
    url: str
    api_key: str | None = None
    bearer_token: str | None = None
    use_oauth: bool = False

    def open(self) -> KiboFwkMcpClient:
        """Open an MCP client for this server (use as ``async with``)."""
        auth = "oauth" if self.use_oauth else (self.bearer_token or None)
        return KiboFwkMcpClient(self.url, auth=auth, api_key=self.api_key)


class McpRepositoryPort(Protocol):
    """Port: register and look up MCP servers."""

    def add(self, spec: McpServerSpec) -> None: ...
    def all(self) -> list[McpServerSpec]: ...
    def get(self, name: str) -> McpServerSpec | None: ...


class InMemoryMcpRepository:
    """In-memory MCP repository — the simplest adapter for the port."""

    def __init__(self) -> None:
        self._specs: dict[str, McpServerSpec] = {}

    def add(self, spec: McpServerSpec) -> None:
        self._specs[spec.name] = spec

    def all(self) -> list[McpServerSpec]:
        return list(self._specs.values())

    def get(self, name: str) -> McpServerSpec | None:
        return self._specs.get(name)

    async def list_all_tools(self) -> list[dict[str, Any]]:
        """Aggregate ``{server, name, description, inputSchema}`` across servers."""
        out: list[dict[str, Any]] = []
        for spec in self._specs.values():
            async with spec.open() as client:
                for tool in await client.list_tools_raw():
                    out.append(
                        {
                            "server": spec.name,
                            "name": tool.name,
                            "description": tool.description or "",
                            "inputSchema": getattr(tool, "inputSchema", None)
                            or {"type": "object", "properties": {}},
                        }
                    )
        return out

    async def call(self, server: str, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        """Call ``tool`` on the named MCP ``server`` with ``arguments``."""
        spec = self._specs.get(server)
        if spec is None:
            raise KeyError(f"Unknown MCP server: {server}")
        async with spec.open() as client:
            return await client.call_tool(tool, arguments or {})
