"""``resilient_call``: tenacity configurado con la :class:`RetryPolicy`.

La espera entre intentos es ``Retry-After`` cuando el error lo trae (429 y
503 bien educados) y, si no, backoff exponencial con jitter. Se relanza el
último error tal cual: el adaptador lo traduce a un error de dominio.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from collections.abc import Awaitable, Callable
from typing import Any, ParamSpec, TypeVar

from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception,
    stop_after_attempt,
    stop_after_delay,
    stop_any,
    wait_exponential_jitter,
)

from kibo_fwk.resilience.policy import RetryPolicy, is_retryable

P = ParamSpec("P")
T = TypeVar("T")
Sleep = Callable[[float], Awaitable[None]]
logger = logging.getLogger("kibo_fwk.resilience")


def _wait_for(policy: RetryPolicy) -> Callable[[RetryCallState], float]:
    backoff = wait_exponential_jitter(
        multiplier=policy.initial_seconds,
        max=policy.max_seconds,
        exp_base=policy.multiplier,
        jitter=policy.jitter_seconds,
    )

    def wait(state: RetryCallState) -> float:
        error = state.outcome.exception() if state.outcome else None
        retry_after = getattr(error, "retry_after", None)
        if retry_after is not None:
            return min(max(float(retry_after), 0.0), policy.max_seconds)
        return backoff(state)

    return wait


def _stop_for(policy: RetryPolicy) -> Any:
    attempts = stop_after_attempt(policy.max_attempts)
    if policy.max_total_seconds is None:
        return attempts
    return stop_any(attempts, stop_after_delay(policy.max_total_seconds))


def _log_retry(state: RetryCallState) -> None:
    error = state.outcome.exception() if state.outcome else None
    logger.warning(
        "%s: attempt %d failed (%s); retrying in %.2fs",
        state.fn.__qualname__ if state.fn else "call",
        state.attempt_number,
        error,
        state.idle_for,
    )


def retrying_for(policy: RetryPolicy, *, sleep: Sleep = asyncio.sleep) -> AsyncRetrying:
    """El ``AsyncRetrying`` que encarna la política (``sleep`` inyectable)."""
    return AsyncRetrying(
        retry=retry_if_exception(is_retryable),
        wait=_wait_for(policy),
        stop=_stop_for(policy),
        before_sleep=_log_retry,
        sleep=sleep,
        reraise=True,
    )


def resilient_call(
    policy: RetryPolicy | None = None, *, sleep: Sleep = asyncio.sleep
) -> Callable[[Callable[P, Awaitable[T]]], Callable[P, Awaitable[T]]]:
    """Decorador para corrutinas que hablan con el exterior."""
    chosen = policy or RetryPolicy()

    def decorate(function: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
        @functools.wraps(function)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            async for attempt in retrying_for(chosen, sleep=sleep):
                with attempt:
                    return await function(*args, **kwargs)
            raise AssertionError("unreachable")  # pragma: no cover

        return wrapper

    return decorate
