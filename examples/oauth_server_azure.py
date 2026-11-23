"""Example: HTTP server with Azure Entra ID (OAuth) validation.

Requires:
  - KIBO_OAUTH_TENANT_ID
  - KIBO_OAUTH_AUDIENCE  (your API application ID URI or client ID)

Run:
    KIBO_OAUTH_TENANT_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx \\
    KIBO_OAUTH_AUDIENCE=api://your-app-id \\
    uv run python examples/oauth_server_azure.py
"""

from __future__ import annotations

import os

from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.oauth.config import OAuthConfig

_REQUIRED_ENV = ("KIBO_OAUTH_TENANT_ID", "KIBO_OAUTH_AUDIENCE")
_missing = [v for v in _REQUIRED_ENV if not os.getenv(v)]
if _missing:
    raise SystemExit(
        f"Missing required environment variable(s): {', '.join(_missing)}. "
        "See the docstring at the top of this file for usage."
    )

tenant_id = os.environ["KIBO_OAUTH_TENANT_ID"]
audience = os.environ["KIBO_OAUTH_AUDIENCE"]

app = KiboFwkRestApp(
    HttpServerParams(
        oauth=OAuthConfig(
            enabled=True,
            mode="azure",
            tenant_id=tenant_id,
            audience=audience,
        )
    )
)


@app.entrypoint
async def invoke(payload, context):
    return {
        "response": "Hello from Azure OAuth!",
        "user_email": context.user_email,
        "input": payload,
    }


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    raw_port = os.getenv("PORT", "8080")
    try:
        port = int(raw_port)
    except ValueError:
        raise SystemExit(f"Invalid PORT value '{raw_port}': must be a numeric port number.")
    try:
        app.run(host=host, port=port)
    except KeyboardInterrupt:
        pass
