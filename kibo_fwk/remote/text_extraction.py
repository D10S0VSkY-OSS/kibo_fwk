"""Text extraction from heterogeneous response/SSE payloads."""

from __future__ import annotations

import json
import logging
from typing import Any

from kibo_fwk.remote.wire_codec import _iter_events_from_payload
from kibo_fwk.remote.wire_events import FinalTextEvent, TokenDelta, classify_raw_event

logger = logging.getLogger(__name__)


def _extract_text_from_response_payload(payload: dict[str, Any]) -> str | None:
    """Best-effort extraction of useful text from common JSON agent payloads."""
    for key in ("answer", "output", "response", "content", "text", "final_answer"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            msg = first.get("message")
            if isinstance(msg, dict):
                content = msg.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
    return None


def _extract_text_from_sse_text(raw_text: str) -> str | None:
    """Fallback extractor when remote replies with SSE even for non-streaming calls."""
    text_parts: list[str] = []
    final_text: str | None = None
    for line in raw_text.splitlines():
        line = line.strip()
        if not line.startswith("data: "):
            continue
        data = line[6:].strip()
        if not data:
            continue
        try:
            raw_event = json.loads(data)
        except (json.JSONDecodeError, ValueError):
            logger.debug("[TEXT-EXTRACT] Skipping unparseable SSE line: %.100s", data)
            continue
        if not isinstance(raw_event, dict):
            continue
        event = classify_raw_event(raw_event)
        match event:
            case FinalTextEvent(content=c):
                final_text = c
            case TokenDelta(content=c) if c:
                text_parts.append(c)
    if final_text:
        return final_text
    if text_parts:
        return "".join(text_parts).strip()
    return None


def _extract_text_from_mixed_payload(raw_text: str) -> str | None:
    """Extract text from mixed SSE/JSON/plain payloads with or without ``data:`` prefix."""
    final_text: str | None = None
    text_parts: list[str] = []

    candidates: list[str] = []
    for block in raw_text.split("\n\n"):
        b = block.strip()
        if not b:
            continue
        candidates.append(b[6:].strip() if b.startswith("data: ") else b)

    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        candidates.append(stripped[6:].strip() if stripped.startswith("data: ") else stripped)

    for payload_str in candidates:
        for raw_event in _iter_events_from_payload(payload_str):
            event = classify_raw_event(raw_event)
            match event:
                case FinalTextEvent(content=c):
                    final_text = c
                case TokenDelta(content=c) if c:
                    text_parts.append(c)

    if final_text:
        return final_text
    if text_parts:
        return "".join(text_parts).strip()
    return None


def _resolve_final_text(
    *,
    handler: Any,
    raw_text: str,
    subagent_name: str,
) -> str:
    """Pick the final string to return from the proxy tool.

    The ``handler`` parameter is duck-typed (reads ``handler.final_text`` and
    ``handler.text_buffer``). In production it is always a
    ``_RemoteStreamHandler`` instance; the type is ``Any`` here to avoid a
    forward reference to a submodule that does not yet exist at this point
    in the package split.

    Resolution order:
    1. ``handler.final_text`` if the remote emitted ``rag_final_messages``.
    2. JSON body with a recognised key (``answer``, ``response``, ...).
    3. Concatenated ``text_buffer`` (streamed ``on_chat_model_stream`` chunks).
    4. SSE fallback parser over the raw text.
    5. Mixed-payload fallback parser.
    6. Trimmed raw body or a sentinel message.
    """
    if handler.final_text:
        return handler.final_text

    try:
        data = json.loads(raw_text)
        if isinstance(data, dict):
            extracted = _extract_text_from_response_payload(data)
            if extracted:
                return extracted
            return json.dumps(data, ensure_ascii=False)
        if isinstance(data, list):
            return json.dumps(data, ensure_ascii=False)
    except (json.JSONDecodeError, ValueError):
        pass

    if handler.text_buffer:
        return "".join(handler.text_buffer).strip()

    sse_text = _extract_text_from_sse_text(raw_text)
    if sse_text:
        return sse_text
    mixed_text = _extract_text_from_mixed_payload(raw_text)
    if mixed_text:
        return mixed_text

    if raw_text.strip():
        if 'data: {"event"' in raw_text or 'data: {\\"event\\"' in raw_text:
            return f"Remote subagent '{subagent_name}' returned a non-standard stream payload."
        return raw_text.strip()
    return "No response received from the remote external agent."
