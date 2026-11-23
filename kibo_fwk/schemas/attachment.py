"""File attachment metadata sent alongside a chat request."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Attachment(BaseModel):
    """File attachment metadata sent alongside a chat request."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(..., description="Unique file identifier")
    name: str = Field(..., description="File name")
    content_type: str = Field(..., alias="contentType", description="MIME content type")
    url: str = Field(..., description="File URL")


__all__ = ["Attachment"]
