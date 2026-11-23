"""Example: HTTP server with Azure Entra ID OAuth (On-Behalf-Of) to call Microsoft Graph.

Requirements (environment):
  # Enable OAuth validation for inbound requests (token for this API)
  - KIBO_OAUTH_ENABLED=1
  - KIBO_OAUTH_TENANT_ID=<tenant-guid>
  - KIBO_OAUTH_AUDIENCE=api://<this-api-app-id-or-uri>
  # Client credentials of the middle-tier app to perform OBO exchange
  - KIBO_OAUTH_CLIENT_ID=<this-api-app-client-id>
  - KIBO_OAUTH_CLIENT_SECRET=<this-api-app-client-secret>

Run:
  KIBO_OAUTH_ENABLED=1 \\
  KIBO_OAUTH_TENANT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx \\
  KIBO_OAUTH_AUDIENCE=api://your-middle-tier-api \\
  KIBO_OAUTH_CLIENT_ID=<client-id> \\
  KIBO_OAUTH_CLIENT_SECRET=<client-secret> \\
  uv run python examples/obo_server_azure.py

In the handler, we:
  1) Read the inbound user token from the Authorization header (validated by OAuthMiddleware)
  2) Exchange it for a downstream token to Graph using OBO
  3) Call https://graph.microsoft.com/v1.0/me and return a subset of fields

Docs: https://learn.microsoft.com/es-es/entra/identity-platform/v2-oauth2-on-behalf-of-flow
"""

from __future__ import annotations

import os

import httpx

from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.oauth.config import OAuthConfig
from kibo_fwk.oauth.obo import acquire_on_behalf_of_token

GRAPH_RESOURCE = os.getenv("GRAPH_RESOURCE", "https://graph.microsoft.com")
GRAPH_ME_URL = f"{GRAPH_RESOURCE.rstrip('/')}/v1.0/me"

app = KiboFwkRestApp(
    HttpServerParams(
        oauth=OAuthConfig(
            enabled=True,
            mode="azure",
            tenant_id=os.getenv("KIBO_OAUTH_TENANT_ID"),
            audience=os.getenv("KIBO_OAUTH_AUDIENCE"),
            client_id=os.getenv("KIBO_OAUTH_CLIENT_ID"),
            client_secret=os.getenv("KIBO_OAUTH_CLIENT_SECRET"),
        )
    )
)


def _bearer_from_headers(headers: dict[str, str]) -> str | None:
    auth = headers.get("authorization") or headers.get("Authorization")
    if not auth:
        return None
    parts = auth.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1]


@app.entrypoint
async def invoke(payload, context):
    # 1) Take inbound user token (validated already)
    user_token = _bearer_from_headers(context.headers)
    if not user_token:
        return {"error": "missing Authorization bearer token"}

    # 2) Exchange for downstream Graph token via OBO
    # Recreate OAuthConfig from server params to pass to OBO helper
    cfg = OAuthConfig(
        enabled=True,
        mode="azure",
        tenant_id=os.getenv("KIBO_OAUTH_TENANT_ID"),
        audience=os.getenv("KIBO_OAUTH_AUDIENCE"),
        client_id=os.getenv("KIBO_OAUTH_CLIENT_ID"),
        client_secret=os.getenv("KIBO_OAUTH_CLIENT_SECRET"),
    )
    obo_token = await acquire_on_behalf_of_token(cfg, user_token, GRAPH_RESOURCE)
    if not obo_token:
        return {"error": "failed to acquire OBO token for Graph"}

    # 3) Call Graph /me with the OBO token
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(GRAPH_ME_URL, headers={"Authorization": f"Bearer {obo_token}"})
        if r.status_code != 200:
            return {
                "error": "graph_call_failed",
                "status": r.status_code,
                "body": r.text[:200],
            }
        me = r.json()

    # Return a compact view
    return {
        "graph_me": {
            "id": me.get("id"),
            "userPrincipalName": me.get("userPrincipalName"),
            "displayName": me.get("displayName"),
            "mail": me.get("mail"),
        }
    }


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    try:
        app.run(host=host, port=port)
    except KeyboardInterrupt:
        pass
