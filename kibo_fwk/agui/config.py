"""Configuration for the AG-UI server.

All settings can be provided via:
1. **Constructor kwarg** — ``AguiServerConfig(host="0.0.0.0", port=9000)``
2. **Environment variable** — ``KIBO_AGUI_HOST=0.0.0.0``
3. **.env file** — loaded automatically from the working directory.
4. **Default** value defined in the class.

Priority: constructor > env var > .env > default.
"""

from __future__ import annotations

from kibo_fwk.settings.compat import LegacyPrefixSettings
from pydantic_settings import SettingsConfigDict


class AguiServerConfig(LegacyPrefixSettings):
    """Runtime configuration for ``KiboFwkAgui.run()``.

    Env-var prefix: ``KIBO_AGUI_`` (case-insensitive).

    Example::

        from kibo_fwk.agui.config import AguiServerConfig

        cfg = AguiServerConfig(host="0.0.0.0", port=9000)
        app.run(config=cfg)
    """

    model_config = SettingsConfigDict(
        env_prefix="KIBO_AGUI_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8000
    reload: bool = False
    server: str = "uvicorn"
