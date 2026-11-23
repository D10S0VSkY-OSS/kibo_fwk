from __future__ import annotations

from typing import Annotated

import pytest
from fastapi import Depends, FastAPI, Request, Security

from kibo_fwk.oauth.models import JwtClaims
from kibo_fwk.security import (
    BearerResolver,
    InternalKeyResolver,
    Principal,
    PrincipalResolver,
    PublicSurface,
    ServiceKeyResolver,
    SessionCookieResolver,
    current_principal,
    install_guard,
    require_internal,
    require_person,
)

SESSIONS = {"sid-ana": Principal.user("Ana@Corp.com", name="Ana")}
INTERNAL_KEY = {"value": "internal-secret"}
SERVICE_KEYS = {"billing": "billing-key"}
PUBLIC = PublicSurface.declare(
    {
        ("GET", "/health"): "sonda de vida",
        ("GET", "/items/{item_id}/card"): "ficha pública",
    }
)


class FakeAuthPort:
    async def authenticate(self, headers):
        token = dict(headers).get(b"authorization", b"").decode().removeprefix("Bearer ").strip()
        return JwtClaims(email="bea@corp.com", name="Bea") if token == "good" else None

    def get_user_email(self, claims):
        return claims.primary_email()

    async def acquire_on_behalf_of(self, audience, *, assertion=None):
        return None


class FakeChecker:
    def __init__(self) -> None:
        self.granted: set[tuple[str, str]] = {("ana@corp.com", "dashboards:read")}

    async def allows(self, principal, request: Request, permissions) -> bool:
        return all((principal.email, p) in self.granted for p in permissions)


async def _lookup(session_id: str) -> Principal | None:
    return SESSIONS.get(session_id)


def build_app(checker: FakeChecker | None = None) -> FastAPI:
    app = FastAPI()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/items/{item_id}/card")
    def card(item_id: str) -> dict[str, str]:
        return {"item": item_id}

    @app.get("/me")
    def me(
        principal: Annotated[Principal, Security(current_principal)],
    ) -> dict[str, str | None]:
        return {"kind": principal.kind, "email": principal.email}

    @app.get("/dashboards")
    def dashboards(
        principal: Annotated[Principal, Security(current_principal, scopes=["dashboards:read"])],
    ):
        return {"ok": principal.subject}

    @app.get("/internal/models")
    def internal_models(principal: Annotated[Principal, Depends(require_internal)]):
        return {"service": principal.service_name}

    @app.get("/people-only")
    def people_only(principal: Annotated[Principal, Depends(require_person)]):
        return {"who": principal.subject}

    @app.get("/forgot-the-dependency")
    def forgot() -> dict[str, str]:
        return {"secret": "data"}

    resolver = PrincipalResolver(
        [
            BearerResolver(FakeAuthPort()),
            SessionCookieResolver("kibo_session", _lookup),
            InternalKeyResolver(lambda: INTERNAL_KEY["value"], service_name="analytics"),
            ServiceKeyResolver(lambda: SERVICE_KEYS),
        ]
    )
    install_guard(app, resolver, PUBLIC, permission_checker=checker)
    return app


@pytest.fixture
def checker() -> FakeChecker:
    return FakeChecker()


@pytest.fixture
def app(checker: FakeChecker) -> FastAPI:
    return build_app(checker)
