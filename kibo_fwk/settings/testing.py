"""Ayudas para tests: settings sin ``.env`` ni entorno del desarrollador."""

from __future__ import annotations

from typing import TypeVar

from kibo_fwk.settings import KiboSettings

S = TypeVar("S", bound=KiboSettings)


def settings_for(cls: type[S], **values: object) -> S:
    """Instancia ``cls`` ignorando el fichero ``.env``; ``values`` van por
    nombre de campo (``log_level=...``), no por variable de entorno."""
    return cls(_env_file=None, **values)  # ty: ignore[unknown-argument]
