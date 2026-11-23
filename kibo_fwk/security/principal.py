"""Quién llama: el único tipo de principal que ven los endpoints."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

PrincipalKind = Literal["user", "pat", "internal", "service"]
MACHINE_KINDS: frozenset[str] = frozenset({"internal", "service"})


@dataclass(frozen=True)
class Principal:
    """Identidad resuelta para una petición.

    ``user``: persona con sesión (cookie opaca o bearer del proveedor de identidad).
    ``pat``: persona a través de un token personal de acceso (superficie acotada).
    ``internal``: otro servicio con la clave interna.
    ``service``: servicio con clave de servicio, opcionalmente en
    nombre de una persona (``on_behalf_of``).
    """

    kind: PrincipalKind
    subject: str
    email: str | None = None
    name: str | None = None
    service_name: str | None = None
    source: str | None = None
    claims: dict[str, Any] = field(default_factory=dict)

    @property
    def is_machine(self) -> bool:
        return self.kind in MACHINE_KINDS

    @property
    def is_person(self) -> bool:
        return not self.is_machine

    @classmethod
    def user(
        cls,
        email: str,
        *,
        name: str | None = None,
        source: str = "session",
        **claims: Any,
    ) -> Principal:
        return cls(
            "user",
            email.strip().lower(),
            email.strip().lower(),
            name,
            None,
            source,
            claims,
        )

    @classmethod
    def internal(cls, service_name: str) -> Principal:
        return cls(
            "internal",
            f"internal:{service_name}",
            None,
            None,
            service_name,
            "internal-key",
        )

    @classmethod
    def service(cls, service_name: str, on_behalf_of: str | None = None) -> Principal:
        if on_behalf_of:
            email = on_behalf_of.strip().lower()
            return cls("user", email, email, None, service_name, "service-key")
        return cls(
            "service",
            f"service:{service_name}",
            None,
            None,
            service_name,
            "service-key",
        )
