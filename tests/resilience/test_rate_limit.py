from __future__ import annotations

from kibo_fwk.resilience import MemoryTokenBucket, RedisTokenBucket


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class FakeSleep:
    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)
        self.clock.now += seconds


async def test_memory_bucket_allows_burst_then_throttles() -> None:
    clock = FakeClock()
    sleep = FakeSleep(clock)
    bucket = MemoryTokenBucket(rate_per_second=2, capacity=2, clock=clock, sleep=sleep)
    assert await bucket.wait_for_slot("k") == 0.0
    assert await bucket.wait_for_slot("k") == 0.0
    assert await bucket.wait_for_slot("k") == 0.5
    assert sleep.calls == [0.5]
    clock.now += 10
    assert await bucket.wait_for_slot("k", tokens=2) == 0.0


class FakeRedis:
    """Ejecuta el script Lua de forma equivalente en Python."""

    def __init__(self) -> None:
        self.store: dict[str, tuple[float, float]] = {}
        self.calls: list[tuple[str, tuple]] = []

    async def eval(self, script: str, numkeys: int, key: str, *args) -> bytes:
        rate, capacity, now, wanted = (float(a) for a in args)
        self.calls.append((key, args))
        tokens, stamp = self.store.get(key, (capacity, now))
        tokens = min(capacity, tokens + (now - stamp) * rate)
        wait = 0.0 if tokens >= wanted else (wanted - tokens) / rate
        self.store[key] = (max(tokens - wanted, 0.0), now + wait)
        return str(wait).encode()


async def test_redis_bucket_uses_prefixed_key_and_sleeps_on_wait() -> None:
    clock = FakeClock()
    sleep = FakeSleep(clock)
    redis = FakeRedis()
    bucket = RedisTokenBucket(redis, 1, 1, prefix="t:", clock=clock, sleep=sleep)
    assert await bucket.wait_for_slot("hetzner") == 0.0
    assert await bucket.wait_for_slot("hetzner") == 1.0
    assert redis.calls[0][0] == "t:hetzner" and sleep.calls == [1.0]


async def test_redis_bucket_accepts_string_replies() -> None:
    class StringRedis(FakeRedis):
        async def eval(self, script: str, numkeys: int, key: str, *args) -> str:
            return (await super().eval(script, numkeys, key, *args)).decode()

    bucket = RedisTokenBucket(StringRedis(), 10, 10, clock=FakeClock())
    assert await bucket.wait_for_slot("x") == 0.0
