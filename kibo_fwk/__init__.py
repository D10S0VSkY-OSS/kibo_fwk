"""kibo_fwk - Framework-agnostic library for deploying AI agents.

Supports three connection modes (server + client):
    - KiboFwkRestApp / KiboFwkRestClient: HTTP (uv add kibo_fwk)
    - KiboFwkAgentA2A / KiboFwkA2AClient: A2A protocol (uv add "kibo_fwk[a2a]")
    - KiboFwkMcp / KiboFwkMcpClient: MCP server (uv add "kibo_fwk[mcp]")

Extras:
    - Observability: uv add "kibo_fwk[langfuse]"
    - Structured outputs: uv add "kibo_fwk[instructor]"
    - Memory: uv add "kibo_fwk[memory]"
    - Cache: uv add "kibo_fwk[cache]"
    - Evaluation: uv add "kibo_fwk[eval]"  (DeepEval + RAGAS)
    - Guardrails: uv add "kibo_fwk[guardrails]"  (NVIDIA NeMo Guardrails)
    - Prompt management: uv add "kibo_fwk[langfuse]"  (Langfuse prompts)
"""

from __future__ import annotations

import kibo_fwk._quiet_pydantic  # noqa: F401  (debe ir antes que el resto)
import sys as _sys

# ── Core imports (lightweight — always eager) ─────────────────────────
from kibo_fwk.shared.entities import (
    BatchRequest,
    BatchResponse,
    BatchResponseMetadata,
    HealthStatus,
    InvokeRequest,
    InvokeResponse,
    InvokeResponseMetadata,
    LLMUsage,
    RequestContext,
)
from kibo_fwk.shared.tls import MTLSConfig
from kibo_fwk.http.infrastructure.config import HttpClientConfig, ServerLimits
from kibo_fwk.http.domain.schema import HttpServerParams
from kibo_fwk.http.application.server import KiboFwkRestApp as KiboFwkRestApp
from kibo_fwk.http.application.client import KiboFwkRestClient
from kibo_fwk.shared.middleware import ApiKeyMiddleware
from kibo_fwk.memory.config import ShortMemoryConfig
from kibo_fwk.memory.short import ShortMemory
from kibo_fwk.schemas import (
    AgentParams,
    Attachment,
    ChatCompletionRequest,
    CustomBot,
    IACapability,
    LLMCallBudgetExceededError,
    KiboRuntimeContext,
    SubagentConfig,
    build_thread_id,
    build_trace_metadata,
    sse_stream_response,
)

# Backwards-compat alias at top-level
KiboFwkAgentApp = KiboFwkRestApp

# ── Public API ────────────────────────────────────────────────────────
__all__ = [
    # Core (eager)
    "HttpClientConfig",
    "HttpServerParams",
    "ServerLimits",
    "KiboFwkRestApp",
    "KiboFwkAgentApp",
    "KiboFwkRestClient",
    "ApiKeyMiddleware",
    "RequestContext",
    "HealthStatus",
    "LLMUsage",
    "MTLSConfig",
    "InvokeRequest",
    "InvokeResponse",
    "InvokeResponseMetadata",
    "BatchRequest",
    "BatchResponse",
    "BatchResponseMetadata",
    "ShortMemoryConfig",
    "ShortMemory",
    # Schemas (eager)
    "AgentParams",
    "Attachment",
    "ChatCompletionRequest",
    "CustomBot",
    "IACapability",
    "LLMCallBudgetExceededError",
    "KiboRuntimeContext",
    "SubagentConfig",
    "build_thread_id",
    "build_trace_metadata",
    "sse_stream_response",
    # OAuth (lazy)
    "OAuthConfig",
    "M2MClient",
    "M2MConfig",
    "mcp_jwt_verifier_from_env",
    # Observability (lazy)
    "ObservabilityConfig",
    "get_langfuse_callback",
    "build_langfuse_config",
    "build_langfuse_runtime",
    # A2A (lazy)
    "A2AClientConfig",
    "A2AServerConfig",
    "A2AServerParams",
    "KiboFwkAgentA2A",
    "KiboFwkA2AClient",
    "TaskUpdater",
    # MCP (lazy)
    "McpClientConfig",
    "McpServerConfig",
    "McpServerParams",
    "KiboFwkMcp",
    "KiboFwkMcpClient",
    # AG-UI / CopilotKit (lazy)
    "AguiServerConfig",
    "AguiServerParams",
    "KiboFwkAgui",
    "add_agui_route",
    "mount_agui",
    # Instructor (lazy)
    "create_instructor_client",
    "extract",
    "extract_sync",
    # Memory — long (lazy)
    "LongMemory",
    "MemoryPort",
    # Cache (lazy)
    "CacheConfig",
    "create_cache",
    "get_cache",
    "cached",
    # Eval (lazy)
    "deepeval_test_case",
    "deepeval_evaluate",
    "deepeval_assert",
    "ragas_evaluate",
    "DEEPEVAL_METRICS",
    "RAGAS_METRICS",
    # Guardrails (lazy)
    "GuardrailsConfig",
    "create_rails",
    "create_rails_from_path",
    "guardrails_generate",
    "guardrails_generate_messages",
    "guardrails_check_input",
    "guardrails_check_output",
    "GuardrailsMiddleware",
    # Prompts (lazy)
    "PromptsConfig",
    "PromptManager",
    "get_prompt_manager",
    # Remote agent delegation (lazy)
    "build_remote_agent_proxy_tool",
    "RemoteSubagentConfig",
    "normalize_remote_subagent_configs",
    "flatten_content_to_text",
]

# ── Lazy-loading registry ─────────────────────────────────────────────
# Maps symbol name → (module_path, attribute_name).
# Modules are only imported when the symbol is first accessed, keeping
# ``import kibo_fwk`` fast even when heavy extras are installed.
_LAZY_IMPORTS: dict[str, tuple[str, str]] = {
    # OAuth
    "OAuthConfig": ("kibo_fwk.oauth.config", "OAuthConfig"),
    "M2MClient": ("kibo_fwk.oauth.m2m", "M2MClient"),
    "M2MConfig": ("kibo_fwk.oauth.m2m", "M2MConfig"),
    "mcp_jwt_verifier_from_env": (
        "kibo_fwk.oauth.verifier",
        "mcp_jwt_verifier_from_env",
    ),
    # Observability
    "ObservabilityConfig": ("kibo_fwk.observability.config", "ObservabilityConfig"),
    "get_langfuse_callback": ("kibo_fwk.observability", "get_langfuse_callback"),
    "build_langfuse_config": ("kibo_fwk.observability", "build_langfuse_config"),
    "build_langfuse_runtime": ("kibo_fwk.observability", "build_langfuse_runtime"),
    # A2A
    "A2AClientConfig": ("kibo_fwk.a2a.config", "A2AClientConfig"),
    "A2AServerConfig": ("kibo_fwk.a2a.config", "A2AServerConfig"),
    "A2AServerParams": ("kibo_fwk.a2a.schema", "A2AServerParams"),
    "KiboFwkAgentA2A": ("kibo_fwk.a2a.server", "KiboFwkAgentA2A"),
    "KiboFwkA2AClient": ("kibo_fwk.a2a.client", "KiboFwkA2AClient"),
    "TaskUpdater": ("kibo_fwk.a2a.server", "TaskUpdater"),
    # MCP
    "McpClientConfig": ("kibo_fwk.mcp.config", "McpClientConfig"),
    "McpServerConfig": ("kibo_fwk.mcp.config", "McpServerConfig"),
    "McpServerParams": ("kibo_fwk.mcp.schema", "McpServerParams"),
    "KiboFwkMcp": ("kibo_fwk.mcp.server", "KiboFwkMcp"),
    "KiboFwkMcpClient": ("kibo_fwk.mcp.client", "KiboFwkMcpClient"),
    # AG-UI / CopilotKit
    "AguiServerConfig": ("kibo_fwk.agui.config", "AguiServerConfig"),
    "AguiServerParams": ("kibo_fwk.agui.schema", "AguiServerParams"),
    "KiboFwkAgui": ("kibo_fwk.agui.server", "KiboFwkAgui"),
    "add_agui_route": ("kibo_fwk.agui.server", "add_agui_route"),
    "mount_agui": ("kibo_fwk.agui.server", "mount_agui"),
    # Instructor
    "create_instructor_client": ("kibo_fwk.instructor", "create_client"),
    "extract": ("kibo_fwk.instructor", "extract"),
    "extract_sync": ("kibo_fwk.instructor", "extract_sync"),
    # Memory — long
    "LongMemory": ("kibo_fwk.memory.long", "LongMemory"),
    "MemoryPort": ("kibo_fwk.memory.ports", "MemoryPort"),
    # Cache
    "CacheConfig": ("kibo_fwk.cache", "CacheConfig"),
    "create_cache": ("kibo_fwk.cache", "create_cache"),
    "get_cache": ("kibo_fwk.cache", "get_cache"),
    "cached": ("kibo_fwk.cache", "cached"),
    # Eval
    "deepeval_test_case": ("kibo_fwk.eval", "deepeval_test_case"),
    "deepeval_evaluate": ("kibo_fwk.eval", "deepeval_evaluate"),
    "deepeval_assert": ("kibo_fwk.eval", "deepeval_assert"),
    "ragas_evaluate": ("kibo_fwk.eval", "ragas_evaluate"),
    "DEEPEVAL_METRICS": ("kibo_fwk.eval", "DEEPEVAL_METRICS"),
    "RAGAS_METRICS": ("kibo_fwk.eval", "RAGAS_METRICS"),
    # Guardrails
    "GuardrailsConfig": ("kibo_fwk.guardrails", "GuardrailsConfig"),
    "create_rails": ("kibo_fwk.guardrails", "create_rails"),
    "create_rails_from_path": ("kibo_fwk.guardrails", "create_rails_from_path"),
    "guardrails_generate": ("kibo_fwk.guardrails", "generate"),
    "guardrails_generate_messages": ("kibo_fwk.guardrails", "generate_messages"),
    "guardrails_check_input": ("kibo_fwk.guardrails", "check_input"),
    "guardrails_check_output": ("kibo_fwk.guardrails", "check_output"),
    "GuardrailsMiddleware": ("kibo_fwk.guardrails", "GuardrailsMiddleware"),
    # Prompts
    "PromptsConfig": ("kibo_fwk.prompts", "PromptsConfig"),
    "PromptManager": ("kibo_fwk.prompts", "PromptManager"),
    "get_prompt_manager": ("kibo_fwk.prompts", "get_prompt_manager"),
    # Remote agent delegation
    "build_remote_agent_proxy_tool": (
        "kibo_fwk.remote",
        "build_remote_agent_proxy_tool",
    ),
    "RemoteSubagentConfig": ("kibo_fwk.remote", "RemoteSubagentConfig"),
    "normalize_remote_subagent_configs": (
        "kibo_fwk.remote",
        "normalize_remote_subagent_configs",
    ),
    "flatten_content_to_text": ("kibo_fwk.remote", "flatten_content_to_text"),
}

# Install hints for optional extras (shown when an ImportError occurs).
_EXTRA_HINTS: dict[str, str] = {
    "kibo_fwk.observability": 'uv add "kibo_fwk[langfuse]"',
    "kibo_fwk.observability.config": 'uv add "kibo_fwk[langfuse]"',
    "kibo_fwk.a2a.config": 'uv add "kibo_fwk[a2a]"',
    "kibo_fwk.a2a.schema": 'uv add "kibo_fwk[a2a]"',
    "kibo_fwk.a2a.server": 'uv add "kibo_fwk[a2a]"',
    "kibo_fwk.a2a.client": 'uv add "kibo_fwk[a2a]"',
    "kibo_fwk.mcp.config": 'uv add "kibo_fwk[mcp]"',
    "kibo_fwk.mcp.schema": 'uv add "kibo_fwk[mcp]"',
    "kibo_fwk.mcp.server": 'uv add "kibo_fwk[mcp]"',
    "kibo_fwk.mcp.client": 'uv add "kibo_fwk[mcp]"',
    "kibo_fwk.agui.config": 'uv add "kibo_fwk[agui]"',
    "kibo_fwk.agui.schema": 'uv add "kibo_fwk[agui]"',
    "kibo_fwk.agui.server": 'uv add "kibo_fwk[agui]"',
    "kibo_fwk.instructor": 'uv add "kibo_fwk[instructor]"',
    "kibo_fwk.memory.long": 'uv add "kibo_fwk[memory]"',
    "kibo_fwk.cache": 'uv add "kibo_fwk[cache]"',
    "kibo_fwk.eval": 'uv add "kibo_fwk[eval]"',
    "kibo_fwk.guardrails": 'uv add "kibo_fwk[guardrails]"',
    "kibo_fwk.prompts": 'uv add "kibo_fwk[langfuse]"',
    "kibo_fwk.oauth.config": "",
}


def __getattr__(name: str):
    """Lazy-load optional modules on first access."""
    if name in _LAZY_IMPORTS:
        module_path, attr_name = _LAZY_IMPORTS[name]
        import importlib

        try:
            mod = importlib.import_module(module_path)
        except ImportError as exc:
            hint = _EXTRA_HINTS.get(module_path, "")
            msg = f"Optional dependency for '{name}' is not installed." + (
                f"  Install with: {hint}" if hint else ""
            )
            raise ImportError(msg) from exc
        obj = getattr(mod, attr_name)
        # Cache in module dict so __getattr__ is not called again.
        globals()[name] = obj
        return obj
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
