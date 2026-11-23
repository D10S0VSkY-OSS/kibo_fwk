"""Wire-format decoding: SSE/JSON/LangGraph payload normalisation."""

from __future__ import annotations

import json
import logging
from typing import Any

try:
    from langchain_core.load import loads as _lc_loads  # lazy: optional dep
except ImportError:
    _lc_loads = None

logger = logging.getLogger(__name__)

_MAX_DECODE_DEPTH = 3


def _safe_load_event(raw_data: str) -> Any:
    """Try multiple deserializers for SSE event payloads."""
    if _lc_loads is not None:
        try:
            return _lc_loads(raw_data)
        except Exception:  # noqa: BLE001 -- fallback to stdlib json
            pass
    try:
        return json.loads(raw_data)
    except (json.JSONDecodeError, ValueError):
        logger.debug(
            "[WIRE-CODEC] Unparseable SSE payload (len=%d): %.100s",
            len(raw_data),
            raw_data,
        )
        return None


def _iter_events_from_payload(raw_data: str, *, _depth: int = 0) -> list[dict[str, Any]]:
    """Normalize heterogeneous event payloads into a flat list of dict events."""
    if _depth >= _MAX_DECODE_DEPTH:
        return []

    parsed = _safe_load_event(raw_data)
    if parsed is None:
        return []

    if isinstance(parsed, str):
        return _handle_string_payload(parsed, _depth)

    if isinstance(parsed, dict):
        return _handle_dict_payload(parsed, _depth)

    if isinstance(parsed, list):
        return _handle_list_payload(parsed)

    return []


def _handle_string_payload(parsed: str, depth: int) -> list[dict[str, Any]]:
    text = parsed.strip()
    if text.startswith("data: "):
        return _split_sse_blocks(text, depth)
    inner = _safe_load_event(text)
    if isinstance(inner, (dict, list)):
        return _iter_events_from_payload(text, _depth=depth + 1)
    return []


def _handle_dict_payload(parsed: dict[str, Any], depth: int) -> list[dict[str, Any]]:
    maybe_kwargs = parsed.get("kwargs")
    if isinstance(maybe_kwargs, dict) and (
        "event" in maybe_kwargs or "type" in maybe_kwargs or "object" in maybe_kwargs
    ):
        return [maybe_kwargs]
    delta_value = parsed.get("delta")
    if isinstance(delta_value, str) and delta_value.strip().startswith("data: "):
        return _split_sse_blocks(delta_value, depth)
    return [parsed]


def _handle_list_payload(parsed: list[Any]) -> list[dict[str, Any]]:
    # LangGraph ``stream_mode=[...]`` emits ``[mode, payload]`` tuples.
    if len(parsed) == 2 and isinstance(parsed[0], str):
        mode, payload = parsed
        if mode == "messages" and isinstance(payload, list) and payload:
            return _decode_langgraph_messages_frame(payload)
        if mode == "values" and isinstance(payload, dict):
            return [{"event": "langgraph_values", "state": payload}]
    return [ev for ev in parsed if isinstance(ev, dict)]


def _split_sse_blocks(text: str, depth: int) -> list[dict[str, Any]]:
    """Split a multi-event SSE string and decode each block."""
    out: list[dict[str, Any]] = []
    for block in text.split("\n\n"):
        block = block.strip()
        if not block.startswith("data: "):
            continue
        out.extend(_iter_events_from_payload(block[6:].strip(), _depth=depth + 1))
    return out


def _decode_langgraph_messages_frame(payload: list[Any]) -> list[dict[str, Any]]:
    """Unwrap a LangGraph ``["messages", [chunk, metadata]]`` frame."""
    if not payload:
        return []
    chunk = payload[0]
    if isinstance(chunk, dict):
        kwargs = chunk.get("kwargs")
        if isinstance(kwargs, dict):
            return [{"event": "langgraph_messages_chunk", **kwargs}]
        return [{"event": "langgraph_messages_chunk", **chunk}]

    extracted: dict[str, Any] = {}
    for attr in ("content", "type", "tool_calls"):
        value = getattr(chunk, attr, None)
        if value is not None:
            extracted[attr] = value
    if not extracted:
        return []
    return [{"event": "langgraph_messages_chunk", **extracted}]
