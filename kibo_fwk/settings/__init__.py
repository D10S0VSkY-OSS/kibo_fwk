"""Base de settings tipados (pydantic-settings) para los servicios hechos con kibo_fwk.

Cada servicio define ``class Settings(KiboSettings)`` y añade sus campos con
alias explícitos: el nombre de la variable de entorno es parte del contrato.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class KiboSettings(BaseSettings):
    """Base común: lee ``.env``, ignora variables vacías y claves desconocidas,
    y exige alias explícitos (el nombre de la variable es parte del contrato)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        populate_by_name=True,
    )


__all__ = ["KiboSettings"]
