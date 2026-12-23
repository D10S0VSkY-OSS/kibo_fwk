"""Prompts, resources, skills and events of ``KiboFwkMcpClient`` (FastMCP 4)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from fastmcp.client import Client as FastMCPClient
from fastmcp.skills import SkillsClientExtension

__all__ = ["McpClientFeatures", "client_extensions"]

EVENTS_INSTALL_HINT = (
    'MCP events need the optional events package. Install with: uv add "kibo_fwk[mcp-events]".'
)


def client_extensions(extra: list[Any] | None = None) -> list[Any]:
    """Skills always, events when the events package is installed, then ``extra``."""
    extensions: list[Any] = [SkillsClientExtension()]
    try:
        from fastmcp_events import EventsClientExtension
    except ModuleNotFoundError:
        pass
    else:
        extensions.append(EventsClientExtension())
    return [*extensions, *(extra or [])]


def _events() -> Any:
    try:
        import fastmcp_events
    except ModuleNotFoundError as exc:
        raise ImportError(EVENTS_INSTALL_HINT) from exc
    return fastmcp_events


class McpClientFeatures:
    """What a client reads from a server besides its tools."""

    def _ensure_connected(self) -> FastMCPClient:
        raise NotImplementedError

    async def list_prompts(self) -> list[Any]:
        """List the prompts of the server."""
        return await self._ensure_connected().list_prompts()

    async def get_prompt(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        """Render a prompt with its arguments."""
        return await self._ensure_connected().get_prompt(name, arguments)

    async def list_resources(self) -> list[Any]:
        """List the resources of the server."""
        return await self._ensure_connected().list_resources()

    async def read_resource(self, uri: str) -> list[Any]:
        """Read a resource by URI."""
        return await self._ensure_connected().read_resource(uri)

    async def list_skills(self) -> list[Any]:
        """List the agent skills the server serves."""
        return await self._ensure_connected().list_skills()

    async def read_skill(self, uri: str) -> Any:
        """Download a skill, with every file checked against its digest."""
        return await self._ensure_connected().read_skill(uri)

    async def list_events(self) -> list[Any]:
        """List the event types the server offers."""
        return await _events().list_events(self._ensure_connected())

    def subscribe_events(
        self, name: str, arguments: dict[str, Any] | None = None, **kwargs: Any
    ) -> AsyncIterator[Any]:
        """Iterate the events of one type as they arrive: ``async for event in ...``."""
        return _events().subscribe_events(self._ensure_connected(), name, arguments, **kwargs)
