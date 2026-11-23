"""Remote agent proxy tool -- HTTP/SSE orchestration with HITL bridge.

Creates a LangGraph ``StructuredTool`` that delegates a query to a remote
Kibo agent via HTTP SSE streaming. Requires ``langchain-core`` and
``langgraph`` to be installed (optional dependencies of ``kibo_fwk``).
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Annotated, Any, Final
from uuid import uuid4

import httpx

from kibo_fwk.remote.config import _agent_host_from_url
from kibo_fwk.remote.parent_history import _collapse_parent_history
from kibo_fwk.remote.stream_handler import StreamWriter, _RemoteStreamHandler
from kibo_fwk.remote.text_extraction import _resolve_final_text
from kibo_fwk.remote.wire_codec import _iter_events_from_payload

try:
    from langchain.agents import AgentState
    from langchain_core.tools import InjectedToolCallId, StructuredTool
    from langgraph.config import get_stream_writer
    from langgraph.prebuilt import InjectedState
    from langgraph.runtime import get_runtime
    from langgraph.types import interrupt

    _LANGGRAPH_AVAILABLE = True
except ImportError:  # lazy: optional dep
    _LANGGRAPH_AVAILABLE = False

if TYPE_CHECKING:
    from langchain_core.tools import StructuredTool

logger = logging.getLogger(__name__)

_SENSITIVE_AGENT_PARAM_KEYS: Final[tuple[str, ...]] = ("access_token", "oauth_user_id")

# ------------------------------------------------------------------
# Payload helpers
# ------------------------------------------------------------------


def _build_outbound_payload(
    *,
    query: str,
    ctx: Any,
    remote_collectionid: str | None,
    parent_messages: list[Any] | None = None,
    sub_thread_id: str | None = None,
    hitl_decision: dict[str, Any] | None = None,
    fallback_model: str = "gpt-4o",
) -> dict[str, Any]:
    """Build the HTTP body sent to the remote sub-agent."""
    remote_id = str(remote_collectionid) if remote_collectionid is not None else ""

    agent_params: dict[str, Any] = {
        "user_id": str(ctx.user_id),
        "kibo_model_id": str(ctx.kibo_model_id),
        "custom_bot_id": remote_id,
        "collection_name": remote_id,
        "user_email": ctx.user_email,
        "user_name": ctx.user_name,
        "thread_id": sub_thread_id or str(uuid4()),
        "session_id": ctx.session_id,
        "userQuestionId": ctx.user_question_id,
    }
    if ctx.thread_id:
        agent_params["parent_thread_id"] = ctx.thread_id
    if ctx.access_token:
        agent_params["access_token"] = ctx.access_token
    if ctx.oauth_user_id:
        agent_params["oauth_user_id"] = ctx.oauth_user_id

    payload: dict[str, Any] = {
        "model": ctx.llm_model or fallback_model,
        "messages": _collapse_parent_history(parent_messages, query),
        "agentParams": agent_params,
        "attachments": ctx.attachments or [],
        "toolSelected": ctx.tool_selected if ctx.tool_selected else None,
        "structuredOutputEnabled": bool(ctx.structured_output_enabled),
    }
    if hitl_decision is not None:
        payload["hitlDecision"] = hitl_decision
    return payload


def _redact_payload_for_log(payload: dict[str, Any]) -> dict[str, Any]:
    """Strip bearer credentials from agentParams before logging."""
    redacted = dict(payload)
    params = redacted.get("agentParams")
    if isinstance(params, dict):
        masked = dict(params)
        for key in _SENSITIVE_AGENT_PARAM_KEYS:
            if masked.get(key):
                masked[key] = "***REDACTED***"
        redacted["agentParams"] = masked
    return redacted


def _derive_sub_thread_id(*, parent_thread_id: str | None, tool_call_id: str) -> str:
    """Derive a stable sub-agent thread_id that survives parent node re-execution."""
    if parent_thread_id and tool_call_id:
        return f"sub:{parent_thread_id}:{tool_call_id}"
    return str(uuid4())


# ------------------------------------------------------------------
# Stream writer helper
# ------------------------------------------------------------------


def _safe_stream_writer() -> StreamWriter:
    """Return the active LangGraph stream writer or a noop fallback.

    ``get_stream_writer`` raises ``RuntimeError`` outside a runnable context
    (eg. when the proxy tool is invoked from a unit test). The fallback keeps
    the tool callable in those cases without any custom-channel side effects.
    """
    try:
        return get_stream_writer()  # type: ignore[name-defined]
    except (RuntimeError, NameError):
        return lambda _payload: None


# ------------------------------------------------------------------
# HTTP client context manager
# ------------------------------------------------------------------


@asynccontextmanager
async def _open_remote_client(
    injected: httpx.AsyncClient | None,
    *,
    connect_timeout_s: float,
    read_timeout_s: float,
) -> AsyncIterator[httpx.AsyncClient]:
    """Yield an ``httpx.AsyncClient`` for a single remote-agent call."""
    if injected is not None:
        yield injected
        return
    timeout = httpx.Timeout(
        connect=connect_timeout_s,
        read=read_timeout_s,
        write=30.0,
        pool=10.0,
    )
    async with httpx.AsyncClient(timeout=timeout) as client:
        yield client


# ------------------------------------------------------------------
# SSE streaming + error helpers
# ------------------------------------------------------------------


async def _stream_remote_sse(
    *,
    http_client: httpx.AsyncClient | None,
    url: str,
    payload: dict[str, Any],
    cookies: dict[str, Any],
    handler: _RemoteStreamHandler,
    raw_parts: list[str],
    connect_timeout_s: float,
    read_timeout_s: float,
) -> None:
    """Stream SSE from a remote agent, parse events, and feed them to *handler*."""
    async with (
        _open_remote_client(
            http_client,
            connect_timeout_s=connect_timeout_s,
            read_timeout_s=read_timeout_s,
        ) as client,
        client.stream("POST", url, json=payload, cookies=cookies) as resp,
    ):
        resp.raise_for_status()
        buf_parts: list[str] = []
        async for chunk in resp.aiter_text():
            raw_parts.append(chunk)
            buf_parts.append(chunk)
            joined = "".join(buf_parts)
            while "\n\n" in joined:
                raw_event, joined = joined.split("\n\n", 1)
                raw_event = raw_event.strip()
                raw_data = raw_event[6:].strip() if raw_event.startswith("data: ") else raw_event
                if not raw_data:
                    continue
                for event in _iter_events_from_payload(raw_data):
                    handler.handle(event)
            buf_parts = [joined] if joined else []


def _emit_error(
    *,
    exc: Exception,
    writer: StreamWriter,
    slot: str,
    source: str,
    agent_url: str,
    agent_host: str,
    agent_alias: str,
    subagent_name: str,
) -> str:
    """Write error + end events and return a failure message for the LLM."""
    error_type = type(exc).__name__
    logger.error(
        "[REMOTE-AGENT] %s error during %s: %s",
        subagent_name,
        source,
        exc,
        exc_info=True,
    )
    writer({"event": "remote_error", "slot": slot, "source": source, "reason": error_type})
    writer(
        {
            "event": "remote_agent_end",
            "slot": slot,
            "agent_url": agent_url,
            "agent_host": agent_host,
            "agent_alias": agent_alias,
        }
    )
    return (
        f"Remote subagent '{subagent_name}' failed while {source} ({error_type}). Please try again."
    )


# ------------------------------------------------------------------
# Tool factory
# ------------------------------------------------------------------


def build_remote_agent_proxy_tool(
    *,
    tool_name: str,
    tool_description: str,
    url: str,
    collection_id: str | None = None,
    display_name: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    connect_timeout_s: float = 10.0,
    read_timeout_s: float = 180.0,
) -> StructuredTool:
    """Create a non-streaming tool that delegates a query to a remote agent.

    Requires ``langchain-core`` and ``langgraph`` to be installed. If they
    are not available, raises ``ImportError`` with an actionable message.

    Args:
        tool_name: Name exposed to the LLM's tool-use interface.
        tool_description: Description exposed to the LLM.
        url: Full URL of the remote agent's SSE endpoint.
        collection_id: Optional Qdrant collection for RAG-backed agents.
        display_name: User-facing label for the chatbot card header.
        http_client: Pre-configured ``httpx.AsyncClient`` (reused if given).
        connect_timeout_s: TCP connect timeout in seconds.
        read_timeout_s: Read timeout for the SSE stream in seconds.

    Returns:
        A ``StructuredTool`` ready to be added to a LangGraph agent's toolset.
    """
    if not _LANGGRAPH_AVAILABLE:
        raise ImportError(
            "build_remote_agent_proxy_tool requires langchain-core and langgraph. "
            "Install them with: pip install langchain-core langgraph langchain"
        )

    from kibo_fwk.schemas import KiboRuntimeContext  # lazy: avoids circular import

    agent_host = _agent_host_from_url(url)
    agent_alias = display_name or tool_name or agent_host

    async def _call_remote_agent(
        query: str,
        state: Annotated[AgentState | None, InjectedState] = None,
        tool_call_id: Annotated[str, InjectedToolCallId] = "",
    ) -> str:
        runtime = get_runtime(KiboRuntimeContext)
        ctx = runtime.context

        parent_messages = state.get("messages") if isinstance(state, dict) else None

        sub_thread_id = _derive_sub_thread_id(
            parent_thread_id=ctx.thread_id, tool_call_id=tool_call_id
        )
        payload = _build_outbound_payload(
            query=query,
            ctx=ctx,
            remote_collectionid=collection_id,
            parent_messages=parent_messages,
            sub_thread_id=sub_thread_id,
        )

        messages = payload.get("messages") or []
        last_user_len = 0
        for m in reversed(messages):
            if isinstance(m, dict) and m.get("role") == "user":
                last_user_len = len(m.get("content") or "")
                break
        logger.info(
            "[REMOTE-AGENT] POST %s messages_count=%d last_user_len=%d",
            url,
            len(messages),
            last_user_len,
        )
        logger.debug(
            "[REMOTE-AGENT] payload=%s",
            json.dumps(_redact_payload_for_log(payload), ensure_ascii=False, default=str),
        )

        cookies = ctx.cookies or {}
        writer = _safe_stream_writer()
        slot = uuid4().hex[:8]
        writer(
            {
                "event": "remote_agent_start",
                "slot": slot,
                "agent_url": url,
                "agent_host": agent_host,
                "agent_alias": agent_alias,
                "query": query,
            }
        )

        handler = _RemoteStreamHandler(
            slot=slot, subagent_name=tool_name, proxy_tool_name=tool_name, writer=writer
        )
        raw_parts: list[str] = []

        try:
            await _stream_remote_sse(
                http_client=http_client,
                url=url,
                payload=payload,
                cookies=cookies,
                handler=handler,
                raw_parts=raw_parts,
                connect_timeout_s=connect_timeout_s,
                read_timeout_s=read_timeout_s,
            )
        except Exception as exc:
            return _emit_error(
                exc=exc,
                writer=writer,
                slot=slot,
                source="delegating",
                agent_url=url,
                agent_host=agent_host,
                agent_alias=agent_alias,
                subagent_name=tool_name,
            )

        writer(
            {
                "event": "remote_agent_end",
                "slot": slot,
                "agent_url": url,
                "agent_host": agent_host,
                "agent_alias": agent_alias,
            }
        )

        # HITL bridge: when the sub-agent paused on a wrapped tool, surface
        # the interrupt to the parent so the chatbot can render the approval
        # card. On the parent's resume, ``interrupt(...)`` returns the user's
        # decision and a second POST forwards it as ``hitlDecision``.
        if handler.pending_interrupt is not None:
            decision = interrupt(handler.pending_interrupt)
            resume_payload = _build_outbound_payload(
                query=query,
                ctx=ctx,
                remote_collectionid=collection_id,
                parent_messages=parent_messages,
                sub_thread_id=sub_thread_id,
                hitl_decision=decision if isinstance(decision, dict) else {"decisions": [decision]},
            )
            resume_handler = _RemoteStreamHandler(
                slot=slot,
                subagent_name=tool_name,
                proxy_tool_name=tool_name,
                writer=writer,
            )
            resume_raw_parts: list[str] = []
            try:
                await _stream_remote_sse(
                    http_client=http_client,
                    url=url,
                    payload=resume_payload,
                    cookies=cookies,
                    handler=resume_handler,
                    raw_parts=resume_raw_parts,
                    connect_timeout_s=connect_timeout_s,
                    read_timeout_s=read_timeout_s,
                )
            except Exception as exc:
                return _emit_error(
                    exc=exc,
                    writer=writer,
                    slot=slot,
                    source="resuming after HITL",
                    agent_url=url,
                    agent_host=agent_host,
                    agent_alias=agent_alias,
                    subagent_name=tool_name,
                )
            return _resolve_final_text(
                handler=resume_handler,
                raw_text="".join(resume_raw_parts),
                subagent_name=tool_name,
            )

        return _resolve_final_text(
            handler=handler, raw_text="".join(raw_parts), subagent_name=tool_name
        )

    return StructuredTool.from_function(
        coroutine=_call_remote_agent,
        name=tool_name,
        description=tool_description,
        metadata={"_source": "remote_subagent"},
    )


__all__ = ["build_remote_agent_proxy_tool"]
