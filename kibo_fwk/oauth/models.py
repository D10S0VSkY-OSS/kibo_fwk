from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class JwtClaims(BaseModel):
    model_config = ConfigDict(extra="allow")
    sub: str | None = None
    oid: str | None = None
    emails: list[str] | None = None
    email: str | None = None
    upn: str | None = None
    preferred_username: str | None = None

    def primary_email(self) -> str | None:
        return (
            self.email
            or (self.emails[0] if self.emails else None)
            or self.upn
            or self.preferred_username
        )
