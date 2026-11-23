"""Per-call SSE stream handler and HITL interrupt extraction."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import uuid4

from kibo_fwk.remote.content import flatten_content_to_text
from kibo_fwk.remote.wire_events import (
    FinalTextEvent,
    ProviderToolEnd,
    ProviderToolStart,
    RemoteMessageChunk,
    RemoteStateSnapshot,
    TokenDelta,
    ToolsExecutionEnd,
    ToolsExecutionStart,
    classify_raw_event,
)

StreamWriter = Callable[[dict[str, Any]], None]


def _extract_interrupt_value(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, list) or not raw:
        return None
    first = raw[0]
    if not isinstance(first, dict):
        return None
    candidate = first.get("kwargs") if isinstance(first.get("kwargs"), dict) else first
    value = candidate.get("value") if isinstance(candidate, dict) else None
    return value if isinstance(value, dict) else None


class _RemoteStreamHandler:
    """Per-call state for the remote SSE stream."""

    def __init__(
        self,
        *,
        slot: str,
        subagent_name: str,
        proxy_tool_name: str,
        writer: StreamWriter,
    ) -> None:
        self._slot = slot
        self._subagent_name = subagent_name
        self._proxy_tool_name = proxy_tool_name
        self._writer = writer
        self.text_buffer: list[str] = []
        self.final_text: str | None = None
        self._announced_tool_call_ids: set[str] = set()
        self._open_tool_calls: dict[str, str] = {}
        self.pending_interrupt: dict[str, Any] | None = None

    def handle(self, raw_event: dict[str, Any]) -> None:
        """Classify a raw event dict and dispatch to the matching typed handler."""
        event = classify_raw_event(raw_event)
        if event is None:
            return

        match event:
            case TokenDelta(content=content):
                self._emit_token_delta(content)
            case FinalTextEvent(content=content):
                self.final_text = content
            case RemoteMessageChunk():
                self._on_langgraph_messages_chunk(event)
            case RemoteStateSnapshot():
                self._on_state_snapshot(event)
            case ToolsExecutionStart(input_data=input_data):
                self._on_chain_start_tools(input_data)
            case ToolsExecutionEnd(messages=messages):
                self._on_chain_end_tools(messages)
            case ProviderToolStart():
                self._on_openai_tool_start(event)
            case ProviderToolEnd(call_id=call_id):
                self._on_openai_tool_end(call_id)

    # ------------------------------------------------------------------
    # Emitters
    # ------------------------------------------------------------------

    def _emit(self, inner_event: str, payload: dict[str, Any]) -> None:
        full_payload = {
            "event": inner_event,
            "subagent_name": self._subagent_name,
            "proxy_tool_name": self._proxy_tool_name,
            **payload,
        }
        self._writer(
            {
                "event": "remote_agent_custom",
                "slot": self._slot,
                "payload": full_payload,
            }
        )

    def _emit_token_delta(self, content: str) -> None:
        if content:
            self.text_buffer.append(content)
            self._emit("subagent_token", {"delta": content})

    def _emit_tool_start(
        self, name: str, call_id: str, arguments: dict[str, Any] | str = ""
    ) -> None:
        if not name:
            return
        if call_id in self._announced_tool_call_ids:
            return
        self._announced_tool_call_ids.add(call_id)
        self._open_tool_calls[call_id] = name
        self._emit(
            "subagent_tool_start",
            {"tool_name": name, "call_id": call_id, "arguments": arguments},
        )

    def _emit_tool_end(self, call_id: str) -> None:
        tool_name = self._open_tool_calls.get(call_id, "unknown_tool")
        self._emit("subagent_tool_end", {"tool_name": tool_name, "call_id": call_id})

    # ------------------------------------------------------------------
    # Typed event handlers
    # ------------------------------------------------------------------

    def _on_langgraph_messages_chunk(self, event: RemoteMessageChunk) -> None:
        if event.content:
            self._emit_token_delta(event.content)
        elif event.content_parts:
            self._emit_token_delta(
                flatten_content_to_text(event.content_parts, separator="", strip=False)
            )

        for tc in event.tool_calls:
            if not isinstance(tc, dict):
                continue
            tc_id = tc.get("id")
            tc_name = tc.get("name")
            if tc_id and tc_name:
                self._emit_tool_start(str(tc_name), str(tc_id), tc.get("args") or {})

    def _on_state_snapshot(self, event: RemoteStateSnapshot) -> None:
        if self.pending_interrupt is None and event.interrupt_raw:
            self.pending_interrupt = _extract_interrupt_value(event.interrupt_raw)

        if not event.messages:
            return

        self._emit_tool_ends_from_state(event.messages)
        self._extract_final_text_from_state(event.messages)

    def _on_chain_start_tools(self, input_data: Any) -> None:
        for tc in self._extract_tool_calls(input_data):
            name = tc.get("name", "")
            call_id = str(tc.get("id") or f"remote_{uuid4().hex[:10]}")
            self._emit_tool_start(str(name), call_id, tc.get("args") or {})

    def _on_chain_end_tools(self, messages: list[Any]) -> None:
        for msg in messages:
            if isinstance(msg, dict):
                tool_call_id = msg.get("tool_call_id")
                inner_tool_name = msg.get("name")
            else:
                tool_call_id = getattr(msg, "tool_call_id", None)
                inner_tool_name = getattr(msg, "name", None)
            if not tool_call_id:
                continue
            call_id = str(tool_call_id)
            self._open_tool_calls[call_id] = str(
                inner_tool_name or self._open_tool_calls.get(call_id, "unknown_tool")
            )
            self._emit_tool_end(call_id)

    def _on_openai_tool_start(self, event: ProviderToolStart) -> None:
        call_id = event.call_id or f"remote_{uuid4().hex[:10]}"
        self._emit_tool_start(event.name, call_id, event.arguments)

    def _on_openai_tool_end(self, call_id: str) -> None:
        self._emit_tool_end(call_id)

    # ------------------------------------------------------------------
    # State message helpers
    # ------------------------------------------------------------------

    def _emit_tool_ends_from_state(self, msgs: list[Any]) -> None:
        for msg in msgs:
            kwargs = _extract_message_kwargs(msg)
            if kwargs is None or kwargs.get("type") != "tool":
                continue
            tc_id = kwargs.get("tool_call_id")
            if tc_id and str(tc_id) in self._open_tool_calls:
                self._emit_tool_end(str(tc_id))

    def _extract_final_text_from_state(self, msgs: list[Any]) -> None:
        for msg in reversed(msgs):
            kwargs = _extract_message_kwargs(msg)
            if kwargs is None:
                continue
            if kwargs.get("type") not in {"ai", "AIMessage", "AIMessageChunk"}:
                continue
            if kwargs.get("tool_calls"):
                break
            content = kwargs.get("content")
            if isinstance(content, list):
                content = flatten_content_to_text(content, separator="", strip=False)
            if isinstance(content, str) and content.strip():
                self.final_text = content.strip()
            break

    @staticmethod
    def _extract_tool_calls(input_data: Any) -> list[dict[str, Any]]:
        if input_data is None:
            return []
        if isinstance(input_data, dict) and input_data.get("__type") == "tool_call_with_context":
            tc = input_data.get("tool_call", {}) or {}
            return [tc] if tc else []
        if isinstance(input_data, dict):
            messages = input_data.get("messages")
            if isinstance(messages, list) and messages:
                return _tool_calls_from_messages(messages)
        if isinstance(input_data, list) and input_data:
            first = input_data[0]
            if isinstance(first, dict) and "name" in first and "id" in first:
                return [tc for tc in input_data if isinstance(tc, dict)]
            return _tool_calls_from_messages(input_data)
        return []


# ------------------------------------------------------------------
# Module-level helpers
# ------------------------------------------------------------------


def _extract_message_kwargs(msg: Any) -> dict[str, Any] | None:
    """Unwrap LangChain envelope or return bare dict."""
    if not isinstance(msg, dict):
        return None
    kwargs = msg.get("kwargs")
    if isinstance(kwargs, dict):
        return kwargs
    return msg


def _tool_calls_from_messages(messages: list[Any]) -> list[dict[str, Any]]:
    for msg in reversed(messages):
        tcs = (
            msg.get("tool_calls") or []
            if isinstance(msg, dict)
            else getattr(msg, "tool_calls", None) or []
        )
        if tcs:
            return [tc for tc in tcs if isinstance(tc, dict)]
    return []
