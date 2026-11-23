"""Universal agent parameters — the shared contract between chatbot and agents."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


def _generate_user_question_id() -> str:
    return f"uq_{uuid.uuid4().hex}"


class AgentParams(BaseModel):
    """Parameters specific to a Kibo agent, extracted from the chat completion request.

    All fields use snake_case in Python and are accepted on the wire via
    ``populate_by_name=True``. Agents that need extra fields can subclass.
    """

    model_config = ConfigDict(populate_by_name=True, alias_generator=to_camel)

    # Identity
    session_id: uuid.UUID = Field(..., description="Unique chat session identifier")
    user_id: str = Field(..., description="Unique user identifier")
    kibo_model_id: uuid.UUID = Field(..., description="Unique Kibo model identifier")
    user_email: str = Field(..., description="User email address")
    user_name: str = Field(..., description="User display name")
    user_timezone: str | None = Field(
        default=None,
        description="Client-reported IANA timezone (e.g. 'Europe/Madrid'), used to render time-related context in the user's local time. None falls back to UTC.",
    )

    # Bot + RAG
    custom_bot_id: uuid.UUID = Field(
        ..., description="Custom bot identifier (web.custom_bot_config.id)"
    )
    collection_name: str = Field(
        ..., description="Qdrant collection name targeted by RAG retrieval"
    )

    # Thread / orchestration
    thread_id: str | None = Field(
        default=None,
        description="LangGraph thread identifier; auto-generated when omitted",
    )
    parent_thread_id: str | None = Field(
        default=None, description="Parent thread identifier for agent-to-agent calls"
    )
    user_question_id: str = Field(
        default_factory=_generate_user_question_id,
        alias="userQuestionId",
        description="Stable id for this user turn; auto-generated when omitted.",
    )

    # OAuth / credentials
    oauth_user_id: str | None = Field(
        default=None,
        description="better-auth user id used to look up OAuth tokens for capabilities.",
    )
    access_token: str | None = Field(
        default=None,
        description="Kibo session access token forwarded as X-Access-Token to built-in MCPs.",
    )


__all__ = ["AgentParams"]
