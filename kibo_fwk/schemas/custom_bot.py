"""Custom bot configuration schemas — shared between agents and the chatbot.

Unified Pydantic models that serve as both DTO (wire/cache) and domain object,
eliminating the need for separate VO classes and field-by-field mappers.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel


class SubagentConfig(BaseModel):
    """Configuration for a remote sub-agent attached to a custom bot."""

    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)

    id: str
    name: str
    description: str = ""
    description_prompt: str = ""
    collection_id: str = ""
    url: str = ""
    rag_type: str = ""
    oauth_provider: str | None = None


class IACapability(BaseModel):
    """An AI capability (MCP server) that can be attached to a custom bot."""

    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)

    id: str
    internal_name: str = ""
    display_name: str = ""
    description: str = ""
    url: str = ""
    requires_oauth: bool = False
    oauth_provider: str | None = None


class CustomBot(BaseModel):
    """Full custom bot configuration as stored in the database and Redis cache.

    Wire format uses camelCase (``descriptionPrompt``, ``ragType``, etc.)
    matching the JSON shape shared with ``the Kibo chat platform``.
    """

    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)

    id: str
    name: str
    description: str = ""
    description_prompt: str = ""
    is_public: bool = False
    kibo_model_id: str | None = None
    llm_model: str | None = None
    created_at: str | None = None
    rag_type: str = ""
    subagents: list[SubagentConfig] = Field(default_factory=list)
    ia_capabilities: list[IACapability] = Field(default_factory=list, alias="capabilities")

    @field_validator("subagents", "ia_capabilities", mode="before")
    @classmethod
    def _coerce_none_to_list(cls, v: list | None) -> list:
        return v if v is not None else []


__all__ = ["CustomBot", "IACapability", "SubagentConfig"]
