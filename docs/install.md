# Installation

`kibo_fwk` is published on PyPI as `kibo-fwk`. This chapter covers
installation, the extras, and a complete governed service, from scratch to
`kibo verify`, in ten minutes.

## What the framework includes

| Protocol | Server | Client | Recommended use |
|---|---|---|---|
| HTTP/REST | `KiboFwkRestApp` | `KiboFwkRestClient` | Web and mobile frontends, BFF, REST integrations |
| A2A | `KiboFwkAgentA2A` | `KiboFwkA2AClient` | Agent-to-agent communication with an Agent Card |
| MCP | `KiboFwkMcp` | `KiboFwkMcpClient` | Exposing tools to IDEs and MCP agents |
| AG-UI | `KiboFwkAgui` | CopilotKit (JS) | Agentic chat frontends over typed SSE events |

It also provides: FastAPI as the ASGI engine (`/docs` in debug mode), the
`create_service_app` app factory with a closed-by-default guard, typed settings,
shared schemas (`AgentParams`, `ChatCompletionRequest[T]`, `KiboRuntimeContext`),
delegation to remote agents over SSE, mTLS, API key middleware, SSE streaming,
multipart upload, task tracking, LangServe-compatible envelopes, and your choice
of ASGI server (Uvicorn or Hypercorn).

## Install

```bash
uv add "kibo-fwk[uvicorn]"        # or: pip install "kibo-fwk[uvicorn]"
uv add --group dev pytest pytest-asyncio pytest-cov ruff ty import-linter
```

### Extras

```bash
uv add "kibo-fwk[uvicorn]"                    # default ASGI server
uv add "kibo-fwk[a2a]" "kibo-fwk[mcp]" "kibo-fwk[agui]"   # protocols
uv add "kibo-fwk[mcp-events]"                 # MCP with events (experimental)
uv add "kibo-fwk[langfuse]" "kibo-fwk[instructor]" "kibo-fwk[memory]"
uv add "kibo-fwk[cache]" "kibo-fwk[resilience]" "kibo-fwk[hypercorn]"
uv add "kibo-fwk[deepeval]" "kibo-fwk[ragas]" "kibo-fwk[eval]"   # eval = both
uv add "kibo-fwk[guardrails]" "kibo-fwk[examples]"
uv add "kibo-fwk[all]"                        # everything above except examples
```

## Your first governed service in 10 minutes

Goal: a FastAPI service that is closed by default, with per-scope permissions,
health probes, and a test that guarantees the public surface is a closed list.

### 1. Project

```bash
uv init --lib orders-api && cd orders-api
uv add "kibo-fwk[uvicorn]"
uv add --group dev pytest pytest-asyncio pytest-cov ruff ty import-linter
```

Final layout:

```
orders-api/
├── pyproject.toml
├── src/orders_api/
│   ├── __init__.py
│   ├── __main__.py
│   ├── settings.py
│   ├── permissions.py
│   ├── app.py
│   └── orders/
│       ├── application/dtos.py
│       └── infrastructure/router.py
└── tests/test_public_surface.py
```

### 2. Settings

```python
# src/orders_api/__init__.py
"""Orders service."""
```

```python
# src/orders_api/settings.py
from pydantic import Field

from kibo_fwk.settings import KiboSettings


class Settings(KiboSettings):
    port: int = Field(default=8000, validation_alias="ORDERS_PORT")
```

### 3. DTO and router

```python
# src/orders_api/orders/application/dtos.py
from pydantic import BaseModel


class OrderDTO(BaseModel):
    id: str
    owner: str
```

```python
# src/orders_api/orders/infrastructure/router.py
from typing import Annotated

from fastapi import APIRouter, Security

from kibo_fwk.security import Principal, current_principal

from orders_api.orders.application.dtos import OrderDTO

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("", response_model=list[OrderDTO])
async def list_orders(
    principal: Annotated[Principal, Security(current_principal, scopes=["orders:read"])],
) -> list[OrderDTO]:
    return [OrderDTO(id="o-1", owner=principal.email or "")]
```

`Security(current_principal, scopes=[...])` puts the lock and the scopes in
OpenAPI and checks each permission with the app's `PermissionChecker`. Without
scopes, being authenticated is enough; a machine principal (internal or
service key) gets a 403 on any endpoint that asks for scopes.

### 4. Permissions

The framework does not impose an authorization system: each service provides a
`PermissionChecker`. It must be fail-closed: if the system that decides does not
respond, raise `SecurityError(503, ...)` instead of granting access.

```python
# src/orders_api/permissions.py
from collections.abc import Sequence

from starlette.requests import Request

from kibo_fwk.security import Principal

GRANTS: dict[str, set[str]] = {"ana@example.com": {"orders:read"}}


class StaticPermissionChecker:
    async def allows(
        self, principal: Principal, request: Request, permissions: Sequence[str]
    ) -> bool:
        granted = GRANTS.get(principal.email or "", set())
        return all(permission in granted for permission in permissions)
```

### 5. App factory

```python
# src/orders_api/app.py
from fastapi import APIRouter, FastAPI

from kibo_fwk.http.service import create_service_app
from kibo_fwk.security import (
    Principal,
    PrincipalResolver,
    PublicSurface,
    SessionCookieResolver,
)

from orders_api.orders.infrastructure.router import router as orders
from orders_api.permissions import StaticPermissionChecker

SESSIONS: dict[str, Principal] = {}   # in production: the BFF's session store
PUBLIC_SURFACE = PublicSurface.declare({("GET", "/auth/login"): "SSO login"})

auth = APIRouter(prefix="/auth", tags=["auth"])


@auth.get("/login")
async def login() -> dict[str, str]:
    return {"next": "/auth/sso/start"}


async def lookup_session(session_id: str) -> Principal | None:
    return SESSIONS.get(session_id)


def build_app() -> FastAPI:
    app = create_service_app(
        title="orders-api",
        resolver=PrincipalResolver([SessionCookieResolver("session", lookup_session)]),
        public_surface=PUBLIC_SURFACE,
        permission_checker=StaticPermissionChecker(),
    )
    app.include_router(auth)
    app.include_router(orders)
    return app
```

`create_service_app` mounts, in this order: a single error wrapper
(`{"error": {code, message, status, request_id, timestamp}}`), the
`FailClosedGuard` guard, the `X-Request-ID` middleware, and the `GET /health`
and `GET /ready` probes (the latter runs the `checks` and returns 503 if any of
them fails). Both probes are added to the public surface automatically.

### 6. Startup

```python
# src/orders_api/__main__.py
import uvicorn

from orders_api.app import build_app
from orders_api.settings import Settings

settings = Settings()
uvicorn.run(build_app(), host="0.0.0.0", port=settings.port)
```

```bash
uv run python -m orders_api
curl -i http://127.0.0.1:8000/orders        # 401 UNAUTHENTICATED: closed by default
curl -i http://127.0.0.1:8000/health        # 200 {"status":"ok"}
```

### 7. Test: closed public surface and permissions

```python
# tests/test_public_surface.py
import httpx
from fastapi import FastAPI
import pytest

from kibo_fwk.security import Principal
from kibo_fwk.security.testing import assert_public_surface

from orders_api.app import SESSIONS, build_app
from orders_api.settings import Settings


@pytest.fixture
def app() -> FastAPI:
    SESSIONS.update({"sid-ana": Principal.user("ana@example.com"),
                     "sid-bob": Principal.user("bob@example.com")})
    return build_app()


async def test_public_surface_is_a_closed_list(app: FastAPI) -> None:
    await assert_public_surface(app, app.state.public_surface, minimum_routes=4)


async def test_granted_reads_and_others_are_forbidden(app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as http:
        assert (await http.get("/orders", cookies={"session": "sid-ana"})).status_code == 200
        assert (await http.get("/orders", cookies={"session": "sid-bob"})).status_code == 403
        assert (await http.get("/orders")).status_code == 401


def test_port_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORDERS_PORT", "9000")
    assert Settings().port == 9000
```

```toml
# pyproject.toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
addopts = "-q --cov=orders_api --cov-report=term-missing --cov-fail-under=90"

[tool.coverage.run]
omit = ["*/__main__.py"]   # only starts the server

[tool.kibo.limits]
paths = ["src", "tests"]
```

### 8. `kibo verify`

```bash
uv run kibo verify
```

It stops at the first step that fails: `secrets → format → type-check →
lint-fix → architecture → limits → complexity → duplication → security →
tests`. The first run creates `.secrets.baseline`; add it to the repository.
Details in [cli.md](cli.md).

## What can go wrong

- **`ImportError: Optional dependency for 'KiboFwkMcp' is not installed`**:
  install the extra the message names (`uv add "kibo-fwk[mcp]"`).
- **`/ready` returns 503**: one of the `checks` probes returned `False` or
  raised; the body says which one (`{"status": "degraded", "checks": {...}}`).
- **`503 PERMISSIONS_NOT_CONFIGURED`**: an endpoint asks for scopes but the app
  was created without a `permission_checker`.
- **`assert_public_surface` fails with "no responden 401"**: you added a route
  and it is not in `PublicSurface.declare(...)`; decide whether it is public
  (and write the reason) or whether it is missing `Security()`.
