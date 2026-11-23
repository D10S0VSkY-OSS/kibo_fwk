"""KiboFwkRestClient - HTTP client for KiboFwkRestApp servers (LangServe-compatible)."""

from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator, Dict, List, Optional, Union

import httpx

from kibo_fwk.http.infrastructure.config import HttpClientConfig
from kibo_fwk.shared.logger import create_logger
from kibo_fwk.shared.tls import CertManager, MTLSConfig


class KiboFwkRestClient:
    """HTTP client for KiboFwkRestApp servers (LangServe-compatible).

    All methods follow the LangServe envelope convention:
        - ``invoke(payload)`` -> unwrapped output
        - ``invoke_raw(payload)`` -> full ``{"output": ..., "callback_events": [], "metadata": {...}}``
        - ``stream(payload)`` -> yields data chunks from typed SSE
        - ``stream_raw(payload)`` -> yields ``(event_type, data)`` tuples
        - ``stream_log(payload)`` -> yields intermediate log entries with ``ops``
        - ``batch(payloads)`` -> list of unwrapped outputs
        - ``batch_raw(payloads)`` -> full ``{"output": [...], "callback_events": [], "metadata": {...}}``

    Example:
        async with KiboFwkRestClient("http://localhost:8080", api_key="sk-abc") as client:
            result = await client.invoke({"prompt": "Hello"})

    Streaming example:
        async with KiboFwkRestClient("http://localhost:8080", api_key="sk-abc") as client:
            async for chunk in client.stream({"prompt": "Hello"}):
                print(chunk)

    Config-based example:
        cfg = HttpClientConfig(base_url="http://my-server:8080", timeout=60)
        async with KiboFwkRestClient(config=cfg) as client:
            result = await client.invoke({"prompt": "Hello"})
    """

    def __init__(
        self,
        base_url: str = "http://localhost:8080",
        api_key: Optional[str] = None,
        timeout: float = 120.0,
        *,
        config: Optional[HttpClientConfig] = None,
        mtls: Union[bool, MTLSConfig, CertManager] = False,
    ):
        if config is not None:
            base_url = config.base_url
            api_key = config.api_key or api_key
            timeout = config.timeout
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout
        self._mtls = mtls
        self._client: Optional[httpx.AsyncClient] = None
        self.logger = create_logger("kibo_fwk.agent_client")

    def _ensure_connected(self) -> None:
        """Raise if the client has not been connected via ``async with``."""
        if self._client is None:
            raise RuntimeError(
                "Client not connected. Use 'async with KiboFwkRestClient(...) as client:'."
            )

    def _require_client(self) -> httpx.AsyncClient:
        """Return the underlying AsyncClient guaranteed to be connected."""
        self._ensure_connected()
        assert self._client is not None
        return self._client

    def _headers(self) -> Dict[str, str]:
        headers: Dict[str, str] = {}
        if self._api_key:
            headers["X-API-Key"] = self._api_key
        return headers

    async def __aenter__(self):
        from kibo_fwk.shared.tls import _resolve_mtls

        client_kwargs: Dict[str, Any] = {
            "base_url": self._base_url,
            "timeout": self._timeout,
            "headers": self._headers(),
        }

        cert_manager = await asyncio.to_thread(_resolve_mtls, self._mtls)
        if cert_manager is not None:
            client_kwargs.update(cert_manager.client_ssl_kwargs())

        self._client = httpx.AsyncClient(**client_kwargs)
        return self

    async def __aexit__(self, *args):
        if self._client:
            await self._client.aclose()
            self._client = None

    # -- SSE parsing (shared by stream and stream_log) --

    async def _stream_sse(
        self,
        endpoint: str,
        payload: Any,
        config: Optional[Dict[str, Any]] = None,
    ) -> AsyncIterator[tuple]:
        """POST to an SSE endpoint and yield ``(event_type, data)`` tuples.

        Shared implementation for ``stream_raw`` and ``stream_log_raw``.
        """
        self._ensure_connected()
        body: Dict[str, Any] = {"input": payload}
        if config is not None:
            body["config"] = config

        client = self._require_client()
        async with client.stream("POST", endpoint, json=body) as response:
            response.raise_for_status()
            current_event = "data"
            async for line in response.aiter_lines():
                if line.startswith("event: "):
                    current_event = line[7:].strip()
                elif line.startswith("data: "):
                    raw = line[6:]
                    try:
                        data = json.loads(raw)
                    except json.JSONDecodeError:
                        data = raw
                    yield (current_event, data)

    # -- Invoke --

    async def invoke(self, payload: Any, *, config: Optional[Dict[str, Any]] = None) -> Any:
        """POST /invoke - Send a request and return the unwrapped output.

        Args:
            payload: The input to send (becomes ``{"input": payload}``).
            config: Optional config dict forwarded in the envelope.

        Returns:
            The ``output`` field from the response envelope.
        """
        response = await self.invoke_raw(payload, config=config)
        return response.get("output")

    async def invoke_raw(
        self, payload: Any, *, config: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """POST /invoke - Send a request and return the full response envelope.

        Returns:
            ``{"output": ..., "callback_events": [], "metadata": {"run_id": ..., "feedback_tokens": []}}``
        """
        self._ensure_connected()
        body: Dict[str, Any] = {"input": payload}
        if config is not None:
            body["config"] = config
        client = self._require_client()
        response = await client.post("/invoke", json=body)
        response.raise_for_status()
        return response.json()

    # -- Stream --

    async def stream(
        self, payload: Any, *, config: Optional[Dict[str, Any]] = None
    ) -> AsyncIterator[Any]:
        """POST /stream - Stream data chunks from LangServe-style SSE.

        Yields only the ``data`` event payloads (parsed JSON).
        """
        async for event_type, data in self.stream_raw(payload, config=config):
            if event_type == "data":
                yield data

    async def stream_raw(
        self, payload: Any, *, config: Optional[Dict[str, Any]] = None
    ) -> AsyncIterator[tuple]:
        """POST /stream - Stream all typed SSE events.

        Yields ``(event_type, data)`` tuples where ``event_type`` is one
        of ``"data"``, ``"metadata"``, ``"error"``, or ``"end"``.
        """
        async for event in self._stream_sse("/stream", payload, config=config):
            yield event

    # -- Batch --

    async def batch(
        self,
        payloads: List[Any],
        *,
        config: Optional[Dict[str, Any]] = None,
    ) -> List[Any]:
        """POST /batch - Send multiple inputs and return unwrapped outputs.

        Args:
            payloads: List of inputs.
            config: Optional config dict forwarded in the envelope.

        Returns:
            List of outputs (one per input).
        """
        response = await self.batch_raw(payloads, config=config)
        return response.get("output", [])

    async def batch_raw(
        self,
        payloads: List[Any],
        *,
        config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """POST /batch - Send multiple inputs and return the full response envelope.

        Returns:
            ``{"output": [...], "callback_events": [], "metadata": {"run_ids": [...], "feedback_tokens": []}}``
        """
        self._ensure_connected()
        body: Dict[str, Any] = {"inputs": payloads}
        if config is not None:
            body["config"] = config
        client = self._require_client()
        response = await client.post("/batch", json=body)
        response.raise_for_status()
        return response.json()

    # -- Stream Log --

    async def stream_log(
        self, payload: Any, *, config: Optional[Dict[str, Any]] = None
    ) -> AsyncIterator[Any]:
        """POST /stream_log - Stream intermediate log entries.

        Yields only the ``data`` event payloads (dicts with ``ops``).
        """
        async for event_type, data in self.stream_log_raw(payload, config=config):
            if event_type == "data":
                yield data

    async def stream_log_raw(
        self, payload: Any, *, config: Optional[Dict[str, Any]] = None
    ) -> AsyncIterator[tuple]:
        """POST /stream_log - Stream all typed SSE events.

        Yields ``(event_type, data)`` tuples.
        """
        async for event in self._stream_sse("/stream_log", payload, config=config):
            yield event

    # -- Schemas --

    async def input_schema(self) -> Dict[str, Any]:
        """GET /input_schema - Retrieve the input JSON Schema."""
        client = self._require_client()
        response = await client.get("/input_schema")
        response.raise_for_status()
        return response.json()

    async def output_schema(self) -> Dict[str, Any]:
        """GET /output_schema - Retrieve the output JSON Schema."""
        client = self._require_client()
        response = await client.get("/output_schema")
        response.raise_for_status()
        return response.json()

    async def config_schema(self) -> Dict[str, Any]:
        """GET /config_schema - Retrieve the config JSON Schema."""
        client = self._require_client()
        response = await client.get("/config_schema")
        response.raise_for_status()
        return response.json()

    # -- Health --

    async def ping(self) -> Dict[str, Any]:
        """Check server health via GET /ping."""
        client = self._require_client()
        response = await client.get("/ping")
        response.raise_for_status()
        return response.json()
