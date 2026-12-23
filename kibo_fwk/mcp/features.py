"""Skills, events and extension points of ``KiboFwkMcp`` (FastMCP 4).

Progress, logs and elicitation need nothing here: a tool that takes a
``Context`` parameter calls ``ctx.report_progress``, ``ctx.info`` and
``ctx.elicit`` (``from kibo_fwk.mcp import Context``).

Example:
    app = KiboFwkMcp(name="Ops")
    app.add_skill(name="deploy", description="Deploy a service.", instructions="# Deploy ...")

    @app.event("build.finished")
    class BuildFinished(BaseModel):
        "A build finished."
        repo: str

    await app.emit(BuildFinished(repo="api"))
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from fastmcp.skills import Skill
from fastmcp.skills.provider import SkillCatalogProvider, SkillsDirectoryProvider

if TYPE_CHECKING:
    from fastmcp import FastMCP

__all__ = ["McpFeatures"]

EVENTS_INSTALL_HINT = (
    'MCP events need the optional events package. Install with: uv add "kibo_fwk[mcp-events]".'
)


class _SkillShelf(SkillCatalogProvider):
    """Skills added one by one, read on every request."""

    def __init__(self) -> None:
        super().__init__()
        self.skills: list[Skill] = []

    async def load_skills(self) -> list[Skill]:
        return self.skills


class McpFeatures:
    """What a FastMCP 4 server offers besides tools, resources and prompts."""

    _mcp: FastMCP
    _skill_shelf: _SkillShelf | None = None
    _events: Any = None

    def add_provider(self, provider: Any, **kwargs: Any) -> None:
        """Serve the components of a FastMCP provider. Delegates to FastMCP."""
        self._mcp.add_provider(provider, **kwargs)

    def add_extension(self, extension: Any) -> None:
        """Register a protocol extension. Delegates to FastMCP."""
        self._mcp.add_extension(extension)

    def add_skill(
        self,
        skill: Skill | None = None,
        *,
        name: str = "",
        description: str = "",
        instructions: str = "",
        files: Mapping[str, str | bytes] | None = None,
    ) -> Skill:
        """Serve an agent skill: pass a ``Skill`` or the fields to write one."""
        if skill is None:
            skill = Skill(
                name=name, description=description, instructions=instructions, files=files
            )
        if self._skill_shelf is None:
            self._skill_shelf = _SkillShelf()
            self._mcp.add_provider(self._skill_shelf)
        self._skill_shelf.skills.append(skill)
        return skill

    def add_skills_directory(
        self,
        roots: str | os.PathLike[str] | Sequence[str | os.PathLike[str]],
        *,
        reload: bool = False,
    ) -> None:
        """Serve every folder with a ``SKILL.md`` found below ``roots``."""
        self._mcp.add_provider(SkillsDirectoryProvider(roots, reload=reload))

    def enable_events(self, **kwargs: Any) -> Any:
        """Create and register the ``EventsExtension``; ``kwargs`` are its options."""
        if self._events is not None:
            raise RuntimeError("Events are already enabled on this server.")
        try:
            from fastmcp_events import EventsExtension
        except ModuleNotFoundError as exc:
            raise ImportError(EVENTS_INSTALL_HINT) from exc
        self._events = EventsExtension(**kwargs)
        self._mcp.add_extension(self._events)
        return self._events

    @property
    def events(self) -> Any:
        """The server's ``EventsExtension``, enabled with its defaults on first use."""
        return self._events if self._events is not None else self.enable_events()

    def event(self, name: str, **kwargs: Any) -> Callable[[Any], Any]:
        """Declare an event type from a Pydantic model. Delegates to ``events.event``."""
        return self.events.event(name, **kwargs)

    async def emit(self, payload: Any, **kwargs: Any) -> None:
        """Record that an event happened, for every subscription that wants it."""
        await self.events.emit(payload, **kwargs)
