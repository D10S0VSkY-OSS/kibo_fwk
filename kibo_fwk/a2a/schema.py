"""Pydantic schemas for A2A server configuration.

Groups the many constructor parameters of ``KiboFwkAgentA2A`` into a
single, well-typed object that can be built incrementally, serialized,
or validated by Pydantic.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class A2AServerParams(BaseModel):
    """Grouped parameters for :class:`~kibo_fwk.a2a.server.KiboFwkAgentA2A`.

    Example::

        from kibo_fwk.a2a.schema import A2AServerParams

        params = A2AServerParams(
            name="My Agent",
            description="Answers questions",
            version="2.0.0",
            skills=[...],
        )
        app = KiboFwkAgentA2A(params)
    """

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    name: str
    description: str
    version: str = "1.0.0"
    skills: List[Any] = Field(default_factory=list)
    url: Optional[str] = None
    capabilities: Optional[Any] = None
    default_input_modes: List[str] = Field(default_factory=lambda: ["text/plain"])
    default_output_modes: List[str] = Field(default_factory=lambda: ["text/plain"])
    security: Optional[List[Dict[str, List[str]]]] = None
    security_schemes: Optional[Dict[str, Any]] = None
    middleware: Optional[List[Any]] = None
    api_keys: Optional[Dict[str, str]] = Field(default=None, exclude=True, repr=False)
    # Convenience flags advertised in the AgentCard capabilities. ``streaming``
    # enables ``message/stream`` (SSE TaskStatus/TaskArtifact updates);
    # ``push_notifications`` wires a push-notification config store + sender so
    # clients can register a webhook for long-running tasks.
    streaming: bool = False
    push_notifications: bool = False
