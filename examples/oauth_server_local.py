"""Example: HTTP server with OAuth (local decode, no signature verification).

Run:
    uv run python examples/oauth_server_local.py

Test:
    # Provide email via LOCAL_EMAIL to embed in the fake token:
    LOCAL_EMAIL=user@example.com uv run python examples/oauth_client_local.py
"""

from __future__ import annotations

import os

from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.oauth.config import OAuthConfig

app = KiboFwkRestApp(
    HttpServerParams(
        oauth=OAuthConfig(
            enabled=True,
            mode="local",
            allow_expired_local=False,
        )
    )
)


@app.entrypoint
async def invoke(payload, context):
    """Echo who called and the provided input."""
    return {
        "response": "Hello from local OAuth!",
        "user_email": context.user_email,
        "input": payload,
    }


if __name__ == "__main__":
    host: str = os.getenv("HOST", "0.0.0.0")
    port: int = int(os.getenv("PORT", "8080"))
    try:
        app.run(host=host, port=port)
    except KeyboardInterrupt:
        pass
