from __future__ import annotations

from starlette.types import ASGIApp

from kibo_fwk.shared.middleware import ApiKeyMiddleware, OAuthMiddleware


class _DummyApp:
    async def __call__(self, scope, receive, send):
        pass


class _DummyAuthAdapter:
    async def authenticate(self, headers):
        return None

    def get_user_email(self, claims):
        return None

    async def acquire_on_behalf_of(self, audience: str, *, assertion: str | None = None):
        return None


def test_import_and_construct_middlewares() -> None:
    app: ASGIApp = _DummyApp()
    # ApiKeyMiddleware can be instantiated with a simple dict
    _ = ApiKeyMiddleware(app, api_keys={"sk-test": "client"})
    # OAuthMiddleware can be constructed with a dummy adapter
    _ = OAuthMiddleware(app, _DummyAuthAdapter(), log_pii=False)
