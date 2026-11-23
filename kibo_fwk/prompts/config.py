"""Configuration for the prompts module.

All settings can be provided via constructor, env vars, or a ``.env`` file.

The Langfuse connection fields reuse the standard ``LANGFUSE_*`` env vars
(shared with the observability module).  Prompt-specific settings use the
``KIBO_PROMPTS_`` prefix.

Example env vars::

    LANGFUSE_HOST=https://langfuse.example.com
    LANGFUSE_PUBLIC_KEY=pk-lf-...
    LANGFUSE_SECRET_KEY=sk-lf-...
    KIBO_PROMPTS_CACHE_TTL=600
    KIBO_PROMPTS_DEFAULT_LABEL=production
"""

from __future__ import annotations

from typing import Optional

from pydantic import Field
from kibo_fwk.settings.compat import env_choices
from pydantic_settings import BaseSettings, SettingsConfigDict


class PromptsConfig(BaseSettings):
    """Configuration for :class:`~kibo_fwk.prompts.PromptManager`.

    Langfuse connection fields (``host``, ``public_key``, ``secret_key``)
    read from the standard ``LANGFUSE_*`` env vars.  Prompt-specific
    fields use the ``KIBO_PROMPTS_`` prefix.

    Example::

        from kibo_fwk.prompts.config import PromptsConfig

        cfg = PromptsConfig()  # reads from env + .env automatically
        cfg = PromptsConfig(cache_ttl=600, default_label="staging")
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # --- Langfuse connection (standard env vars) ---
    host: Optional[str] = Field(
        default=None,
        validation_alias="LANGFUSE_HOST",
    )
    public_key: Optional[str] = Field(
        default=None,
        validation_alias="LANGFUSE_PUBLIC_KEY",
    )
    secret_key: Optional[str] = Field(
        default=None,
        validation_alias="LANGFUSE_SECRET_KEY",
    )

    # --- Prompt settings (KIBO_PROMPTS_ prefix) ---
    cache_ttl: int = Field(
        default=300,
        validation_alias=env_choices("KIBO_PROMPTS_CACHE_TTL"),
    )
    default_label: Optional[str] = Field(
        default="production",
        validation_alias=env_choices("KIBO_PROMPTS_DEFAULT_LABEL"),
    )
