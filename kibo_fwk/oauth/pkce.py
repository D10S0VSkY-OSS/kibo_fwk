"""PKCE (RFC 7636, S256): el verificador se guarda en el servidor y el reto
viaja en la redirección; el intercambio del código presenta el verificador."""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass


def generate_code_verifier() -> str:
    """43–128 caracteres URL-safe (aquí 96)."""
    return secrets.token_urlsafe(72)[:96]


def code_challenge(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class PkcePair:
    verifier: str
    challenge: str
    method: str = "S256"


def new_pkce_pair() -> PkcePair:
    verifier = generate_code_verifier()
    return PkcePair(verifier, code_challenge(verifier))


def new_state() -> str:
    return secrets.token_urlsafe(24)


def new_nonce() -> str:
    return secrets.token_urlsafe(24)
