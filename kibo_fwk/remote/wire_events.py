"""Typed wire events -- parsed once in wire_codec, consumed by stream_handler.

Each class models what the handler READS, not the raw wire shape. All the
isinstance/get defensive parsing lives in the parser functions below;
downstream code accesses clean attributes.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _FrozenDTO(BaseModel):
    model_config = ConfigDict(frozen=True)


class TokenDelta(_FrozenDTO):
    """A streaming text chunk from the LLM (any provider)."""

    content: str


class ToolStartEvent(_FrozenDTO):
    """A tool invocation announced by the sub-agent."""

    name: str
    call_id: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolEndEvent(_FrozenDTO):
    """A tool invocation completed by the sub-agent."""

    name: str
    call_id: str


class FinalTextEvent(_FrozenDTO):
    """The sub-agent's definitive answer text (e.g. rag_final_messages)."""

    content: str


class RemoteStateSnapshot(_FrozenDTO):
    """Remote agent state snapshot with messages and optional HITL interrupt."""

    messages: list[Any] = Field(default_factory=list)
    interrupt_raw: list[Any] | None = None


class RemoteMessageChunk(_FrozenDTO):
    """Remote agent streaming message chunk with optional tool_calls."""

    content: str = ""
    content_parts: list[Any] | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)


class ToolsExecutionStart(_FrozenDTO):
    """Remote agent started executing tools -- carries tool_call descriptors."""

    input_data: Any = None


class ToolsExecutionEnd(_FrozenDTO):
    """Remote agent finished executing tools -- carries result messages."""

    messages: list[Any] = Field(default_factory=list)


class ProviderToolStart(_FrozenDTO):
    """Provider-specific tool invocation start (function call announced)."""

    name: str
    call_id: str
    arguments: str = ""


class ProviderToolEnd(_FrozenDTO):
    """Provider-specific tool invocation completed."""

    call_id: str


WireEvent = (
    TokenDelta
    | ToolStartEvent
    | ToolEndEvent
    | FinalTextEvent
    | RemoteStateSnapshot
    | RemoteMessageChunk
    | ToolsExecutionStart
    | ToolsExecutionEnd
    | ProviderToolStart
    | ProviderToolEnd
)


# ------------------------------------------------------------------
# Per-event-type parsers
# ------------------------------------------------------------------

_RawDict = dict[str, Any]
_Parser = Callable[[_RawDict], WireEvent | None]


def _parse_chain_start_tools(raw: _RawDict) -> WireEvent | None:
    data = raw.get("data") or {}
    return ToolsExecutionStart(input_data=data.get("input"))


def _parse_chain_end_tools(raw: _RawDict) -> WireEvent | None:
    data = raw.get("data") or {}
    output = data.get("output") or {}
    msgs = output.get("messages", []) if isinstance(output, dict) else []
    return ToolsExecutionEnd(messages=msgs)


def _parse_chat_model_stream(raw: _RawDict) -> WireEvent | None:
    data = raw.get("data") or {}
    chunk = data.get("chunk", {})
    content = chunk.get("content") if isinstance(chunk, dict) else getattr(chunk, "content", None)
    return TokenDelta(content=_content_to_str(content))


def _parse_rag_final_messages(raw: _RawDict) -> WireEvent | None:
    data = raw.get("data") or {}
    msgs = data.get("messages", [])
    if not msgs:
        return None
    last = msgs[-1]
    content = last.get("content") if isinstance(last, dict) else getattr(last, "content", None)
    text = _text_from_content(content)
    return FinalTextEvent(content=text) if text else None


def _parse_langgraph_messages_chunk(raw: _RawDict) -> WireEvent | None:
    content = raw.get("content")
    content_str = content if isinstance(content, str) else ""
    content_parts = content if isinstance(content, list) else None
    return RemoteMessageChunk(
        content=content_str,
        content_parts=content_parts,
        tool_calls=raw.get("tool_calls") or [],
    )


def _parse_langgraph_values(raw: _RawDict) -> WireEvent | None:
    state = raw.get("state")
    if not isinstance(state, dict):
        return None
    return RemoteStateSnapshot(
        messages=state.get("messages") or [], interrupt_raw=state.get("__interrupt__")
    )


def _parse_chat_completion_chunk(raw: _RawDict) -> WireEvent | None:
    choices = raw.get("choices", [])
    if not (choices and isinstance(choices[0], dict)):
        return None
    delta = choices[0].get("delta", {})
    content = delta.get("content") if isinstance(delta, dict) else None
    return TokenDelta(content=content) if isinstance(content, str) else None


def _parse_openai_tool_start(raw: _RawDict) -> WireEvent | None:
    item = raw.get("item", {})
    if not (isinstance(item, dict) and item.get("type") == "function_call"):
        return None
    name = item.get("name", "")
    if not name:
        return None
    call_id = str(item.get("call_id") or item.get("id") or "")
    return ProviderToolStart(name=name, call_id=call_id, arguments=item.get("arguments") or "")


def _parse_openai_tool_end(raw: _RawDict) -> WireEvent | None:
    call_id = raw.get("item_id")
    return ProviderToolEnd(call_id=str(call_id)) if call_id else None


# ------------------------------------------------------------------
# Dispatch tables
# ------------------------------------------------------------------

_EVENT_PARSERS: dict[str, _Parser] = {
    "on_chat_model_stream": _parse_chat_model_stream,
    "rag_final_messages": _parse_rag_final_messages,
    "langgraph_messages_chunk": _parse_langgraph_messages_chunk,
    "langgraph_values": _parse_langgraph_values,
    "response.output_item.added": _parse_openai_tool_start,
    "response.function_call_arguments.done": _parse_openai_tool_end,
}

_CHAIN_PARSERS: dict[str, _Parser] = {
    "on_chain_start": _parse_chain_start_tools,
    "on_chain_end": _parse_chain_end_tools,
}

_OBJECT_PARSERS: dict[str, _Parser] = {
    "chat.completion.chunk": _parse_chat_completion_chunk,
}


# ------------------------------------------------------------------
# Public classifier
# ------------------------------------------------------------------


def classify_raw_event(raw: dict[str, Any]) -> WireEvent | None:
    """Parse a raw event dict into a typed WireEvent, or None if unrecognized."""
    et = raw.get("event", "")
    name = raw.get("name", "")

    if et in _CHAIN_PARSERS and name == "tools":
        return _CHAIN_PARSERS[et](raw)

    parser = _EVENT_PARSERS.get(et) or _OBJECT_PARSERS.get(raw.get("object", ""))
    return parser(raw) if parser else None


# ------------------------------------------------------------------
# Content helpers
# ------------------------------------------------------------------


def _content_to_str(content: Any) -> str:
    """Convert content to string WITHOUT stripping -- preserves inter-chunk whitespace."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                txt = part.get("text")
                if isinstance(txt, str):
                    parts.append(txt)
        return "".join(parts)
    return ""


def _text_from_content(content: Any) -> str:
    """Extract plain text from content, stripping whitespace (for final text)."""
    return _content_to_str(content).strip()


__all__ = [
    "ToolsExecutionEnd",
    "ToolsExecutionStart",
    "FinalTextEvent",
    "RemoteMessageChunk",
    "ProviderToolEnd",
    "ProviderToolStart",
    "RemoteStateSnapshot",
    "TokenDelta",
    "ToolEndEvent",
    "ToolStartEvent",
    "WireEvent",
    "classify_raw_event",
]
