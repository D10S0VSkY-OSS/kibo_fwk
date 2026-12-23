# Instalación

`kibo_fwk` se publica en PyPI como `kibo-fwk`. Este capítulo cubre la
instalación, los extras y un servicio gobernado completo, de cero a
`kibo verify`, en diez minutos.

## Qué incluye el framework

| Protocolo | Servidor | Cliente | Uso recomendado |
|---|---|---|---|
| HTTP/REST | `KiboFwkRestApp` | `KiboFwkRestClient` | Frontends web y móvil, BFF, integraciones REST |
| A2A | `KiboFwkAgentA2A` | `KiboFwkA2AClient` | Comunicación agente a agente con Agent Card |
| MCP | `KiboFwkMcp` | `KiboFwkMcpClient` | Exponer herramientas a IDEs y agentes MCP |
| AG-UI | `KiboFwkAgui` | CopilotKit (JS) | Frontends de chat agentivo por eventos SSE tipados |

Además: FastAPI como motor ASGI (`/docs` en modo debug), app factory
`create_service_app` con guardia cerrada por defecto, settings tipados, schemas
compartidos (`AgentParams`, `ChatCompletionRequest[T]`, `KiboRuntimeContext`),
delegación a agentes remotos por SSE, mTLS, middleware de API key, streaming
SSE, subida multipart, seguimiento de tareas, envelopes compatibles con
LangServe y servidor ASGI a elegir (Uvicorn o Hypercorn).

## Instalar

```bash
uv add "kibo-fwk[uvicorn]"        # o: pip install "kibo-fwk[uvicorn]"
uv add --group dev pytest pytest-asyncio pytest-cov ruff ty import-linter
```

### Extras

```bash
uv add "kibo-fwk[uvicorn]"                    # servidor ASGI por defecto
uv add "kibo-fwk[a2a]" "kibo-fwk[mcp]" "kibo-fwk[agui]"   # protocolos
uv add "kibo-fwk[mcp-events]"                 # MCP con eventos (experimental)
uv add "kibo-fwk[langfuse]" "kibo-fwk[instructor]" "kibo-fwk[memory]"
uv add "kibo-fwk[cache]" "kibo-fwk[resilience]" "kibo-fwk[hypercorn]"
uv add "kibo-fwk[deepeval]" "kibo-fwk[ragas]" "kibo-fwk[eval]"   # eval = ambos
uv add "kibo-fwk[guardrails]" "kibo-fwk[examples]"
uv add "kibo-fwk[all]"                        # todo lo anterior salvo examples
```

## Tu primer servicio gobernado en 10 minutos

Objetivo: un servicio FastAPI cerrado por defecto, con permisos por scope,
sondas de salud y un test que garantiza que la superficie pública es una lista
cerrada.

### 1. Proyecto

```bash
uv init --lib orders-api && cd orders-api
uv add "kibo-fwk[uvicorn]"
uv add --group dev pytest pytest-asyncio pytest-cov ruff ty import-linter
```

Estructura final:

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

### 3. DTO y router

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

`Security(current_principal, scopes=[...])` deja el candado y los scopes en
OpenAPI y comprueba cada permiso con el `PermissionChecker` de la app. Sin
scopes basta con estar autenticado; un principal de máquina (clave interna o
de servicio) recibe 403 en cualquier endpoint que pida scopes.

### 4. Permisos

El framework no impone un sistema de autorización: cada servicio aporta un
`PermissionChecker`. Debe ser fail-closed: si el sistema que decide no
responde, lanza `SecurityError(503, ...)` en lugar de conceder.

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

SESSIONS: dict[str, Principal] = {}   # en producción: almacén de sesiones del BFF
PUBLIC_SURFACE = PublicSurface.declare({("GET", "/auth/login"): "inicio de sesión SSO"})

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

`create_service_app` monta, en este orden: envoltura única de errores
(`{"error": {code, message, status, request_id, timestamp}}`), guardia
`FailClosedGuard`, middleware `X-Request-ID` y las sondas `GET /health` y
`GET /ready` (esta última ejecuta los `checks` y responde 503 si alguno falla).
Las dos sondas se añaden solas a la superficie pública.

### 6. Arranque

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
curl -i http://127.0.0.1:8000/orders        # 401 UNAUTHENTICATED: cerrado por defecto
curl -i http://127.0.0.1:8000/health        # 200 {"status":"ok"}
```

### 7. Test: superficie pública cerrada y permisos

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
omit = ["*/__main__.py"]

[tool.kibo.limits]
paths = ["src", "tests"]
```

### 8. `kibo verify`

```bash
uv run kibo verify
```

Se detiene en el primer paso que falla: `secrets → format → type-check →
lint-fix → architecture → limits → complexity → duplication → security →
tests`. La primera ejecución crea `.secrets.baseline`; añádelo al repositorio.
Detalle en [cli.md](cli.md).

## Qué puede fallar

- **`ImportError: Optional dependency for 'KiboFwkMcp' is not installed`**:
  instala el extra que indica el mensaje (`uv add "kibo-fwk[mcp]"`).
- **`/ready` responde 503**: alguna sonda de `checks` devolvió `False` o lanzó;
  el cuerpo dice cuál (`{"status": "degraded", "checks": {...}}`).
- **`503 PERMISSIONS_NOT_CONFIGURED`**: un endpoint pide scopes pero la app se
  creó sin `permission_checker`.
- **`assert_public_surface` falla con "no responden 401"**: has añadido una
  ruta y no está en `PublicSurface.declare(...)`; decide si es pública
  (y escribe el motivo) o si le falta `Security()`.
