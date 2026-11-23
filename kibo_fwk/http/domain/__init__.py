"""HTTP domain layer: pure models, enums, and ports.

This layer groups the HTTP domain contracts and value objects:
- Config models
- Pydantic schemas
- Enums
- Ports (interfaces) for DI
"""

from __future__ import annotations

from kibo_fwk.http.domain.schema import HttpServerParams
from kibo_fwk.http.domain.enums import (
    AsgiServer,
    UploadStrategy,
    SseEventType,
    WebSocketCloseCode,
)
from kibo_fwk.http.domain.ports import (
    ContextFactoryPort,
    LoggerPort,
    TaskStorePort,
    UploadPolicyPort,
)

__all__ = [
    "HttpServerParams",
    "AsgiServer",
    "UploadStrategy",
    "SseEventType",
    "WebSocketCloseCode",
    "LoggerPort",
    "TaskStorePort",
    "ContextFactoryPort",
    "UploadPolicyPort",
]
