"""Configuration for the guardrails module.

All settings can be provided via constructor, env vars (prefix ``KIBO_GUARDRAILS_``),
or a ``.env`` file.

Example env vars::

    KIBO_GUARDRAILS_MODEL=openai/gpt-4o-mini
    KIBO_GUARDRAILS_BLOCKED_RESPONSE=Sorry, I cannot help with that.
"""

from __future__ import annotations

from typing import Optional

from kibo_fwk.settings.compat import LegacyPrefixSettings
from pydantic_settings import SettingsConfigDict


class GuardrailsConfig(LegacyPrefixSettings):
    """Configuration for NeMo Guardrails helpers.

    Example::

        from kibo_fwk.guardrails.config import GuardrailsConfig

        cfg = GuardrailsConfig()                             # defaults or env vars
        cfg = GuardrailsConfig(model="openai/gpt-4o")        # override in code
    """

    model_config = SettingsConfigDict(
        env_prefix="KIBO_GUARDRAILS_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    model: str = "openai/gpt-4o-mini"
    blocked_response: Optional[str] = None
