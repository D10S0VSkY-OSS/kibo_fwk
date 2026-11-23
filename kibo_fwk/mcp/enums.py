from __future__ import annotations

from enum import Enum


class McpTransport(str, Enum):
    SSE = "sse"
    STREAMABLE_HTTP = "streamable-http"
