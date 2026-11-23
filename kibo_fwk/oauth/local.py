"""Local (development-only) JWT decoding — no signature verification."""

from __future__ import annotations

import base64
import json
import time
from typing import Optional

from kibo_fwk.oauth.config import OAuthConfig
from kibo_fwk.oauth.models import JwtClaims


def _b64url_decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _is_expired(payload: dict) -> bool:
    """Check if an ``exp`` claim exists and is in the past."""
    exp = payload.get("exp")
    return isinstance(exp, (int, float)) and time.time() > float(exp)


def decode_without_verify(token: str, cfg: OAuthConfig) -> Optional[JwtClaims]:
    """Decode a JWT without verifying the signature (local/dev only).

    Returns ``None`` if the token is malformed or (when configured) expired.
    """
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return None
        payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
        if not cfg.allow_expired_local and _is_expired(payload):
            return None
        return JwtClaims.model_validate(payload)
    except Exception:
        return None
