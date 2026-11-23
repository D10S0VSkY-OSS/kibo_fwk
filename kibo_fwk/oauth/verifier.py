"""Inbound-auth helpers for MCP servers.

FastMCP validates bearer JWTs with its own ``JWTVerifier`` (fetches JWKS, checks RS256 +
iss + aud). This wraps it so an MCP blueprint enables M2M auth in one line, reading the
same ``KIBO_OAUTH_*`` env the REST validator (``OAuthConfig``) uses.
"""

from __future__ import annotations

from typing import Any

from kibo_fwk.oauth.config import OAuthConfig


def mcp_jwt_verifier_from_env(cfg: OAuthConfig | None = None) -> Any | None:
    """Return a FastMCP ``JWTVerifier`` built from ``KIBO_OAUTH_*``, or ``None`` when
    OAuth is disabled/unconfigured (caller falls back to api-key auth).

    Requires the ``mcp`` extra (fastmcp). Pass the result straight to
    ``KiboFwkMcp(auth=...)``.
    """
    cfg = cfg or OAuthConfig()
    issuer = cfg.issuer()
    if not cfg.enabled or not issuer:
        return None
    from fastmcp.server.auth.providers.jwt import JWTVerifier

    return JWTVerifier(
        jwks_uri=f"{issuer.rstrip('/')}/.well-known/jwks.json",
        issuer=issuer.rstrip("/"),
        audience=cfg.audience or None,
        algorithm="RS256",
    )


__all__ = ["mcp_jwt_verifier_from_env"]
