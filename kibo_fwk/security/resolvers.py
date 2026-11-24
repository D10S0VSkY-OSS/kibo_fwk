"""Resolutores de principal: cada uno mira una credencial concreta y devuelve
un ``Principal`` o ``None``; ``PrincipalResolver`` los encadena en orden."""

from __future__ import annotations

import hmac
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Protocol

from starlette.requests import HTTPConnection

from kibo_fwk.oauth.ports import AuthPort
from kibo_fwk.security.principal import Principal

INTERNAL_KEY_HEADER = "X-Kibo-Internal-Key"
SERVICE_KEY_HEADER = "X-Kibo-Service-Key"
ON_BEHALF_OF_HEADER = "X-Kibo-On-Behalf-Of"


class SecurityError(Exception):
    """Fallo de la propia infraestructura de seguridad (nunca 'permitir')."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class Resolver(Protocol):
    async def resolve(self, connection: HTTPConnection) -> Principal | None: ...


def bearer_token(connection: HTTPConnection) -> str | None:
    scheme, _, token = connection.headers.get("authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


class BearerResolver:
    """Bearer firmado por el proveedor de identidad, validado con ``kibo_fwk.oauth``."""

    def __init__(self, auth: AuthPort) -> None:
        self._auth = auth

    async def resolve(self, connection: HTTPConnection) -> Principal | None:
        if bearer_token(connection) is None:
            return None
        claims = await self._auth.authenticate(dict(connection.scope["headers"]))
        email = self._auth.get_user_email(claims) if claims is not None else None
        if claims is None or not email:
            return None
        raw = claims.model_dump(exclude_none=True)
        extra = {key: value for key, value in raw.items() if key not in ("email", "name")}
        return Principal.user(email, name=raw.get("name"), source="bearer", **extra)


SessionLookup = Callable[[str], Awaitable[Principal | None]]


class SessionCookieResolver:
    """Cookie de sesión opaca: el producto aporta cómo se convierte en principal
    (almacén de sesiones); aquí solo se lee la cookie."""

    def __init__(self, cookie_name: str, lookup: SessionLookup) -> None:
        self._cookie_name = cookie_name
        self._lookup = lookup

    async def resolve(self, connection: HTTPConnection) -> Principal | None:
        session_id = connection.cookies.get(self._cookie_name)
        return await self._lookup(session_id) if session_id else None


def internal_key_matches(expected: str | None, presented: str | None) -> bool:
    """Constant-time check of a shared internal key (both sides stripped).

    For services that guard an internal, service-to-service API. An unset key
    never matches.
    """
    want = (expected or "").strip()
    got = (presented or "").strip()
    return bool(want) and bool(got) and hmac.compare_digest(want.encode(), got.encode())


def _first_header(connection: HTTPConnection, names: Sequence[str]) -> str | None:
    return next((connection.headers[n] for n in names if n in connection.headers), None)


class InternalKeyResolver:
    """Clave interna en cabecera; comparación en tiempo constante.
    Sin clave configurada responde 503: nunca se degrada a abierto."""

    def __init__(
        self,
        expected: Callable[[], str | None],
        *,
        service_name: str = "suite",
        header: str = INTERNAL_KEY_HEADER,
        also: Sequence[str] = (),
    ) -> None:
        self._expected = expected
        self._service_name = service_name
        # `also`: names a service sent before a rename, accepted after `header`.
        self._headers = (header, *also)

    async def resolve(self, connection: HTTPConnection) -> Principal | None:
        presented = _first_header(connection, self._headers)
        if presented is None:
            return None
        expected = self._expected()
        if not expected:
            raise SecurityError(503, "INTERNAL_KEY_NOT_CONFIGURED", "internal key not configured")
        if not internal_key_matches(expected, presented):
            raise SecurityError(401, "INTERNAL_KEY_INVALID", "invalid internal key")
        return Principal.internal(self._service_name)


class ServiceKeyResolver:
    """Clave de servicio (``servicio:clave``), opcionalmente en nombre de alguien."""

    def __init__(
        self,
        keys: Callable[[], Mapping[str, str]],
        *,
        header: str = SERVICE_KEY_HEADER,
        on_behalf_of_header: str = ON_BEHALF_OF_HEADER,
        also: Sequence[str] = (),
        on_behalf_of_also: Sequence[str] = (),
    ) -> None:
        self._keys = keys
        self._headers = (header, *also)
        self._on_behalf_of_headers = (on_behalf_of_header, *on_behalf_of_also)

    async def resolve(self, connection: HTTPConnection) -> Principal | None:
        presented = _first_header(connection, self._headers)
        if presented is None:
            return None
        matches = [
            name for name, key in self._keys().items() if hmac.compare_digest(key, presented)
        ]
        if not matches:
            raise SecurityError(401, "SERVICE_KEY_INVALID", "invalid service key")
        return Principal.service(matches[0], _first_header(connection, self._on_behalf_of_headers))


class PrincipalResolver:
    """Prueba los resolutores en orden y se queda con el primero que responde."""

    def __init__(self, resolvers: Sequence[Resolver]) -> None:
        self._resolvers = tuple(resolvers)

    async def resolve(self, connection: HTTPConnection) -> Principal | None:
        for resolver in self._resolvers:
            principal = await resolver.resolve(connection)
            if principal is not None:
                return principal
        return None
