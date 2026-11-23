"""HTTP infrastructure layer: concrete adapters and transport helpers.

Contains implementations that touch frameworks/files/network:
- Default adapters (task store, context factory, upload policy)
- Streaming helpers for SSE
"""

from __future__ import annotations

from kibo_fwk.http.infrastructure.adapters import (
    DefaultContextFactory,
    DefaultTaskStore,
    DefaultUploadPolicy,
    build_default_ports,
)
from kibo_fwk.http.infrastructure._streaming import (
    sse_event,
    streaming_response,
    wrap_async_stream,
    wrap_sync_stream,
)

__all__ = [
    "DefaultTaskStore",
    "DefaultContextFactory",
    "DefaultUploadPolicy",
    "build_default_ports",
    "sse_event",
    "streaming_response",
    "wrap_async_stream",
    "wrap_sync_stream",
]
