from __future__ import annotations

import base64
import json
import time

from kibo_fwk.oauth.config import OAuthConfig, OAuthMode
from kibo_fwk.oauth.local import decode_without_verify


def _make_jwt(payload: dict) -> str:
    header = {"alg": "none", "typ": "JWT"}

    def b64(d: dict) -> str:
        raw = json.dumps(d, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    return f"{b64(header)}.{b64(payload)}."


def test_local_decode_allows_extra_and_extracts_email() -> None:
    now = int(time.time()) + 3600
    token = _make_jwt(
        {
            "sub": "abc",
            "emails": ["user@example.com"],
            "custom": {"foo": "bar"},
            "exp": now,
        }
    )
    cfg = OAuthConfig(enabled=True, mode=OAuthMode.LOCAL, allow_expired_local=False)
    claims = decode_without_verify(token, cfg)
    assert claims is not None
    assert claims.primary_email() == "user@example.com"
    # Extra field preserved
    assert claims.model_extra is not None
