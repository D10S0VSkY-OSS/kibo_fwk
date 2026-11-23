"""SSE streaming helpers (LangServe-compatible typed event format).

All functions are stateless; they are used by ``KiboFwkRestApp`` but can
also be imported independently for custom streaming scenarios.
"""

from __future__ import annotations

import inspect
import json
from typing import Any, Callable, Optional

from pydantic import BaseModel
from starlette.responses import StreamingResponse

from kibo_fwk.http.domain.enums import SseEventType


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def serialize(obj: Any) -> str:
    """Serialize *obj* to JSON with safe fallbacks."""
    try:
        return json.dumps(obj, ensure_ascii=False)
    except (TypeError, ValueError):
        try:
            return json.dumps(str(obj), ensure_ascii=False)
        except Exception:
            return json.dumps({"error": "Serialization failed", "type": type(obj).__name__})


def serialize_output(obj: Any) -> str:
    """Serialize output, with native Pydantic model support."""
    if isinstance(obj, BaseModel):
        return obj.model_dump_json()
    return serialize(obj)


# ---------------------------------------------------------------------------
# SSE event formatting
# ---------------------------------------------------------------------------


def sse_event(event_type: SseEventType | str, data: Any) -> bytes:
    """Format a typed SSE event: ``event: <type>\\ndata: <json>\\n\\n``.

    *event_type* can be an :class:`SseEventType` enum member or a plain
    string for forward-compatibility.
    """
    name = event_type.value if isinstance(event_type, SseEventType) else event_type
    payload = serialize(data)
    return f"event: {name}\ndata: {payload}\n\n".encode("utf-8")


# ---------------------------------------------------------------------------
# Stream wrappers
# ---------------------------------------------------------------------------


async def wrap_async_stream(
    generator: Any,
    run_id: str,
    transform: Optional[Callable] = None,
):
    """Wrap an async generator with LangServe-style SSE events."""
    try:
        async for value in generator:
            data = transform(value) if transform else value
            yield sse_event(SseEventType.DATA, data)
    except Exception as exc:
        yield sse_event(
            SseEventType.DATA,
            {"message": str(exc), "type": type(exc).__name__},
        )
    yield sse_event(SseEventType.METADATA, {"run_id": run_id})
    yield sse_event(SseEventType.END, {})


def wrap_sync_stream(
    generator: Any,
    run_id: str,
    transform: Optional[Callable] = None,
):
    """Wrap a sync generator with LangServe-style SSE events."""
    try:
        for value in generator:
            data = transform(value) if transform else value
            yield sse_event(SseEventType.DATA, data)
    except Exception as exc:
        yield sse_event(
            SseEventType.DATA,
            {"message": str(exc), "type": type(exc).__name__},
        )
    yield sse_event(SseEventType.METADATA, {"run_id": run_id})
    yield sse_event(SseEventType.END, {})


# ---------------------------------------------------------------------------
# Response builder
# ---------------------------------------------------------------------------


def streaming_response(
    result: Any,
    run_id: str,
    transform: Optional[Callable] = None,
) -> StreamingResponse:
    """Build a ``StreamingResponse`` from a handler result.

    Handles async generators, sync generators, and plain values uniformly.
    """
    if inspect.isasyncgen(result):
        gen = wrap_async_stream(result, run_id, transform=transform)
    elif inspect.isgenerator(result):
        gen = wrap_sync_stream(result, run_id, transform=transform)
    else:
        try:
            value = transform(result) if transform else result
            data_event = sse_event(SseEventType.DATA, value)
        except Exception as exc:
            data_event = sse_event(
                SseEventType.DATA,
                {"message": str(exc), "type": type(exc).__name__},
            )

        async def _single():
            yield data_event
            yield sse_event(SseEventType.METADATA, {"run_id": run_id})
            yield sse_event(SseEventType.END, {})

        gen = _single()

    return StreamingResponse(gen, media_type="text/event-stream")
