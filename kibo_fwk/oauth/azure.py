"""Azure Entra ID JWT validation (RS256 + JWKS) — fully async.

The public entry-point is :func:`validate_and_decode` (``async``).
Internally the validation pipeline is:

1. :func:`_parse_jwt` — split and base64-decode the three JWT segments.
2. :func:`_fetch_signing_key` — OIDC discovery → JWKS → RSA key (async, cached).
3. :func:`_verify_rs256` — cryptographic signature check (CPU-bound, sync).
4. :func:`_check_claims` — verify issuer, audience, and time bounds.

HTTP calls use ``httpx.AsyncClient`` so the event loop is never blocked.
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from kibo_fwk.oauth.config import OAuthConfig
from kibo_fwk.oauth.models import JwtClaims

# Shared async httpx client timeout
_HTTP_TIMEOUT = 5


# ---------------------------------------------------------------------------
# Base64url helper
# ---------------------------------------------------------------------------


def _b64url_decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


# ---------------------------------------------------------------------------
# 1. JWT parsing (sync — pure CPU)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _JwtParts:
    """Decoded segments of a compact JWT (header.payload.signature)."""

    header: Dict[str, Any]
    payload: Dict[str, Any]
    header_b64: str
    payload_b64: str
    signature_b64: str


def _parse_jwt(token: str) -> Optional[_JwtParts]:
    """Split a compact JWT into its three decoded segments."""
    segments = token.split(".")
    if len(segments) != 3:
        return None
    header_b64, payload_b64, sig_b64 = segments
    return _JwtParts(
        header=json.loads(_b64url_decode(header_b64)),
        payload=json.loads(_b64url_decode(payload_b64)),
        header_b64=header_b64,
        payload_b64=payload_b64,
        signature_b64=sig_b64,
    )


# ---------------------------------------------------------------------------
# 2. Claim validation (sync — pure logic)
# ---------------------------------------------------------------------------


def _check_claims(payload: Dict[str, Any], issuer: str, cfg: OAuthConfig) -> bool:
    """Return ``True`` when iss, aud, nbf, and exp constraints are satisfied."""
    now = time.time()
    skew = float(cfg.clock_skew_s or 0)

    checks = (
        payload.get("iss") == issuer,
        not cfg.audience or payload.get("aud") == cfg.audience,
        payload.get("nbf") is None or now + skew >= float(payload["nbf"]),
        payload.get("exp") is None or now - skew <= float(payload["exp"]),
    )
    return all(checks)


# ---------------------------------------------------------------------------
# 3. JWKS resolution — async with TTL cache
# ---------------------------------------------------------------------------

# Simple TTL caches: {key: (fetched_at, value)}
_OIDC_CACHE: Dict[str, tuple[float, Dict[str, Any]]] = {}
_JWKS_CACHE: Dict[str, tuple[float, Dict[str, Any]]] = {}
_OIDC_LOCK = asyncio.Lock()
_JWKS_LOCK = asyncio.Lock()

# OIDC config rarely changes; cache for 1 hour
_OIDC_TTL_S = 3600


async def _fetch_oidc_config(issuer: str) -> Dict[str, Any]:
    """Fetch the OpenID Connect discovery document (cached, async)."""
    # Fast path: unlocked cache hit
    cached = _OIDC_CACHE.get(issuer)
    if cached and time.time() - cached[0] < _OIDC_TTL_S:
        return cached[1]
    # Slow path: lock, re-check, fetch
    async with _OIDC_LOCK:
        cached = _OIDC_CACHE.get(issuer)
        if cached and time.time() - cached[0] < _OIDC_TTL_S:
            return cached[1]
        url = issuer.rstrip("/") + "/.well-known/openid-configuration"
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
        _OIDC_CACHE[issuer] = (time.time(), data)
        return data


async def _fetch_jwks(jwks_uri: str, ttl_s: int, *, force_refresh: bool = False) -> Dict[str, Any]:
    """Fetch the JWKS key set (cached with configurable TTL, async).

    ``force_refresh`` ignora la caché: lo usa la recarga por rotación de clave.
    """
    # Fast path: unlocked cache hit
    cached = _JWKS_CACHE.get(jwks_uri)
    if cached and not force_refresh and time.time() - cached[0] < ttl_s:
        return cached[1]
    # Slow path: lock, re-check, fetch
    async with _JWKS_LOCK:
        cached = _JWKS_CACHE.get(jwks_uri)
        if cached and not force_refresh and time.time() - cached[0] < ttl_s:
            return cached[1]
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.get(jwks_uri)
            resp.raise_for_status()
            data = resp.json()
        _JWKS_CACHE[jwks_uri] = (time.time(), data)
        return data


def _rsa_key_with(jwks: Dict[str, Any], kid: str) -> Optional[Dict[str, Any]]:
    return next(
        (k for k in jwks.get("keys", []) if k.get("kid") == kid and k.get("kty") == "RSA"),
        None,
    )


async def _fetch_signing_key(kid: str, issuer: str, ttl_s: int) -> Optional[Dict[str, Any]]:
    """OIDC discovery → JWKS → RSA key matching *kid* (async).

    Un ``kid`` que no está en la caché suele significar que el IdP rotó su
    clave, así que se recarga el JWKS una vez antes de rechazar: sin esto una
    rotación deja los logins fallando hasta que expire el TTL.
    """
    oidc = await _fetch_oidc_config(issuer)
    jwks = await _fetch_jwks(oidc["jwks_uri"], ttl_s)
    key = _rsa_key_with(jwks, kid)
    if key is not None:
        return key
    jwks = await _fetch_jwks(oidc["jwks_uri"], ttl_s, force_refresh=True)
    return _rsa_key_with(jwks, kid)


# ---------------------------------------------------------------------------
# 4. RS256 signature verification (sync — CPU-bound crypto)
# ---------------------------------------------------------------------------


def _verify_rs256(
    header_b64: str, payload_b64: str, signature_b64: str, jwk: Dict[str, Any]
) -> bool:
    """Verify an RS256 signature using a JWK."""
    try:
        modulus = int.from_bytes(_b64url_decode(jwk["n"]), "big")
        exponent = int.from_bytes(_b64url_decode(jwk["e"]), "big")
        public_key = rsa.RSAPublicNumbers(exponent, modulus).public_key(backend=default_backend())
        signed_data = f"{header_b64}.{payload_b64}".encode("ascii")
        signature = _b64url_decode(signature_b64)
        public_key.verify(signature, signed_data, padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def validate_and_decode(token: str, cfg: OAuthConfig) -> Optional[JwtClaims]:
    """Validate an Azure AD JWT (RS256) and return typed claims.

    Fully async pipeline: parse → fetch key → verify signature → check claims → model.
    Returns ``None`` on any validation failure.
    """
    try:
        issuer = cfg.issuer()
        if not issuer:
            return None

        parts = _parse_jwt(token)
        if not parts:
            return None

        # Reject tokens that don't declare RS256 — prevents algorithm
        # confusion attacks (e.g. "alg": "none" or "HS256").
        if parts.header.get("alg") != "RS256":
            return None

        # Signature verification BEFORE claim validation — the payload
        # is untrusted until the signature is confirmed.
        jwk = await _fetch_signing_key(parts.header.get("kid", ""), issuer, cfg.jwks_cache_ttl_s)
        if not jwk:
            return None

        if not _verify_rs256(parts.header_b64, parts.payload_b64, parts.signature_b64, jwk):
            return None

        if not _check_claims(parts.payload, issuer, cfg):
            return None

        return JwtClaims.model_validate(parts.payload)
    except Exception:
        return None
