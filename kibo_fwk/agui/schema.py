"""Pydantic schema for AG-UI server configuration.

Groups the constructor parameters of ``KiboFwkAgui`` into a single,
well-typed object that can be built incrementally, serialized, or
validated by Pydantic.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class AguiServerParams(BaseModel):
    """Grouped parameters for :class:`~kibo_fwk.agui.server.KiboFwkAgui`.

    Example::

        from kibo_fwk.agui.schema import AguiServerParams

        params = AguiServerParams(
            name="My Agent",
            description="Answers questions",
            api_keys={"sk-key": "web-app"},
        )

    Authentication:
        ``api_keys`` installs an ``ApiKeyMiddleware`` (X-API-Key header).
        For OAuth or any other scheme, pass the middleware instances
        directly via ``middleware`` — they are layered after the API-key
        check.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    name: str = "Kibo AG-UI Agent"
    description: str = ""
    # HTTP path the AG-UI endpoint is mounted on. CopilotKit's HttpAgent /
    # CopilotRuntime points at this path (default: root).
    path: str = "/"
    middleware: Optional[List[Any]] = None
    api_keys: Optional[Dict[str, str]] = Field(default=None, exclude=True, repr=False)
