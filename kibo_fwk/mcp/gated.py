"""An MCP server (official ``mcp`` SDK 2, ``MCPServer``) whose tool list depends on the caller.

Each gated tool has a gate, asked on every listing; a gate that says no or
fails hides the tool (fail-closed). Hiding is not the enforcement: each gated
tool must check again when it is called.

Needs only the official SDK, not ``fastmcp``::

    uv add "kibo_fwk[mcp-sdk]"
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

try:
    # MCP SDK 2 renamed its FastMCP class to MCPServer.
    from mcp.server.mcpserver import MCPServer as FastMCP
except ModuleNotFoundError as error:  # pragma: no cover - exercised by import test
    raise ImportError(
        "kibo_fwk.mcp.gated requires the official MCP SDK. "
        'Install with: uv add "kibo_fwk[mcp-sdk]".'
    ) from error

__all__ = ["Gate", "GatedFastMCP"]

logger = logging.getLogger(__name__)

Gate = Callable[[], Awaitable[bool]]


class GatedFastMCP(FastMCP):
    def __init__(self, *args: Any, gates: Mapping[str, Gate], **kwargs: Any) -> None:
        self._gates = dict(gates)
        super().__init__(*args, **kwargs)

    async def list_tools(self) -> list[Any]:
        tools = await super().list_tools()
        hidden = {name for name, gate in self._gates.items() if not await _is_open(gate)}
        return [tool for tool in tools if tool.name not in hidden]


async def _is_open(gate: Gate) -> bool:
    try:
        return bool(await gate())
    except Exception:
        logger.warning("mcp_gate_failed", exc_info=True)
        return False
