"""Lectura de variables de entorno ``KIBO_*`` compartida por los módulos de configuración.

Retrocompatibilidad: un despliegue que ya usaba otro prefijo (por ejemplo el de
un framework anterior) lo declara en ``KIBO_LEGACY_ENV_PREFIXES``, separado por
comas. Cada ``KIBO_X`` se lee primero con su nombre y después como ``<prefijo>X``
en ese orden, así el despliegue migra sus variables a su ritmo.
"""

from __future__ import annotations

import os

from pydantic import AliasChoices
from pydantic_settings import (
    BaseSettings,
    DotEnvSettingsSource,
    EnvSettingsSource,
    PydanticBaseSettingsSource,
)

PREFIX = "KIBO_"
LEGACY_PREFIXES_ENV = "KIBO_LEGACY_ENV_PREFIXES"


def legacy_prefixes() -> tuple[str, ...]:
    """Prefijos heredados declarados por el despliegue, en orden de preferencia."""
    raw = os.getenv(LEGACY_PREFIXES_ENV, "")
    return tuple(p.strip() for p in raw.split(",") if p.strip())


def legacy_names(name: str) -> tuple[str, ...]:
    """``KIBO_MCP_PORT`` → ``("OLD_MCP_PORT", …)``; otros nombres no tienen alternativa."""
    if not name.startswith(PREFIX):
        return ()
    rest = name[len(PREFIX) :]
    return tuple(prefix + rest for prefix in legacy_prefixes())


def env_choices(name: str, *also: str) -> AliasChoices:
    """Alias de validación: el nombre ``KIBO_*``, las alternativas explícitas y sus
    formas heredadas. Se evalúa al importar el módulo de configuración."""
    return AliasChoices(name, *also, *legacy_names(name))


def getenv_compat(name: str, default: str = "") -> str:
    """``os.getenv`` que trata una variable vacía como ausente y cae a los nombres heredados."""
    for candidate in (name, *legacy_names(name)):
        if value := os.getenv(candidate):
            return value
    return default


class LegacyPrefixSettings(BaseSettings):
    """Base de las configuraciones que leen su ``env_prefix`` (``KIBO_…``) y, si falta
    una variable, la misma con cada prefijo heredado."""

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        prefix = settings_cls.model_config.get("env_prefix", "") or ""
        legacy = legacy_names(prefix)
        env_file = settings_cls.model_config.get("env_file")
        return (
            init_settings,
            env_settings,
            *(EnvSettingsSource(settings_cls, env_prefix=p) for p in legacy),
            dotenv_settings,
            *(DotEnvSettingsSource(settings_cls, env_file=env_file, env_prefix=p) for p in legacy),
            file_secret_settings,
        )
