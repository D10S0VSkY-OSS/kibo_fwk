"""KiboFwkA2AClient - A2A protocol client wrapper."""

from __future__ import annotations

import asyncio
from typing import (
    Any,
    AsyncIterator,
    Dict,
    Optional,
    Protocol,
    Union,
    cast,
    runtime_checkable,
)

import httpx

from kibo_fwk.a2a.config import A2AClientConfig

try:
    # --- Re-export all public symbols from a2a-sdk client ---
    # This ensures kibo_fwk.a2a.client is never more limited than the SDK itself.
    from a2a.client import *  # noqa: F401, F403

    # Explicit imports used internally by KiboFwkA2AClient
    from a2a.client import (
        ClientConfig,
        ClientFactory,
        create_text_message_object,
    )
except ModuleNotFoundError as exc:
    raise ImportError(
        "A2A support requires optional dependencies. "
        "Install with: uv sync --extra a2a "
        "(or pip install 'kibo_fwk[a2a]')."
    ) from exc

from kibo_fwk.shared.logger import create_logger
from kibo_fwk.shared.tls import CertManager, MTLSConfig

# KiboFwkA2AClient is always exported; all SDK symbols come via wildcard above
__all__ = ["KiboFwkA2AClient"]


# ---------------------------------------------------------------------------
# Protocol for the underlying SDK client (defined first so we can type attrs)
# ---------------------------------------------------------------------------


@runtime_checkable
class _ClientProto(Protocol):
    def send_message(self, message: Any) -> AsyncIterator[Any]: ...
    async def aclose(self) -> None: ...


# ---------------------------------------------------------------------------
# Public wrapper
# ---------------------------------------------------------------------------


class KiboFwkA2AClient:
    """Client for A2A protocol servers.

    Security:
        Pass ``api_key`` for X-API-Key header auth (used by ApiKeyMiddleware),
        or ``bearer_token`` for Authorization Bearer header.

        Authentication is injected at the HTTP transport level,
        independent of A2A protocol specifics.

    Example:
        async with KiboFwkA2AClient("http://localhost:8000", api_key="sk-key") as client:
            response = await client.send("Hello!")
    """

    def __init__(
        self,
        base_url: str = "",
        timeout: float = 0,
        bearer_token: Optional[str] = None,
        api_key: Optional[str] = None,
        client_config: Optional[ClientConfig] = None,
        mtls: Union[bool, MTLSConfig, CertManager] = False,
        *,
        config: Optional[A2AClientConfig] = None,
    ):
        cfg = config or A2AClientConfig()
        self._base_url = (base_url or cfg.base_url).rstrip("/")
        self._timeout = timeout or cfg.timeout
        self._bearer_token = bearer_token or cfg.bearer_token.get_secret_value() or None
        self._api_key = api_key or cfg.api_key.get_secret_value() or None
        self._client_config = client_config
        self._mtls = mtls
        self._client: Optional[_ClientProto] = None
        self._card: Optional[Any] = None
        self._httpx_client: Optional[httpx.AsyncClient] = None
        self.logger = create_logger("kibo_fwk.a2a_client")

    async def _build_client_config(self) -> ClientConfig:
        """Build ClientConfig injecting auth headers via httpx.

        If the user already supplied a ``ClientConfig`` with its own
        ``httpx_client``, we respect it and do **not** create a new one
        (nor close it later in :meth:`close`).  Otherwise we build one
        ourselves with auth headers and optional mTLS settings.
        """
        config = self._client_config or ClientConfig()

        # Guard clause: respect a user-supplied httpx client and exit early
        if config.httpx_client is not None:
            self._httpx_client = None  # don't close a user-supplied client
            return config

        from kibo_fwk.shared.tls import _resolve_mtls

        # 1) Declare potential headers and filter out falsy values
        raw_headers = {
            "X-API-Key": self._api_key,
            "Authorization": f"Bearer {self._bearer_token}" if self._bearer_token else None,
        }
        headers = {k: v for k, v in raw_headers.items() if v}

        # 2) Base kwargs for httpx
        httpx_kwargs: Dict[str, Any] = {
            "headers": headers,
            "timeout": self._timeout,
        }

        # 3) Resolve mTLS extras and merge using dict union-update (3.9+)
        cert_manager = await asyncio.to_thread(_resolve_mtls, self._mtls)
        if cert_manager is not None:
            httpx_kwargs |= cert_manager.client_ssl_kwargs()

        # 4) Instantiate client and wire into config
        self._httpx_client = httpx.AsyncClient(**httpx_kwargs)
        config.httpx_client = self._httpx_client

        return config

    def _ensure_connected(self) -> None:
        """Raise if the client has not been connected via ``async with``."""
        if self._client is None:
            raise RuntimeError(
                "Client not connected. Use 'async with KiboFwkA2AClient(...) as client:'."
            )

    async def __aenter__(self) -> "KiboFwkA2AClient":
        config = await self._build_client_config()
        try:
            self._client = cast(
                _ClientProto,
                await ClientFactory.connect(
                    agent=self._base_url,
                    client_config=config,
                ),
            )
            # NOTE: The SDK does not expose a public accessor for the resolved
            # AgentCard yet; ``_card`` is an internal attribute.  If the SDK adds
            # a public property in the future this should be updated.
            self._card = getattr(self._client, "_card", None)
            return self
        except Exception:
            # If connection fails, clean up the httpx client we created to
            # avoid leaking the connection pool (__aexit__ won't run).
            if self._httpx_client is not None:
                await self._httpx_client.aclose()
                self._httpx_client = None
            raise

    def _require_client(self) -> _ClientProto:
        self._ensure_connected()
        assert self._client is not None
        return self._client

    async def __aexit__(self, *args: Any) -> None:
        await self.close()

    async def close(self) -> None:
        """Release all underlying connections.

        Closes **both** the SDK A2A client and our httpx transport.
        Uses nested try/finally so that the httpx connection pool is never
        leaked even if one of the cleanup steps raises.
        """
        try:
            if self._client is not None and hasattr(self._client, "aclose"):
                await self._client.aclose()
        finally:
            try:
                if self._httpx_client is not None:
                    await self._httpx_client.aclose()
            finally:
                self._httpx_client = None
                self._client = None
                self._card = None

    async def send(self, text: str) -> Any:
        """Send a text message and return the final response.
        This consumes the full event stream and returns only the **last**
        event (typically the completed task or final message).  Use
        :meth:`send_stream` if you need access to intermediate events.
        """
        client = self._require_client()
        message = create_text_message_object(content=text)
        result = None
        # send_message returns an async generator; iterate directly, do not await
        stream = client.send_message(message)
        async for event in stream:
            result = event
        if result is None:
            raise ValueError(f"A2A server returned an empty event stream for message: {text!r}")
        model_dump = getattr(result, "model_dump", None)
        if callable(model_dump):
            return model_dump(mode="json", exclude_none=True)
        return result

    async def send_stream(self, text: str) -> AsyncIterator[Any]:
        """Send a text message and yield every event from the stream.

        Unlike :meth:`send`, this returns intermediate events (progress
        updates, partial artifacts, etc.) as they arrive.

        Example::

            async with KiboFwkA2AClient("http://localhost:8000") as client:
                async for event in client.send_stream("Hello!"):
                    print(event)
        """
        client = self._require_client()
        message = create_text_message_object(content=text)
        # Delegate directly to the SDK async generator
        return client.send_message(message)

    @property
    def agent_card(self) -> Optional[Any]:
        """Access the resolved AgentCard."""
        return self._card
