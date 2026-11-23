from __future__ import annotations

import asyncio
from typing import AsyncGenerator, Generator

import pytest
from kibo_fwk.http.infrastructure import (
    streaming_response,
    wrap_async_stream,
    wrap_sync_stream,
    sse_event,
)


async def _agen() -> AsyncGenerator[int, None]:
    for i in range(2):
        await asyncio.sleep(0)
        yield i


def _gen() -> Generator[int, None, None]:
    yield 1
    yield 2


async def _agen_error() -> AsyncGenerator[int, None]:
    yield 0
    raise RuntimeError("boom")


def test_sse_event_accepts_str_event() -> None:
    data = sse_event("custom", {"x": 1})
    assert data.decode("utf-8").startswith("event: custom")


@pytest.mark.asyncio
async def test_wrap_async_stream_with_transform(monkeypatch) -> None:
    events = []
    async for chunk in wrap_async_stream(_agen(), run_id="rid", transform=lambda x: x * 2):
        events.append(chunk.decode("utf-8"))
    assert any("event: data" in e and "0" in e for e in events)
    assert any("event: data" in e and "2" in e for e in events)
    assert any("event: metadata" in e for e in events)
    assert any("event: end" in e for e in events)


def test_wrap_sync_stream_with_transform() -> None:
    events = [
        e.decode("utf-8") for e in wrap_sync_stream(_gen(), run_id="rid", transform=lambda x: x + 1)
    ]
    assert any("event: data" in e and "2" in e for e in events)
    assert any("event: data" in e and "3" in e for e in events)
    assert any("event: metadata" in e for e in events)
    assert any("event: end" in e for e in events)


@pytest.mark.asyncio
async def test_wrap_async_stream_error_branch() -> None:
    events = []
    async for e in wrap_async_stream(_agen_error(), run_id="rid"):
        events.append(e.decode("utf-8"))
    assert not any("Serialization failed" in e for e in events)
    # Error event should be represented in data payload
    assert any("boom" in e for e in events)
    assert any("event: end" in e for e in events)


def test_streaming_response_generators() -> None:
    # Sync generator
    resp_sync = streaming_response(_gen(), run_id="rid")
    assert resp_sync.media_type == "text/event-stream"
    # Async generator
    resp_async = streaming_response(_agen(), run_id="rid")
    assert resp_async.media_type == "text/event-stream"
