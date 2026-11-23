"""Sesión opaca: cookie con un identificador y almacén en servidor.

El navegador solo ve ``session_id`` (HttpOnly, Secure según despliegue,
SameSite=Lax). El :class:`SessionRecord` con los tokens del proveedor de identidad vive en un
:class:`SessionStore` (memoria en desarrollo, Redis en producción) con caducidad
por inactividad; revocar es borrar el registro.
"""

from __future__ import annotations

import json
import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Protocol

from starlette.requests import Request
from starlette.responses import Response

SecurePolicy = Literal["auto", "always", "never"]


@dataclass(frozen=True)
class CookiePolicy:
    name: str = "kibo_session"
    secure: SecurePolicy = "auto"
    samesite: Literal["lax", "strict"] = "lax"
    domain: str | None = None
    path: str = "/"


def cookie_secure(policy: CookiePolicy, request: Request | None) -> bool:
    if policy.secure != "auto":
        return policy.secure == "always"
    if request is None:
        return True
    forwarded = request.headers.get("x-forwarded-proto")
    if forwarded:
        return forwarded.split(",", 1)[0].strip().lower() == "https"
    return request.url.scheme == "https"


def write_session_cookie(
    response: Response,
    policy: CookiePolicy,
    value: str,
    max_age: int,
    request: Request | None = None,
) -> None:
    response.set_cookie(
        key=policy.name,
        value=value,
        max_age=max_age,
        httponly=True,
        secure=cookie_secure(policy, request),
        samesite=policy.samesite,
        domain=policy.domain,
        path=policy.path,
    )


def clear_session_cookie(
    response: Response, policy: CookiePolicy, request: Request | None = None
) -> None:
    response.delete_cookie(
        key=policy.name,
        path=policy.path,
        domain=policy.domain,
        secure=cookie_secure(policy, request),
        samesite=policy.samesite,
        httponly=True,
    )


def new_session_id() -> str:
    return secrets.token_urlsafe(32)


@dataclass
class SessionRecord:
    session_id: str
    email: str
    subject: str
    name: str | None = None
    idp: str | None = None
    access_token: str | None = None
    refresh_token: str | None = None
    access_expires_at: float | None = None
    created_at: float = field(default_factory=time.time)
    last_seen_at: float = field(default_factory=time.time)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str | bytes) -> SessionRecord:
        return cls(**json.loads(raw))


class SessionStore(Protocol):
    async def get(self, session_id: str) -> SessionRecord | None: ...

    async def put(self, record: SessionRecord) -> None: ...

    async def delete(self, session_id: str) -> None: ...


class InMemorySessionStore:
    """Para desarrollo y tests: caducidad por inactividad en memoria."""

    def __init__(self, idle_seconds: float, clock=time.time) -> None:
        self._idle = idle_seconds
        self._clock = clock
        self._records: dict[str, SessionRecord] = {}

    async def get(self, session_id: str) -> SessionRecord | None:
        record = self._records.get(session_id)
        if record is None:
            return None
        if self._clock() - record.last_seen_at > self._idle:
            del self._records[session_id]
            return None
        record.last_seen_at = self._clock()
        return record

    async def put(self, record: SessionRecord) -> None:
        self._records[record.session_id] = record

    async def delete(self, session_id: str) -> None:
        self._records.pop(session_id, None)


class RedisLike(Protocol):
    async def get(self, key: str) -> bytes | str | None: ...

    async def set(self, key: str, value: str, ex: int | None = None) -> Any: ...

    async def delete(self, *keys: str) -> Any: ...


class RedisSessionStore:
    """Sesiones en Redis: la clave caduca a los ``idle_seconds`` y cada lectura
    renueva el plazo (sesión deslizante). Funciona con ``redis.asyncio.Redis``."""

    def __init__(
        self, redis: RedisLike, idle_seconds: int, *, prefix: str = "kibo:session:"
    ) -> None:
        self._redis = redis
        self._idle = idle_seconds
        self._prefix = prefix

    def _key(self, session_id: str) -> str:
        return f"{self._prefix}{session_id}"

    async def get(self, session_id: str) -> SessionRecord | None:
        raw = await self._redis.get(self._key(session_id))
        if raw is None:
            return None
        record = SessionRecord.from_json(raw)
        record.last_seen_at = time.time()
        await self.put(record)
        return record

    async def put(self, record: SessionRecord) -> None:
        await self._redis.set(self._key(record.session_id), record.to_json(), ex=self._idle)

    async def delete(self, session_id: str) -> None:
        await self._redis.delete(self._key(session_id))
