from __future__ import annotations

from starlette.middleware import Middleware

from kibo_fwk.http.domain.schema import HttpServerParams
from kibo_fwk.shared.middleware import ApiKeyMiddleware, OAuthMiddleware


def build_middleware(p: HttpServerParams) -> list[Middleware]:
    """Build middleware list from params (API keys, OAuth, user-defined)."""
    mw: list[Middleware] = list(p.middleware or [])
    if p.api_keys:
        mw.insert(0, Middleware(ApiKeyMiddleware, api_keys=p.api_keys))
    if getattr(p, "oauth", None):
        # Imported here to avoid a hard dependency on the oauth module. A bad
        # configuration raises: starting without the guard would leave it open.
        from kibo_fwk.oauth.config import OAuthConfig  # noqa: PLC0415
        from kibo_fwk.oauth.adapters import build_auth  # noqa: PLC0415

        cfg = (
            p.oauth
            if isinstance(p.oauth, OAuthConfig)
            else OAuthConfig(**(p.oauth if isinstance(p.oauth, dict) else {}))
        )
        if cfg.enabled:
            # With api_keys too, the key already guards every request.
            require = cfg.required and not p.api_keys
            mw.insert(0, Middleware(OAuthMiddleware, auth_adapter=build_auth(cfg), require=require))
    return mw
