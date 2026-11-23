from __future__ import annotations

import pytest
from kibo_fwk.http.infrastructure import sse_event, streaming_response
from kibo_fwk.http.domain import SseEventType

# Ensure these modules are imported for coverage
import kibo_fwk.http.infrastructure as _adapters  # noqa: F401
import kibo_fwk.shared.middleware as _middleware  # noqa: F401


def test_sse_event_formatting() -> None:
    payload = {"a": 1}
    data = sse_event(SseEventType.DATA, payload)
    text = data.decode("utf-8")
    assert text.startswith("event: data\n")
    assert "\n\n" in text
    assert '"a": 1' in text


@pytest.mark.asyncio
async def test_streaming_response_with_plain_value() -> None:
    resp = streaming_response({"ok": True}, run_id="rid-1")
    assert resp.media_type == "text/event-stream"
    # Consume the async iterator and verify SSE frames
    chunks: list[bytes] = []
    async for chunk in resp.body_iterator:  # type: ignore[attr-defined]
        chunks.append(chunk)
    text = b"".join(chunks).decode("utf-8")
    # Contains a data event with the serialized payload
    assert "event: data\n" in text
    assert 'data: {"ok": true}\n\n' in text
    # Contains metadata with run_id
    assert "event: metadata\n" in text
    assert '"run_id": "rid-1"' in text
    # Ends with END event
    assert "event: end\n" in text
