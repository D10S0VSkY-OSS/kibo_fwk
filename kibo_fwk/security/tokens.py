"""Opaque tokens are stored by hash: a leak of the store is useless."""

from __future__ import annotations

import hashlib

__all__ = ["hash_token"]


def hash_token(token: str) -> str:
    """SHA-256 hex digest of the token's UTF-8 bytes (ASCII tokens hash the same)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
