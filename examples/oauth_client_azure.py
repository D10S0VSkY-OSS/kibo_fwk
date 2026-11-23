"""Client example for Azure OAuth server.

Obtains a bearer token from environment and calls /invoke.
You can acquire an access token via Azure CLI or MSAL and export it:

    export AZURE_ACCESS_TOKEN=\"$(az account get-access-token --resource api://your-app-id --query accessToken -o tsv)\"
    uv run python examples/oauth_client_azure.py
"""

from __future__ import annotations

import os
import sys

import httpx


def _get_token(audience: str) -> str:
    env_token = os.getenv("AZURE_ACCESS_TOKEN")
    if env_token:
        return env_token
    try:
        from azure.identity import DefaultAzureCredential
    except Exception:
        print(
            "ERROR: azure-identity is required. Install with: uv add azure-identity",
            file=sys.stderr,
        )
        raise
    cred = DefaultAzureCredential()
    scope = f"{audience.rstrip('/')}/.default"
    return cred.get_token(scope).token


def main() -> None:
    base = os.getenv("BASE_URL", "http://127.0.0.1:8080")
    audience = os.getenv("KIBO_OAUTH_AUDIENCE")
    if not audience:
        print("ERROR: KIBO_OAUTH_AUDIENCE is required", file=sys.stderr)
        sys.exit(1)

    token = _get_token(audience)

    payload = {"prompt": "Hi Azure OAuth!"}
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    r = httpx.post(f"{base}/invoke", headers=headers, json={"input": payload})
    print(r.status_code, r.text)


if __name__ == "__main__":
    main()
