"""MCP bounded context for kibo_fwk."""

# Config, schema and submit tools are always importable (no SDK dependency)
from kibo_fwk.mcp.config import McpClientConfig, McpServerConfig
from kibo_fwk.mcp.schema import McpServerParams
from kibo_fwk.mcp.submit import (
    AttemptCounter,
    MemoryAttemptCounter,
    SubmitOutcome,
    SubmitTool,
    validation_messages,
)

__all__ = [
    "AttemptCounter",
    "McpClientConfig",
    "McpServerConfig",
    "McpServerParams",
    "MemoryAttemptCounter",
    "SubmitOutcome",
    "SubmitTool",
    "validation_messages",
]

# Server/client need the fastmcp optional dependency
try:
    from kibo_fwk.mcp.server import KiboFwkMcp
    from kibo_fwk.mcp.client import KiboFwkMcpClient
    from fastmcp import Context
    from kibo_fwk.mcp.elicitation import InputRequired, ask
    from fastmcp.skills import Skill
    from fastmcp.server.transforms.search import (
        BM25SearchTransform,
        RegexSearchTransform,
    )

    __all__.extend(
        [
            "KiboFwkMcp",
            "KiboFwkMcpClient",
            "Context",
            "InputRequired",
            "ask",
            "Skill",
            "BM25SearchTransform",
            "RegexSearchTransform",
        ]
    )
except ImportError:
    pass
