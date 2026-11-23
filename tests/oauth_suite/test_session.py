from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response

from kibo_fwk.oauth.session import (
    CookiePolicy,
    InMemorySessionStore,
    RedisSessionStore,
    SessionRecord,
    clear_session_cookie,
    cookie_secure,
    new_session_id,
    write_session_cookie,
)


def _request(headers: dict[str, str] | None = None, scheme: str = "http") -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request(
        {
            "type": "http",
            "headers": raw,
            "scheme": scheme,
            "method": "GET",
            "path": "/",
            "query_string": b"",
            "server": ("h", 80),
        }
    )


def test_cookie_secure_policy_follows_the_deployment() -> None:
    auto = CookiePolicy()
    assert cookie_secure(auto, None) is True
    assert cookie_secure(auto, _request({"x-forwarded-proto": "https, http"})) is True
    assert cookie_secure(auto, _request({"x-forwarded-proto": "http"})) is False
    assert cookie_secure(auto, _request(scheme="https")) is True
    assert cookie_secure(auto, _request()) is False
    assert cookie_secure(CookiePolicy(secure="always"), _request()) is True
    assert cookie_secure(CookiePolicy(secure="never"), None) is False


def test_session_cookie_is_httponly_lax_and_clearable() -> None:
    policy = CookiePolicy(name="sid", domain="suite.local")
    response = Response()
    write_session_cookie(response, policy, "abc", 900, _request(scheme="https"))
    header = response.headers["set-cookie"]
    assert header.startswith("sid=abc") and "HttpOnly" in header and "Secure" in header
    assert "SameSite=lax" in header and "Domain=suite.local" in header and "Max-Age=900" in header
    cleared = Response()
    clear_session_cookie(cleared, policy)
    assert (
        'sid=""' in cleared.headers["set-cookie"] and "Max-Age=0" in cleared.headers["set-cookie"]
    )


async def test_in_memory_store_expires_on_inactivity() -> None:
    now = {"t": 1000.0}
    store = InMemorySessionStore(idle_seconds=60, clock=lambda: now["t"])
    record = SessionRecord(
        new_session_id(), "ana@corp.com", "s1", created_at=1000.0, last_seen_at=1000.0
    )
    await store.put(record)
    now["t"] = 1050.0
    assert (await store.get(record.session_id)) is record and record.last_seen_at == 1050.0
    now["t"] = 1111.0
    assert await store.get(record.session_id) is None
    assert await store.get("missing") is None
    await store.put(record)
    await store.delete(record.session_id)
    assert await store.get(record.session_id) is None


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int | None] = {}

    async def get(self, key: str):
        return self.data.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.data[key] = value
        self.ttls[key] = ex

    async def delete(self, *keys: str) -> None:
        for key in keys:
            self.data.pop(key, None)


async def test_redis_store_round_trips_and_slides_the_ttl() -> None:
    redis = FakeRedis()
    store = RedisSessionStore(redis, idle_seconds=1800)
    record = SessionRecord(
        "sid1",
        "ana@corp.com",
        "s1",
        access_token="at",
        refresh_token="rt",
        extra={"ws": 7},
    )
    await store.put(record)
    assert redis.ttls["kibo:session:sid1"] == 1800
    loaded = await store.get("sid1")
    assert loaded is not None and loaded.refresh_token == "rt" and loaded.extra == {"ws": 7}
    assert loaded.last_seen_at >= record.last_seen_at
    assert await store.get("nope") is None
    await store.delete("sid1")
    assert redis.data == {}
    assert SessionRecord.from_json(record.to_json()).email == "ana@corp.com"
