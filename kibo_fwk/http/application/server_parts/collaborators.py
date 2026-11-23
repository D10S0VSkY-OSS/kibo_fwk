from __future__ import annotations

import asyncio
import base64
import contextvars
import functools
import inspect
import json
import os
import tempfile
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable, Dict, Optional

from pydantic import BaseModel

from kibo_fwk.http.domain.enums import UploadStrategy
from kibo_fwk.http.domain.ports import LoggerPort, TaskStorePort, UploadPolicyPort
from kibo_fwk.http.infrastructure.config import ServerLimits
from kibo_fwk.shared.entities import (
    BatchRequest,
    HealthStatus,
    InvokeRequest,
    RequestContext,
)


@functools.lru_cache(maxsize=None)
def _inspect_handler(handler: Any) -> tuple[bool, bool]:
    """Returns (is_async, takes_context). Cached by handler identity."""
    is_async = inspect.iscoroutinefunction(handler)
    sig = inspect.signature(handler)
    takes_ctx = len(sig.parameters) >= 2
    return is_async, takes_ctx


def to_log_entry(value: Any) -> dict:
    """Wrap a value as a stream_log ops entry if not already formatted."""
    if isinstance(value, dict) and "ops" in value:
        return value
    return {"ops": [{"op": "replace", "path": "", "value": value}]}


class HandlerRegistry:
    """Central store for registered handler functions and Pydantic schemas."""

    __slots__ = (
        "main",
        "uploads",
        "ping",
        "websocket",
        "stream_log",
        "input_schema",
        "output_schema",
        "config_schema",
    )

    def __init__(self) -> None:
        self.main: Optional[Callable] = None
        self.uploads: Dict[str, Callable] = {}
        self.ping: Optional[Callable] = None
        self.websocket: Optional[Callable] = None
        self.stream_log: Optional[Callable] = None
        self.input_schema: Optional[type[BaseModel]] = None
        self.output_schema: Optional[type[BaseModel]] = None
        self.config_schema: Optional[type[BaseModel]] = None

    @property
    def upload_names(self) -> str:
        return ", ".join(self.uploads)


class HealthManager:
    """Health-status logic: forced > custom ping > automatic (from task store)."""

    def __init__(self, tasks: TaskStorePort, logger: LoggerPort) -> None:
        self._tasks = tasks
        self._logger = logger
        self._forced: Optional[HealthStatus] = None

    async def status(self, ping_handler: Optional[Callable] = None) -> HealthStatus:
        if self._forced is not None:
            return self._forced
        if ping_handler is not None:
            try:
                result = ping_handler()
                if asyncio.iscoroutine(result):
                    result = await result
                return HealthStatus(result) if isinstance(result, str) else result
            except Exception as exc:
                self._logger.warning("Custom ping handler failed: %s", exc)
        return HealthStatus.BUSY if self._tasks.has_active else HealthStatus.HEALTHY

    def force(self, status: HealthStatus) -> None:
        self._forced = status

    def clear(self) -> None:
        self._forced = None


class RequestParser:
    """Parses and validates incoming JSON request bodies."""

    def __init__(self, limits: ServerLimits, logger: LoggerPort) -> None:
        self._limits = limits
        self._logger = logger

    async def parse_invoke(self, request: Any) -> InvokeRequest:
        raw = await request.body()
        self._check_size(raw, "Request")
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except UnicodeDecodeError as exc:
            raise json.JSONDecodeError(f"Invalid UTF-8: {exc}", "", 0)
        return InvokeRequest.model_validate(body)

    async def parse_batch(self, request: Any) -> BatchRequest:
        raw = await request.body()
        self._check_size(raw, "Batch")
        body = json.loads(raw.decode("utf-8")) if raw else {}
        batch = BatchRequest.model_validate(body)
        limit = max(0, self._limits.batch_inputs_limit)
        if limit and len(batch.inputs) > limit:
            raise ValueError(f"Too many inputs in batch ({len(batch.inputs)} > {limit})")
        return batch

    def _check_size(self, raw: bytes, label: str) -> None:
        if self._limits.log_payload_sizes:
            self._logger.debug("%s body size: %d bytes", label, len(raw))
        max_bytes = self._limits.max_json_body_bytes
        if max_bytes and len(raw) > max_bytes and self._limits.reject_on_limit:
            raise ValueError(f"JSON body too large ({len(raw)} bytes > {max_bytes} bytes)")


class InvokeDispatcher:
    """Executes handler functions (async/sync, context detection, timeout)."""

    @staticmethod
    def handler_takes_context(handler: Callable) -> bool:
        try:
            _, takes_ctx = _inspect_handler(handler)
            return takes_ctx
        except Exception:
            return False

    async def run(self, handler: Callable, payload: Any, context: RequestContext) -> Any:
        try:
            is_async, takes_ctx = _inspect_handler(handler)
        except Exception:
            is_async = inspect.iscoroutinefunction(handler)
            takes_ctx = False
        args = (payload, context) if takes_ctx else (payload,)
        if is_async:
            return await handler(*args)
        loop = asyncio.get_running_loop()
        ctx = contextvars.copy_context()
        return await loop.run_in_executor(None, ctx.run, handler, *args)

    async def run_with_timeout(
        self,
        handler: Callable,
        payload: Any,
        context: RequestContext,
        timeout_s: int,
    ) -> Any:
        coro = self.run(handler, payload, context)
        if timeout_s:
            return await asyncio.wait_for(coro, timeout=timeout_s)
        return await coro


class UploadProcessor:
    """Multipart form parser with automatic temp-file cleanup.

    Usage::

        async with processor.process(request) as payload:
            result = await dispatcher.run(handler, payload, context)
    """

    def __init__(self, policy: UploadPolicyPort) -> None:
        self._policy = policy

    @asynccontextmanager
    async def process(self, request: Any) -> AsyncIterator[dict]:
        """Parse multipart form, yield payload, clean up on exit."""
        form = await request.form()
        temp_files: list[str] = []
        try:
            payload = await self._parse_form(form, temp_files)
            yield payload
        finally:
            for tmp in temp_files:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            try:
                await form.close()
            except Exception:
                pass

    async def _parse_form(self, form: Any, temp_files: list[str]) -> dict:
        """Extract files and fields from the multipart form."""
        files: Dict[str, Dict[str, Any]] = {}
        fields: Dict[str, str] = {}
        total_bytes = 0
        file_count = 0

        strategy = self._policy.strategy()
        chunk_size = self._policy.chunk_size_bytes()
        temp_dir = self._policy.temp_dir()

        for key, value in form.multi_items():
            if hasattr(value, "read"):
                if not self._policy.accept_file(file_count):
                    continue
                file_count += 1

                filename = value.filename
                content_type = value.content_type
                size = 0
                entry: Dict[str, Any] = {
                    "filename": filename,
                    "content_type": content_type,
                }

                if strategy == UploadStrategy.MEMORY:
                    buf = bytearray()
                    while True:
                        chunk = await value.read(chunk_size)
                        if not chunk:
                            break
                        size += len(chunk)
                        total_bytes += len(chunk)
                        self._policy.validate_file_size(filename, size)
                        self._policy.validate_total_size(total_bytes)
                        buf.extend(chunk)
                    entry["size"] = size
                    entry["data"] = bytes(buf)
                    if self._policy.should_include_b64_small(size):
                        entry["data_b64"] = base64.b64encode(entry["data"]).decode("ascii")

                elif strategy == UploadStrategy.TEMPFILE:
                    with tempfile.NamedTemporaryFile(delete=False, dir=temp_dir or None) as tf:
                        path = tf.name
                        temp_files.append(path)
                        while True:
                            chunk = await value.read(chunk_size)
                            if not chunk:
                                break
                            size += len(chunk)
                            total_bytes += len(chunk)
                            self._policy.validate_file_size(filename, size)
                            self._policy.validate_total_size(total_bytes)
                            tf.write(chunk)
                    entry["size"] = size
                    entry["path"] = path
                    if self._policy.should_include_b64_small(size):
                        # Wrap blocking file read in a thread to avoid stalling the event loop.
                        raw = await asyncio.to_thread(Path(path).read_bytes)
                        entry["data_b64"] = base64.b64encode(raw).decode("ascii")

                else:
                    entry["size"] = None
                    entry["file"] = value

                files[key] = entry
            else:
                fields[key] = value

        return {"files": files, "fields": fields}
