"""OpenAI-compatible chat completion request with Kibo-specific agent parameters."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from kibo_fwk.schemas.agent_params import AgentParams
from kibo_fwk.schemas.attachment import Attachment

T_Params = TypeVar("T_Params", bound=AgentParams)


class ChatCompletionRequest(BaseModel, Generic[T_Params]):
    """OpenAI-compatible chat completion request with Kibo-specific agent parameters.

    Wire-level camelCase names (``agentParams``, ``toolSelected``, ``hitlDecision``,
    ``structuredOutputEnabled``) are preserved via aliases so we don't break the
    contract with Next.js clients. Python code accesses the snake_case attributes.

    Generic over ``T_Params`` so agents can extend ``AgentParams`` with
    domain-specific fields while keeping the same request envelope.
    """

    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)

    model: str = Field(..., description="LLM model identifier (e.g. gpt-4, claude-3)")
    messages: list[dict[str, Any]] = Field(..., description="Conversation message history")
    agent_params: T_Params = Field(..., description="Kibo agent-specific parameters")
    tool_selected: str | None = Field(default=None, description="Explicitly selected tool name")
    attachments: list[Attachment] | None = Field(default=None, description="File attachments")
    hitl_decision: dict[str, Any] | None = Field(
        default=None,
        description="Human-in-the-loop decision for resuming an interrupted agent",
    )
    structured_output_enabled: bool = Field(
        default=False,
        description="Whether to enable structured output in remote subagents",
    )


__all__ = ["ChatCompletionRequest", "T_Params"]
