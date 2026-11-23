"""hash_token: one SHA-256 for every opaque token of the suite."""

from __future__ import annotations

import hashlib

from kibo_fwk.mcp.authz.models import hash_token as authz_hash
from kibo_fwk.security import hash_token


def test_hash_is_sha256_hex_of_the_token() -> None:
    token = "kat_abc"
    assert hash_token(token) == hashlib.sha256(b"kat_abc").hexdigest()


def test_authorization_server_uses_the_same_hash() -> None:
    assert authz_hash is hash_token
