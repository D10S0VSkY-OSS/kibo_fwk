"""Resiliencia para clientes externos: reintentos con backoff exponencial y
jitter (tenacity), respeto de ``Retry-After`` en 429/503, y limitación de
tasa propia (token bucket en memoria o Redis) para no provocar 429.

Uso típico en un adaptador de infraestructura::

    limiter = RedisTokenBucket(redis, rate_per_second=5, capacity=10)
    client = ResilientAsyncClient(
        httpx.AsyncClient(base_url=...), limiter=limiter, limiter_key="hetzner"
    )
    response = await client.request("GET", "/servers")

O sobre cualquier corrutina::

    @resilient_call(RetryPolicy(max_attempts=4))
    async def fetch(): ...
"""

from kibo_fwk.resilience.http import ResilientAsyncClient, retry_after_seconds
from kibo_fwk.resilience.policy import (
    RetryPolicy,
    RetryableError,
    TransientHttpError,
    is_retryable,
)
from kibo_fwk.resilience.rate_limit import (
    MemoryTokenBucket,
    RateLimiter,
    RedisTokenBucket,
)
from kibo_fwk.resilience.retry import resilient_call, retrying_for

__all__ = [
    "MemoryTokenBucket",
    "RateLimiter",
    "RedisTokenBucket",
    "ResilientAsyncClient",
    "RetryPolicy",
    "RetryableError",
    "TransientHttpError",
    "is_retryable",
    "resilient_call",
    "retry_after_seconds",
    "retrying_for",
]
