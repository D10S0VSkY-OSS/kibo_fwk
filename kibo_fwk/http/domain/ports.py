"""Dependency-injection ports (interfaces) for the HTTP module.

Each protocol defines a single responsibility that ``KiboFwkRestApp``
delegates to.  Default implementations live in :mod:`kibo_fwk.http.adapters`.
"""

from __future__ import annotations

from typing import Any, NamedTuple, Optional, Protocol, runtime_checkable

from kibo_fwk.shared.entities import RequestContext


# ---------------------------------------------------------------------------
# Logger
# ---------------------------------------------------------------------------


@runtime_checkable
class LoggerPort(Protocol):
    """Minimal structured-logging interface.

    The standard-library ``logging.Logger`` satisfies this protocol
    out of the box, so ``create_logger(...)`` can be used as-is.
    """

    def info(self, msg: str, *args: Any, **kwargs: Any) -> None: ...
    def debug(self, msg: str, *args: Any, **kwargs: Any) -> None: ...
    def warning(self, msg: str, *args: Any, **kwargs: Any) -> None: ...
    def error(self, msg: str, *args: Any, **kwargs: Any) -> None: ...
    def log(self, level: int, msg: str, *args: Any, **kwargs: Any) -> None: ...


# ---------------------------------------------------------------------------
# Task store
# ---------------------------------------------------------------------------


@runtime_checkable
class TaskStorePort(Protocol):
    """Lifecycle tracking for async tasks."""

    def add(self, name: str, client_id: Optional[str] = None) -> str:
        """Register a new running task.  Returns a unique task id."""
        ...

    def complete(self, task_id: str) -> bool:
        """Mark a task as complete.  Returns ``True`` if it existed."""
        ...

    def cancel(self, task_id: str, client_id: Optional[str] = None) -> bool:
        """Cancel a task (ownership check included).

        Raises:
            KeyError: task not found.
            PermissionError: caller is not the task owner.
        """
        ...

    def is_cancelled(self, task_id: str) -> bool:
        """Return ``True`` only if the task was explicitly cancelled."""
        ...

    def list_for_client(self, client_id: Optional[str] = None) -> list[dict]:
        """Return a list of task dicts visible to *client_id*."""
        ...

    @property
    def has_active(self) -> bool:
        """``True`` when at least one task is running."""
        ...

    def set_asyncio_task(self, task_id: str, task: Any) -> None:
        """Attach the ``asyncio.Task`` object so it can be cancelled."""
        ...


# ---------------------------------------------------------------------------
# Context factory
# ---------------------------------------------------------------------------


@runtime_checkable
class ContextFactoryPort(Protocol):
    """Builds a :class:`RequestContext` from an incoming ASGI request."""

    def build(self, request: Any) -> RequestContext: ...


# ---------------------------------------------------------------------------
# Upload policy
# ---------------------------------------------------------------------------


@runtime_checkable
class UploadPolicyPort(Protocol):
    """Validates per-request upload constraints."""

    def accept_file(self, current_count: int) -> bool:
        """Return ``True`` if another file can still be accepted."""
        ...

    def validate_file_size(self, filename: str, size: int) -> None:
        """Raise ``ValueError`` if *size* exceeds the per-file limit."""
        ...

    def validate_total_size(self, total_bytes: int) -> None:
        """Raise ``ValueError`` if *total_bytes* exceeds the total limit."""
        ...

    def should_encode_b64(self, size: int) -> bool:
        """Return ``True`` if a base64 representation should be attached."""
        ...

    def should_include_b64_small(self, size: int) -> bool:
        """Return ``True`` if a small-file base64 representation should be attached."""
        ...

    def strategy(self) -> Any:
        """Return the active :class:`UploadStrategy`."""
        ...

    def chunk_size_bytes(self) -> int:
        """Return the chunk size in bytes for streamed reads."""
        ...

    def temp_dir(self) -> Optional[str]:
        """Return the directory for temporary upload files (or ``None``)."""
        ...

    def spool_threshold_bytes(self) -> int:
        """Return the spool threshold in bytes for ``SpooledTemporaryFile``."""
        ...


# ---------------------------------------------------------------------------
# Error handler
# ---------------------------------------------------------------------------


@runtime_checkable
class ErrorHandlerPort(Protocol):
    """Maps exceptions to (status_code, response_body_dict)."""

    def handle(self, exc: Exception) -> tuple[int, dict]: ...


# ---------------------------------------------------------------------------
# Grouped components container (type hints)
# ---------------------------------------------------------------------------


class AppPorts(NamedTuple):
    """Container for DI components used by the HTTP server."""

    task_store: TaskStorePort
    context_factory: ContextFactoryPort
    upload_policy: UploadPolicyPort
    logger: "LoggerPort"
    error_handler: "ErrorHandlerPort"
