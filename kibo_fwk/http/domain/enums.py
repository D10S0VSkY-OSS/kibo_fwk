from __future__ import annotations

from enum import Enum


class AsgiServer(str, Enum):
    UVICORN = "uvicorn"
    HYPERCORN = "hypercorn"


class UploadStrategy(str, Enum):
    MEMORY = "memory"
    TEMPFILE = "tempfile"
    STREAM = "stream"


class SseEventType(str, Enum):
    DATA = "data"
    METADATA = "metadata"
    END = "end"


class WebSocketCloseCode(int, Enum):
    POLICY_VIOLATION = 1008
    INTERNAL_ERROR = 1011
