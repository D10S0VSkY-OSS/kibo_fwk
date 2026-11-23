"""Machine-to-machine (M2M) OAuth2 client — client_credentials against a token broker.

A deployed app (agent / MCP) uses this to authenticate to OTHER apps without a human:
it exchanges its own ``client_id``/``client_secret`` for a short-lived bearer token
scoped to a single target application (``audience``) and attaches it as
``Authorization: Bearer``.

This is the OUTBOUND counterpart to the inbound validation in :mod:`kibo_fwk.oauth.azure`.
It is distinct from :mod:`kibo_fwk.oauth.obo` (on-behalf-of): OBO needs an incoming user
token and uses the Azure ``jwt-bearer`` grant; this uses plain ``client_credentials`` with
an explicit ``audience`` against the broker's own token endpoint (e.g. the Kibo DevPortal).

Config comes from env (injected by the platform at deploy time):
  ``KIBO_M2M_TOKEN_URL`` ``KIBO_M2M_CLIENT_ID`` ``KIBO_M2M_CLIENT_SECRET``

The token client accepts the bearer that ``KiboFwkMcpClient(auth=...)`` and
``KiboFwkA2AClient(bearer_token=...)`` expect, so it plugs in without friction.
"""

from __future__ import annotations

import time

import httpx
from pydantic import Field
from kibo_fwk.settings.compat import env_choices
from pydantic_settings import BaseSettings, SettingsConfigDict


class M2MConfig(BaseSettings):
    """M2M credentials + broker token endpoint (env ``KIBO_M2M_*``)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        populate_by_name=True,
    )

    token_url: str = Field(default="", validation_alias=env_choices("KIBO_M2M_TOKEN_URL"))
    client_id: str = Field(default="", validation_alias=env_choices("KIBO_M2M_CLIENT_ID"))
    client_secret: str = Field(default="", validation_alias=env_choices("KIBO_M2M_CLIENT_SECRET"))

    def is_configured(self) -> bool:
        return bool(self.token_url and self.client_id and self.client_secret)


class M2MClient:
    """Fetches and caches per-audience bearer tokens via the client_credentials grant.

    Usage::

        m2m = M2MClient()                       # reads KIBO_M2M_* from env
        token = await m2m.token_for(target_app_id)
        async with KiboFwkMcpClient(url, auth=token) as c:
            ...
    """

    def __init__(self, config: M2MConfig | None = None, *, refresh_skew_s: int = 60) -> None:
        self._cfg = config or M2MConfig()
        self._skew = refresh_skew_s
        # audience -> (token, expiry_epoch)
        self._cache: dict[str, tuple[str, float]] = {}

    def is_configured(self) -> bool:
        return self._cfg.is_configured()

    async def token_for(self, audience: str) -> str:
        """Return a valid bearer token for calling the app ``audience``.

        Raises ``RuntimeError`` if M2M is unconfigured or the broker rejects the request."""
        if not self._cfg.is_configured():
            raise RuntimeError(
                "M2M not configured (missing KIBO_M2M_* — deploy the app from the Kibo DevPortal)"
            )
        cached = self._cache.get(audience)
        if cached and cached[1] - self._skew > time.time():
            return cached[0]
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(
                self._cfg.token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._cfg.client_id,
                    "client_secret": self._cfg.client_secret,
                    "audience": audience,
                },
            )
        if r.status_code >= 400:
            raise RuntimeError(f"M2M broker {r.status_code}: {r.text[:200]}")
        body = r.json()
        token = body["access_token"]
        self._cache[audience] = (token, time.time() + int(body.get("expires_in", 900)))
        return token


__all__ = ["M2MConfig", "M2MClient"]
