"""Configuration for the memory module.

All settings can be provided via constructor, env vars (prefix ``KIBO_MEMORY_``),
or a ``.env`` file.

Example env vars::

    KIBO_MEMORY_MAX_MESSAGES=200
    KIBO_MEMORY_TTL_SECONDS=3600
"""

from __future__ import annotations

from typing import Optional

from kibo_fwk.settings.compat import LegacyPrefixSettings
from pydantic_settings import SettingsConfigDict


class ShortMemoryConfig(LegacyPrefixSettings):
    """Configuration for :class:`~kibo_fwk.memory.ShortMemory`.

    Example::

        from kibo_fwk.memory.config import ShortMemoryConfig

        cfg = ShortMemoryConfig()                         # defaults or env vars
        cfg = ShortMemoryConfig(max_messages=200, ttl_seconds=3600)
    """

    model_config = SettingsConfigDict(
        env_prefix="KIBO_MEMORY_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    max_messages: int = 100
    ttl_seconds: Optional[float] = None
