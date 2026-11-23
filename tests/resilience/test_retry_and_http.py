from __future__ import annotations

from email.utils import format_datetime
from datetime import UTC, datetime

import httpx
import pytest

from kibo_fwk.resilience import (
    ResilientAsyncClient,
    RetryPolicy,
    RetryableError,
    TransientHttpError,
    is_retryable,
    resilient_call,
    retry_after_seconds,
)


class FakeSleep:
    def __init__(self) -> None:
        self.calls: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def _client(handler, policy=None, sleep=None, limiter=None) -> ResilientAsyncClient:
    return ResilientAsyncClient(
        httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://p"),
        policy=policy,
        limiter=limiter,
        sleep=sleep or FakeSleep(),
    )


async def test_429_with_retry_after_waits_exactly_and_retries_once() -> None:
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "5"})
        return httpx.Response(200, json={"ok": True})

    sleep = FakeSleep()
    async with _client(handler, sleep=sleep) as client:
        response = await client.request("GET", "/servers")
    assert response.status_code == 200 and attempts["n"] == 2
    assert sleep.calls == [5.0]


async def test_5xx_uses_exponential_backoff_and_gives_up_after_max_attempts() -> None:
    sleep = FakeSleep()
    policy = RetryPolicy(max_attempts=3, initial_seconds=1, jitter_seconds=0, multiplier=2)
    client = _client(lambda request: httpx.Response(503), policy=policy, sleep=sleep)
    with pytest.raises(TransientHttpError) as error:
        await client.request("POST", "/x")
    assert error.value.status_code == 503 and "POST" in str(error.value)
    assert sleep.calls == [1.0, 2.0]


async def test_retry_after_is_capped_by_max_seconds() -> None:
    sleep = FakeSleep()
    policy = RetryPolicy(max_attempts=2, max_seconds=3)
    handler = lambda request: httpx.Response(429, headers={"Retry-After": "600"})  # noqa: E731
    with pytest.raises(TransientHttpError):
        await _client(handler, policy=policy, sleep=sleep).request("GET", "/")
    assert sleep.calls == [3.0]


async def test_non_retryable_status_is_returned_untouched() -> None:
    client = _client(lambda request: httpx.Response(404, json={"missing": True}))
    response = await client.request("GET", "/nope")
    assert response.status_code == 404
    await client.aclose()


async def test_transport_errors_are_retried() -> None:
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise httpx.ConnectTimeout("slow")
        return httpx.Response(200)

    response = await _client(handler).request("GET", "/")
    assert response.status_code == 200 and attempts["n"] == 3


async def test_limiter_is_consulted_before_each_attempt() -> None:
    class Limiter:
        keys: list[str] = []

        async def wait_for_slot(self, key: str, tokens: int = 1) -> float:
            self.keys.append(key)
            return 0.0

    limiter = Limiter()
    client = ResilientAsyncClient(
        httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))),
        limiter=limiter,
        limiter_key="hetzner",
    )
    await client.request("GET", "https://p/")
    assert limiter.keys == ["hetzner"]


def test_retry_after_parses_seconds_and_http_dates() -> None:
    def build(value: str | None) -> httpx.Response:
        headers = {} if value is None else {"Retry-After": value}
        return httpx.Response(429, headers=headers)

    assert retry_after_seconds(build(None)) is None
    assert retry_after_seconds(build(" 7 ")) == 7.0
    when = datetime(2030, 1, 1, tzinfo=UTC)
    stamp = format_datetime(when, usegmt=True)
    assert retry_after_seconds(build(stamp), now=lambda: when.timestamp() - 10) == 10.0
    assert retry_after_seconds(build(stamp), now=lambda: when.timestamp() + 10) == 0.0
    assert retry_after_seconds(build("not a date")) is None
    assert retry_after_seconds(build(stamp)) >= 0.0


async def test_resilient_call_decorator_retries_retryable_errors_only() -> None:
    sleep = FakeSleep()
    calls = {"n": 0}

    @resilient_call(RetryPolicy(max_attempts=3, jitter_seconds=0), sleep=sleep)
    async def flaky() -> str:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RetryableError("try again", retry_after=2)
        return "done"

    assert await flaky() == "done" and sleep.calls == [2.0]

    @resilient_call(sleep=sleep)
    async def broken() -> None:
        raise ValueError("business error")

    with pytest.raises(ValueError):
        await broken()
    assert len(sleep.calls) == 1  # el ValueError no se reintentó


async def test_policy_without_total_deadline_stops_by_attempts() -> None:
    sleep = FakeSleep()
    policy = RetryPolicy(max_attempts=2, max_total_seconds=None, jitter_seconds=0)

    @resilient_call(policy, sleep=sleep)
    async def always_fails() -> None:
        raise RetryableError("nope")

    with pytest.raises(RetryableError):
        await always_fails()
    assert len(sleep.calls) == 1


def test_is_retryable_classification() -> None:
    assert is_retryable(httpx.ReadTimeout("t")) and is_retryable(RetryableError("x"))
    status_error = httpx.HTTPStatusError("s", request=None, response=None)  # type: ignore[arg-type]
    assert not is_retryable(status_error)
