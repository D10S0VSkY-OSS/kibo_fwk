"""``ResilientAsyncClient``: httpx con limitación de tasa previa y reintentos.

Cada petición pide ficha al limitador (si lo hay), se envía y, si el estado
está en ``policy.retry_statuses``, se convierte en :class:`TransientHttpError`
con el ``Retry-After`` de la respuesta para que tenacity espere lo que el
proveedor pide. El resto de estados se devuelven tal cual: decidir qué es un
error de negocio es del adaptador.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from kibo_fwk.resilience.policy import RetryPolicy, TransientHttpError
from kibo_fwk.resilience.rate_limit import RateLimiter
from kibo_fwk.resilience.retry import retrying_for

Sleep = Callable[[float], Awaitable[None]]
Now = Callable[[], float]


def retry_after_seconds(response: httpx.Response, *, now: Now | None = None) -> float | None:
    """``Retry-After`` en segundos (entero o fecha HTTP); ``None`` si no viene."""
    raw = response.headers.get("retry-after")
    if raw is None:
        return None
    if raw.strip().isdigit():
        return float(raw.strip())
    try:
        when = parsedate_to_datetime(raw).timestamp()
    except (TypeError, ValueError):
        return None
    current = now() if now else _wall_clock()
    return max(when - current, 0.0)


def _wall_clock() -> float:
    import time

    return time.time()


class ResilientAsyncClient:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        policy: RetryPolicy | None = None,
        limiter: RateLimiter | None = None,
        limiter_key: str = "default",
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._client = client
        self._policy = policy or RetryPolicy()
        self._limiter = limiter
        self._limiter_key = limiter_key
        self._sleep = sleep

    async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        async for attempt in retrying_for(self._policy, sleep=self._sleep):
            with attempt:
                return await self._send_once(method, url, **kwargs)
        raise AssertionError("unreachable")  # pragma: no cover

    async def _send_once(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        if self._limiter is not None:
            await self._limiter.wait_for_slot(self._limiter_key)
        response = await self._client.request(method, url, **kwargs)
        if response.status_code in self._policy.retry_statuses:
            raise TransientHttpError(response, retry_after=retry_after_seconds(response))
        return response

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> ResilientAsyncClient:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()
