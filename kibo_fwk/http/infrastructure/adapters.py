"""Default implementations of the HTTP-module ports.

These adapters preserve the behaviour that ``KiboFwkRestApp`` had before
the DI refactor.  Users may replace any of them via the constructor to
customise logging, task tracking, context creation, or upload validation.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any, Optional

from kibo_fwk.http.infrastructure.config import ServerLimits
from kibo_fwk.http.domain.constants import BYTES_PER_MB
from kibo_fwk.http.domain.enums import UploadStrategy
from kibo_fwk.http.domain.ports import (
    AppPorts,
    ContextFactoryPort,
    ErrorHandlerPort,
    LoggerPort,
    TaskStorePort,
    UploadPolicyPort,
)
from kibo_fwk.shared.entities import RequestContext
from kibo_fwk.shared.logger import create_logger

REQUEST_ID_HEADER = "x-request-id"
SESSION_ID_HEADER = "x-session-id"


# ---------------------------------------------------------------------------
# Task store
# ---------------------------------------------------------------------------


class DefaultTaskStore:
    """In-memory, thread-safe task store.

    ``threading.Lock`` (not ``asyncio.Lock``) is intentional — task
    tracking may be accessed from sync handlers running in a thread
    executor.  Critical sections are very short (dict ops) so
    event-loop blocking is negligible.
    """

    def __init__(self) -> None:
        self._tasks: dict[str, dict[str, Any]] = {}
        self._cancelled: set[str] = set()
        self._lock = threading.Lock()

    # -- mutations -----------------------------------------------------------

    def add(self, name: str, client_id: Optional[str] = None) -> str:
        with self._lock:
            task_id = str(uuid.uuid4())
            self._tasks[task_id] = {
                "name": name,
                "start_time": time.time(),
                "client_id": client_id,
                "asyncio_task": None,
            }
            return task_id

    def complete(self, task_id: str) -> bool:
        with self._lock:
            return self._tasks.pop(task_id, None) is not None

    def cancel(self, task_id: str, client_id: Optional[str] = None) -> bool:
        """Cancel a task.

        Raises:
            KeyError: task not found.
            PermissionError: caller is not the task owner.
        """
        with self._lock:
            info = self._tasks.get(task_id)
            if info is None:
                raise KeyError(task_id)

            owner = info.get("client_id")
            if owner is not None and owner != client_id:
                raise PermissionError(task_id)

            asyncio_task = info.get("asyncio_task")
            self._tasks.pop(task_id, None)
            self._cancelled.add(task_id)

        if asyncio_task is not None and not asyncio_task.done():
            asyncio_task.cancel()
        return True

    def is_cancelled(self, task_id: str) -> bool:
        """Return ``True`` only if the task was explicitly cancelled."""
        with self._lock:
            return task_id in self._cancelled

    # -- queries -------------------------------------------------------------

    def list_for_client(self, client_id: Optional[str] = None) -> list[dict]:
        with self._lock:
            return [
                {
                    "task_id": tid,
                    "name": info["name"],
                    "running_seconds": round(time.time() - info["start_time"], 1),
                }
                for tid, info in self._tasks.items()
                if client_id is None or info.get("client_id") == client_id
            ]

    @property
    def has_active(self) -> bool:
        with self._lock:
            return bool(self._tasks)

    # -- asyncio task linkage ------------------------------------------------

    def set_asyncio_task(self, task_id: str, task: Any) -> None:
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id]["asyncio_task"] = task


# ---------------------------------------------------------------------------
# Context factory
# ---------------------------------------------------------------------------


class DefaultContextFactory:
    """Builds :class:`RequestContext` from Starlette ``Request`` / ``WebSocket``."""

    def build(self, request: Any) -> RequestContext:
        headers = dict(request.headers)
        client_id = getattr(getattr(request, "state", None), "client_id", None)
        user_email = getattr(getattr(request, "state", None), "user_email", None)
        oauth_claims = getattr(getattr(request, "state", None), "oauth_claims", None)
        ctx = RequestContext(
            request_id=headers.get(REQUEST_ID_HEADER, str(uuid.uuid4())),
            session_id=headers.get(SESSION_ID_HEADER),
            client_id=client_id,
            headers=headers,
            request=request,
            # propagate OAuth-derived context when present
            user_email=user_email,
            oauth_claims=oauth_claims,
        )
        # Expose oauth session helper when present
        try:
            oauth_session = getattr(getattr(request, "state", None), "oauth", None)
            if oauth_session is not None:
                setattr(ctx, "oauth", oauth_session)
        except Exception:
            pass
        return ctx


# ---------------------------------------------------------------------------
# Upload policy
# ---------------------------------------------------------------------------


class DefaultUploadPolicy:
    """Upload-constraint validation driven by :class:`ServerLimits`."""

    def __init__(self, limits: ServerLimits) -> None:
        self._max_file_bytes = max(0, limits.max_upload_file_mb) * BYTES_PER_MB
        self._max_total_bytes = max(0, limits.max_upload_total_mb) * BYTES_PER_MB
        self._max_files = max(0, limits.max_upload_files)
        self._b64 = limits.upload_b64
        self._b64_max_bytes = max(0, limits.upload_b64_max_mb) * BYTES_PER_MB
        self._b64_small_max_bytes = max(0, limits.upload_b64_small_max_mb) * BYTES_PER_MB
        self._strategy = limits.upload_strategy
        self._chunk_size_bytes_value = max(1, limits.upload_chunk_size_kb) * 1024
        self._temp_dir_value = limits.upload_temp_dir or None
        self._spool_threshold_bytes_value = max(0, limits.upload_spool_threshold_mb) * BYTES_PER_MB
        self._reject = limits.reject_on_limit

    def accept_file(self, current_count: int) -> bool:
        """Return ``True`` if another file can be accepted."""
        if self._max_files and current_count >= self._max_files:
            if self._reject:
                raise ValueError(f"Too many files in upload (> {self._max_files})")
            return False
        return True

    def validate_file_size(self, filename: str, size: int) -> None:
        if self._max_file_bytes and size > self._max_file_bytes and self._reject:
            raise ValueError(f"File '{filename}' too large ({size} bytes > {self._max_file_bytes})")

    def validate_total_size(self, total_bytes: int) -> None:
        if self._max_total_bytes and total_bytes > self._max_total_bytes and self._reject:
            raise ValueError(
                f"Total upload size too large ({total_bytes} bytes > {self._max_total_bytes})"
            )

    def should_encode_b64(self, size: int) -> bool:
        if not self._b64:
            return False
        return self._b64_max_bytes == 0 or size <= self._b64_max_bytes

    # --- New helpers for streaming/tempfile strategies -----------------------
    def should_include_b64_small(self, size: int) -> bool:
        if not self._b64:
            return False
        if self._b64_small_max_bytes == 0:
            return True
        return size <= self._b64_small_max_bytes

    def strategy(self) -> UploadStrategy:
        return self._strategy

    def chunk_size_bytes(self) -> int:
        return self._chunk_size_bytes_value

    def temp_dir(self) -> Optional[str]:
        return self._temp_dir_value

    def spool_threshold_bytes(self) -> int:
        return self._spool_threshold_bytes_value


# ---------------------------------------------------------------------------
# Error handler
# ---------------------------------------------------------------------------


class DefaultErrorHandler:
    """Default implementation: JSONDecodeError->400, timeout->504, everything else->500."""

    def handle(self, exc: Exception) -> tuple[int, dict]:
        if isinstance(exc, json.JSONDecodeError):
            return 400, {"detail": f"Invalid JSON: {exc}"}
        if isinstance(exc, TimeoutError):
            return 504, {"detail": str(exc) or "The handler did not finish in time"}
        return 500, {"detail": str(exc) or type(exc).__name__}


# ---------------------------------------------------------------------------
# Default components builder
# ---------------------------------------------------------------------------


def build_default_ports(limits: ServerLimits, debug: bool = False) -> AppPorts:
    """Create default DI components for the HTTP server."""
    task_store: TaskStorePort = DefaultTaskStore()
    context_factory: ContextFactoryPort = DefaultContextFactory()
    upload_policy: UploadPolicyPort = DefaultUploadPolicy(limits)
    logger: LoggerPort = create_logger("kibo_fwk.agent", debug)
    error_handler: ErrorHandlerPort = DefaultErrorHandler()
    return AppPorts(
        task_store=task_store,
        context_factory=context_factory,
        upload_policy=upload_policy,
        logger=logger,
        error_handler=error_handler,
    )
