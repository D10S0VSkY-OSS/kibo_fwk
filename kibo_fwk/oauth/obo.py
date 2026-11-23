"""Azure On-Behalf-Of (OBO) token acquisition.

Docs: https://learn.microsoft.com/es-es/entra/identity-platform/v2-oauth2-on-behalf-of-flow
"""

from __future__ import annotations

import json
from typing import Optional

import httpx

from kibo_fwk.oauth.config import OAuthConfig

_OBO_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:jwt-bearer"


def _build_token_endpoint(issuer: str) -> str:
    """Derive the Azure v2.0 token endpoint from the issuer URL."""
    return issuer.rstrip("/").replace("/v2.0", "") + "/oauth2/v2.0/token"


async def acquire_on_behalf_of_token(
    cfg: OAuthConfig, assertion_token: str, audience: str
) -> Optional[str]:
    """Acquire a downstream access token using Azure OBO.

    Returns ``None`` when OBO is not enabled or the exchange fails.
    """
    issuer = cfg.issuer()
    if not cfg.obo_enabled() or not issuer:
        return None

    data = {
        "client_id": cfg.client_id or "",
        "client_secret": cfg.client_secret or "",
        "grant_type": _OBO_GRANT_TYPE,
        "requested_token_use": "on_behalf_of",
        "assertion": assertion_token,
        "scope": f"{audience.rstrip('/')}/.default",
    }

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(_build_token_endpoint(issuer), data=data)
        if resp.status_code != 200:
            return None
        try:
            return resp.json().get("access_token")
        except (json.JSONDecodeError, ValueError):
            return None
