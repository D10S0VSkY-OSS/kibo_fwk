"""Pydantic schemas for MCP server configuration.

Groups constructor parameters of ``KiboFwkMcp`` into a
single, well-typed object that can be built incrementally, serialized,
or validated by Pydantic.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field


class McpServerParams(BaseModel):
    """Grouped parameters for :class:`~kibo_fwk.mcp.server.KiboFwkMcp`.

    Example::

        from kibo_fwk.mcp.schema import McpServerParams

        params = McpServerParams(
            name="My MCP Agent",
            api_keys={"sk-key": "client-app"},
        )
        app = KiboFwkMcp(params=params)
    """

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    name: str
    auth: Optional[Any] = None
    api_keys: Optional[Dict[str, str]] = Field(default=None, exclude=True, repr=False)
    transforms: Optional[list[Any]] = Field(default=None, exclude=True, repr=False)
