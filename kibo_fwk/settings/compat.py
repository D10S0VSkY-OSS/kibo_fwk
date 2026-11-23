"""Lectura de variables de entorno ``KIBO_*`` compartida por los módulos de configuración."""

from __future__ import annotations

import os

from pydantic import AliasChoices
from pydantic_settings import BaseSettings


def env_choices(name: str, *also: str) -> AliasChoices:
    """Alias de validación: el nombre ``KIBO_*`` y cualquier alternativa explícita."""
    return AliasChoices(name, *also)


def getenv_compat(name: str, default: str = "") -> str:
    """``os.getenv`` que trata una variable vacía como ausente."""
    return os.getenv(name) or default


class LegacyPrefixSettings(BaseSettings):
    """Base de las configuraciones que leen su ``env_prefix`` (``KIBO_…``)."""
