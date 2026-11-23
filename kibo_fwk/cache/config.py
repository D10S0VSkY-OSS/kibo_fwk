"""Configuration for the cache module.

All settings can be provided via constructor, env vars (prefix ``KIBO_CACHE_``),
or a ``.env`` file.

Example env vars::

    KIBO_CACHE_BACKEND=redis
    KIBO_CACHE_URL=redis://localhost:6379/0
    KIBO_CACHE_NAMESPACE=myapp
    KIBO_CACHE_TTL=600
"""

from __future__ import annotations

from typing import Optional

from kibo_fwk.settings.compat import LegacyPrefixSettings
from pydantic_settings import SettingsConfigDict


class CacheConfig(LegacyPrefixSettings):
    """Cache backend configuration.

    Example::

        from kibo_fwk.cache.config import CacheConfig

        cfg = CacheConfig()                          # defaults or env vars
        cfg = CacheConfig(backend="redis", ttl=600)  # override in code
    """

    model_config = SettingsConfigDict(
        env_prefix="KIBO_CACHE_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    backend: str = "memory"
    url: Optional[str] = None
    namespace: str = "kibo"
    ttl: Optional[int] = None
