from __future__ import annotations

import warnings

from starlette.middleware import Middleware

from kibo_fwk.http.domain.schema import HttpServerParams
from kibo_fwk.shared.middleware import ApiKeyMiddleware, OAuthMiddleware


def build_middleware(p: HttpServerParams) -> list[Middleware]:
    """Build middleware list from params (API keys, OAuth, user-defined)."""
    mw: list[Middleware] = list(p.middleware or [])
    if p.api_keys:
        mw.insert(0, Middleware(ApiKeyMiddleware, api_keys=p.api_keys))
    if getattr(p, "oauth", None):
        try:
            # OAuth is an optional extra (uv add "kibo_fwk[oauth]").
            # Imported here to avoid a hard dependency on the oauth module.
            from kibo_fwk.oauth.config import OAuthConfig  # noqa: PLC0415
            from kibo_fwk.oauth.adapters import build_auth  # noqa: PLC0415

            cfg = (
                p.oauth
                if isinstance(p.oauth, OAuthConfig)
                else OAuthConfig(**(p.oauth if isinstance(p.oauth, dict) else {}))
            )
            if cfg.enabled:
                adapter = build_auth(cfg)
                mw.insert(0, Middleware(OAuthMiddleware, auth_adapter=adapter))
        except Exception as exc:  # pragma: no cover - preserves original behavior
            warnings.warn(
                f"OAuth middleware could not be initialized: {exc}",
                RuntimeWarning,
                stacklevel=2,
            )
    return mw
