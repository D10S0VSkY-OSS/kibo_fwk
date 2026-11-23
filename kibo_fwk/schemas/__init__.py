"""Shared schemas for the Kibo agent ecosystem.

These models define the universal wire contract between the chatbot frontend,
agent services, and remote sub-agents. Agents import and optionally extend
these base classes instead of reimplementing their own.

Usage::

    from kibo_fwk.schemas import AgentParams, ChatCompletionRequest, sse_stream_response

    # Default (all universal fields)
    request = ChatCompletionRequest[AgentParams].model_validate(body)

    # Custom agent with extra fields
    class MyAgentParams(AgentParams):
        custom_field: str = ""

    request = ChatCompletionRequest[MyAgentParams].model_validate(body)
"""

from kibo_fwk.schemas.agent_params import AgentParams
from kibo_fwk.schemas.attachment import Attachment
from kibo_fwk.schemas.chat_completion import ChatCompletionRequest
from kibo_fwk.schemas.custom_bot import CustomBot, IACapability, SubagentConfig
from kibo_fwk.schemas.exceptions import LLMCallBudgetExceededError
from kibo_fwk.schemas.runtime_context import KiboRuntimeContext
from kibo_fwk.schemas.streaming import sse_stream_response
from kibo_fwk.schemas.thread import build_thread_id, build_trace_metadata

__all__ = [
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
]
