"""Configuration for the A2A server and client.

All settings can be provided via:
1. **Constructor kwarg** — ``A2AServerConfig(host="0.0.0.0", port=9000)``
2. **Environment variable** — ``KIBO_A2A_HOST=0.0.0.0``
3. **.env file** — loaded automatically from the working directory.
4. **Default** value defined in each class.

Priority: constructor > env var > .env > default.
"""

from __future__ import annotations

from pydantic import SecretStr
from kibo_fwk.settings.compat import LegacyPrefixSettings
from pydantic_settings import SettingsConfigDict


class A2AServerConfig(LegacyPrefixSettings):
    """Runtime configuration for ``KiboFwkAgentA2A.run()``.

    Env-var prefix: ``KIBO_A2A_`` (case-insensitive).

    Example::

        from kibo_fwk.a2a.config import A2AServerConfig

        cfg = A2AServerConfig(host="0.0.0.0", port=9000)
        app.run(config=cfg)
    """

    model_config = SettingsConfigDict(
        env_prefix="KIBO_A2A_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8000
    reload: bool = False
    server: str = "uvicorn"
    run_url: str = "http://localhost:8000"


class A2AClientConfig(LegacyPrefixSettings):
    """Configuration for ``KiboFwkA2AClient``.

    Env-var prefix: ``KIBO_A2A_CLIENT_`` (case-insensitive).

    Example::

        from kibo_fwk.a2a.config import A2AClientConfig

        cfg = A2AClientConfig(base_url="http://agent:9000", timeout=60)
        async with KiboFwkA2AClient(config=cfg) as client:
            resp = await client.send("Hello!")
    """

    model_config = SettingsConfigDict(
        env_prefix="KIBO_A2A_CLIENT_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    base_url: str = "http://localhost:8000"
    timeout: float = 120.0
    bearer_token: SecretStr = SecretStr("")
    api_key: SecretStr = SecretStr("")
