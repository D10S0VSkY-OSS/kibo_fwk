from __future__ import annotations

from pydantic import Field
from kibo_fwk.settings.compat import env_choices
from pydantic_settings import BaseSettings, SettingsConfigDict


class OAuthMode:
    AZURE = "azure"
    LOCAL = "local"  # decode only, no signature verification (dev only)


class OAuthConfig(BaseSettings):
    """Configuration for OAuth/JWT validation (Azure Entra ID or local).

    All fields allow extra, since IdPs often include custom claims.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="allow",
        populate_by_name=True,
    )

    enabled: bool = Field(default=False, validation_alias=env_choices("KIBO_OAUTH_ENABLED"))
    # A request without a bearer token gets a 401. Set it to False only behind a
    # gateway that already authenticates.
    required: bool = Field(default=True, validation_alias=env_choices("KIBO_OAUTH_REQUIRED"))
    mode: str = Field(
        default=OAuthMode.AZURE, validation_alias=env_choices("KIBO_OAUTH_MODE")
    )  # "azure" | "local"

    # Azure settings
    tenant_id: str | None = Field(
        default=None, validation_alias=env_choices("KIBO_OAUTH_TENANT_ID")
    )
    audience: str | None = Field(default=None, validation_alias=env_choices("KIBO_OAUTH_AUDIENCE"))
    authority: str | None = Field(
        default=None, validation_alias=env_choices("KIBO_OAUTH_AUTHORITY")
    )  # override issuer base if needed

    # OBO client credentials (for on-behalf-of)
    client_id: str | None = Field(
        default=None, validation_alias=env_choices("KIBO_OAUTH_CLIENT_ID")
    )
    client_secret: str | None = Field(
        default=None, validation_alias=env_choices("KIBO_OAUTH_CLIENT_SECRET")
    )

    # Tuning
    jwks_cache_ttl_s: int = Field(default=600, validation_alias=env_choices("KIBO_OAUTH_JWKS_TTL"))
    clock_skew_s: int = Field(default=60, validation_alias=env_choices("KIBO_OAUTH_SKEW"))
    allow_expired_local: bool = Field(
        default=False, validation_alias=env_choices("KIBO_OAUTH_LOCAL_ALLOW_EXPIRED")
    )

    _AZURE_ISSUER_TEMPLATE = "https://login.microsoftonline.com/{tenant}/v2.0"

    def issuer(self) -> str | None:
        """Compute the expected token issuer URL.

        Priority: explicit authority → derived from tenant_id → None.
        """
        return next(
            (
                v
                for v in (
                    self.authority and self.authority.rstrip("/"),
                    self.tenant_id and self._AZURE_ISSUER_TEMPLATE.format(tenant=self.tenant_id),
                )
                if v
            ),
            None,
        )

    def obo_enabled(self) -> bool:
        return bool(self.client_id and self.client_secret and self.issuer())
