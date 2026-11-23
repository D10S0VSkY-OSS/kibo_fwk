"""Token bucket para limitar la tasa hacia un proveedor por debajo de su cuota.

``wait_for_slot`` bloquea (durmiendo) hasta que hay ficha; nunca lanza. Con
Redis el cubo es compartido entre procesos (API y workers), en memoria sirve
para un solo proceso y para tests.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

Clock = Callable[[], float]
Sleep = Callable[[float], Awaitable[None]]

# Devuelve segundos a esperar (0 si había ficha). KEYS[1]=cubo; ARGV: rate,
# capacity, now, tokens_wanted.
_TAKE_LUA = """
local bucket = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local rate = tonumber(ARGV[1])
local capacity = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local wanted = tonumber(ARGV[4])
local tokens = tonumber(bucket[1])
local ts = tonumber(bucket[2])
if tokens == nil then tokens = capacity; ts = now end
tokens = math.min(capacity, tokens + (now - ts) * rate)
local wait = 0
if tokens >= wanted then
  tokens = tokens - wanted
else
  wait = (wanted - tokens) / rate
  tokens = 0
  now = now + wait
end
redis.call('HSET', KEYS[1], 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', KEYS[1], math.ceil(capacity / rate) + 1)
return tostring(wait)
"""


class RateLimiter(Protocol):
    async def wait_for_slot(self, key: str, tokens: int = 1) -> float:
        """Espera hasta poder consumir ``tokens``; devuelve lo que esperó."""
        ...


class MemoryTokenBucket:
    def __init__(
        self,
        rate_per_second: float,
        capacity: int,
        *,
        clock: Clock = time.monotonic,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._rate = rate_per_second
        self._capacity = capacity
        self._clock = clock
        self._sleep = sleep
        self._buckets: dict[str, tuple[float, float]] = {}

    def _take(self, key: str, wanted: int) -> float:
        now = self._clock()
        tokens, stamp = self._buckets.get(key, (float(self._capacity), now))
        tokens = min(self._capacity, tokens + (now - stamp) * self._rate)
        wait = 0.0 if tokens >= wanted else (wanted - tokens) / self._rate
        self._buckets[key] = (max(tokens - wanted, 0.0), now + wait)
        return wait

    async def wait_for_slot(self, key: str, tokens: int = 1) -> float:
        wait = self._take(key, tokens)
        if wait:
            await self._sleep(wait)
        return wait


class RedisTokenBucket:
    """Mismo cubo en Redis (script Lua atómico); ``redis`` es un cliente
    ``redis.asyncio`` o cualquier objeto con ``eval(script, numkeys, *args)``."""

    def __init__(
        self,
        redis: Any,
        rate_per_second: float,
        capacity: int,
        *,
        prefix: str = "kibo:ratelimit:",
        clock: Clock = time.time,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._redis = redis
        self._rate = rate_per_second
        self._capacity = capacity
        self._prefix = prefix
        self._clock = clock
        self._sleep = sleep

    async def wait_for_slot(self, key: str, tokens: int = 1) -> float:
        raw = await self._redis.eval(
            _TAKE_LUA,
            1,
            self._prefix + key,
            self._rate,
            self._capacity,
            self._clock(),
            tokens,
        )
        wait = float(raw.decode() if isinstance(raw, bytes) else raw)
        if wait:
            await self._sleep(wait)
        return wait
