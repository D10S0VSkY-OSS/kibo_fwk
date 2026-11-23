"""Client example for local OAuth server.

Generates a fake unsigned JWT and calls /invoke with Authorization: Bearer <jwt>.

Run (in another terminal, start the server first):
    uv run python examples/oauth_client_local.py
"""

from __future__ import annotations

import base64
import json
import os
import time

import httpx


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def build_fake_jwt(email: str) -> str:
    header = {"alg": "none", "typ": "JWT"}
    payload = {
        "sub": "local-user",
        "emails": [email],
        "exp": int(time.time()) + 3600,
        "iss": "local",
        "aud": "local",
    }
    return f"{_b64url(json.dumps(header, separators=(',', ':')).encode())}.{_b64url(json.dumps(payload, separators=(',', ':')).encode())}."


def main() -> None:
    base = os.getenv("BASE_URL", "http://127.0.0.1:8080")
    email = os.getenv("LOCAL_EMAIL", "user@example.com")
    token = os.getenv("LOCAL_JWT") or build_fake_jwt(email)

    payload = {"prompt": "Hi OAuth local!"}
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    r = httpx.post(f"{base}/invoke", headers=headers, json={"input": payload})
    print(r.status_code, r.json())


if __name__ == "__main__":
    main()
