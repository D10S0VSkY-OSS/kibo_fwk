"""Per-request runtime context consumed by agent tools.

A flat frozen dataclass with no framework dependencies (no LangGraph, no
LangChain). LangGraph agents consume it via ``context_schema``; the class
itself is pure stdlib.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from kibo_fwk.schemas.agent_params import AgentParams
from kibo_fwk.schemas.chat_completion import ChatCompletionRequest
from kibo_fwk.schemas.thread import build_thread_id, build_trace_metadata


@dataclass(frozen=True)
class KiboRuntimeContext:
    """Per-request, non-persisted context consumed by agent tools.

    Fields are grouped logically but kept flat (LangGraph ``context_schema``
    requires a single flat dataclass).
    """

    # --- Identity ---------------------------------------------------------
    thread_id: str | None = None
    session_id: str = ""
    user_question_id: str = ""
    user_id: str = ""
    user_email: str = ""
    user_name: str = ""
    kibo_model_id: str = ""

    # --- Agent configuration ----------------------------------------------
    collection_name: str = ""
    tool_selected: str = ""
    llm_model: str = ""
    llm_call_budget_limit: int = 0
    structured_output_enabled: bool = False

    # --- Custom bot -------------------------------------------------------
    parent_thread_id: str | None = None
    custom_bot_id: str = ""

    # --- Observability ----------------------------------------------------
    trace_metadata: dict[str, str] = field(default_factory=dict)

    # --- Request payload forwarded to tools -------------------------------
    attachments: list[dict[str, Any]] | None = None
    cookies: dict[str, Any] = field(default_factory=dict)

    # --- OAuth credentials for remote sub-agents --------------------------
    access_token: str = ""
    oauth_user_id: str = ""

    def __post_init__(self) -> None:
        if not self.session_id:
            raise ValueError(
                "session_id is required — empty values produce invalid Redis budget keys"
            )
        if not self.user_id:
            raise ValueError("user_id is required — empty values break Langfuse trace identity")

    @classmethod
    def from_params(
        cls,
        params: AgentParams,
        request: ChatCompletionRequest,  # type: ignore[type-arg]
        *,
        llm_call_budget_limit: int = 0,
        forward_cookies: dict[str, Any] | None = None,
        attachments: list[dict[str, Any]] | None = None,
    ) -> KiboRuntimeContext:
        """Build a runtime context from the shared schema objects.

        Handles UUID→str conversions, null coalescing, and builds
        thread_id + trace_metadata automatically.
        """
        thread_id = build_thread_id(provided_thread_id=params.thread_id or str(params.session_id))
        trace_metadata = build_trace_metadata(
            session_id=str(params.session_id),
            user_id=str(params.user_id),
            user_name=params.user_name,
            kibo_model_id=str(params.kibo_model_id),
            parent_thread_id=params.parent_thread_id,
            custom_bot_id=str(params.custom_bot_id),
        )
        return cls(
            thread_id=thread_id,
            session_id=str(params.session_id),
            user_question_id=str(params.user_question_id),
            user_id=str(params.user_id),
            user_email=params.user_email,
            user_name=params.user_name,
            kibo_model_id=str(params.kibo_model_id),
            collection_name=params.collection_name,
            tool_selected=request.tool_selected or "",
            llm_model=str(request.model),
            llm_call_budget_limit=llm_call_budget_limit,
            structured_output_enabled=bool(request.structured_output_enabled),
            parent_thread_id=params.parent_thread_id,
            custom_bot_id=str(params.custom_bot_id),
            trace_metadata=trace_metadata,
            attachments=attachments,
            cookies=forward_cookies or {},
            access_token=params.access_token or "",
            oauth_user_id=params.oauth_user_id or "",
        )


__all__ = ["KiboRuntimeContext"]
