"""Reintentos con esperas crecientes para tareas en segundo plano."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import TypeVar

T = TypeVar("T")
DEFAULT_DELAYS: tuple[float, ...] = (0.0, 2.0, 10.0, 60.0)
logger = logging.getLogger("kibo_fwk.retry")


async def retry_async(
    action: Callable[[], Awaitable[T]],
    *,
    what: str,
    delays: Sequence[float] = DEFAULT_DELAYS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Ejecuta ``action`` hasta que no lance; espera ``delays[i]`` antes del
    intento ``i``. Tras el último intento fallido relanza la excepción."""
    last: Exception | None = None
    for attempt, delay in enumerate(delays, start=1):
        if delay:
            await sleep(delay)
        try:
            return await action()
        except Exception as error:  # noqa: BLE001 — se registra y se reintenta
            last = error
            logger.warning("%s: attempt %d/%d failed: %s", what, attempt, len(delays), error)
    assert last is not None
    raise last
