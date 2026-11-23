"""Configuration for the observability module (Langfuse).

All settings can be provided via:
1. **Constructor kwarg** — ``ObservabilityConfig(host="https://...")``
2. **Environment variable** — ``LANGFUSE_HOST=https://...``
3. **.env file** — loaded automatically from the working directory.
4. **Default** value defined in each class.

All settings use the standard ``LANGFUSE_`` prefix so the SDK picks
them up natively (e.g. ``LANGFUSE_HOST``, ``LANGFUSE_ENABLED``).

Priority: constructor > env var > .env > default.
"""

from __future__ import annotations

from typing import Optional

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class ObservabilityConfig(BaseSettings):
    """Configuration for Langfuse observability helpers.

    Standard Langfuse env vars (``LANGFUSE_PUBLIC_KEY``, ``LANGFUSE_SECRET_KEY``,
    ``LANGFUSE_HOST``) are read by the Langfuse SDK itself.  This settings
    class exposes them for explicit override and adds Kibo-specific knobs.

    Example::

        from kibo_fwk.observability.config import ObservabilityConfig

        cfg = ObservabilityConfig(
            host="https://langfuse.example.com",
        )
    """

    model_config = SettingsConfigDict(
        env_prefix="LANGFUSE_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # Connection
    host: Optional[str] = None
    public_key: Optional[str] = None
    secret_key: Optional[SecretStr] = None

    # Kibo-level behaviour (env: LANGFUSE_ENABLED)
    enabled: bool = True
