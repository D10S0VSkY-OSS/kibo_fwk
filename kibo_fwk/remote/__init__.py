"""Remote agent delegation via HTTP SSE.

Provides a simple abstraction for agent-to-agent delegation: typed SSE
event parsing, stream handling with HITL interrupt detection, and a
ready-to-use ``build_remote_agent_proxy_tool`` factory that creates a
LangGraph ``StructuredTool`` wrapping the full HTTP/SSE lifecycle.

Core dependencies (pydantic, httpx) are always available. LangGraph /
LangChain are optional and only required by ``build_remote_agent_proxy_tool``.
"""

from kibo_fwk.remote.config import (
    RemoteSubagentConfig,
    normalize_remote_subagent_configs,
)
from kibo_fwk.remote.content import flatten_content_to_text
from kibo_fwk.remote.proxy import build_remote_agent_proxy_tool

__all__ = [
    "RemoteSubagentConfig",
    "build_remote_agent_proxy_tool",
    "flatten_content_to_text",
    "normalize_remote_subagent_configs",
]
