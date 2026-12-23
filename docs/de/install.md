# Installation

`kibo_fwk` wird auf PyPI als `kibo-fwk` veröffentlicht. Dieses Kapitel behandelt
die Installation, die Extras und einen vollständigen, gesteuerten Service
(Governance), von null bis `kibo verify`, in zehn Minuten.

## Was das Framework enthält

| Protokoll | Server | Client | Empfohlene Verwendung |
|---|---|---|---|
| HTTP/REST | `KiboFwkRestApp` | `KiboFwkRestClient` | Web- und Mobile-Frontends, BFF, REST-Integrationen |
| A2A | `KiboFwkAgentA2A` | `KiboFwkA2AClient` | Kommunikation von Agent zu Agent mit Agent Card |
| MCP | `KiboFwkMcp` | `KiboFwkMcpClient` | Tools für IDEs und MCP-Agenten bereitstellen |
| AG-UI | `KiboFwkAgui` | CopilotKit (JS) | Agentische Chat-Frontends über typisierte SSE-Events |

Außerdem: FastAPI als ASGI-Engine (`/docs` im Debug-Modus), die App Factory
`create_service_app` mit standardmäßig geschlossenem Guard, typisierte Settings,
gemeinsame Schemas (`AgentParams`, `ChatCompletionRequest[T]`,
`KiboRuntimeContext`), Delegation an entfernte Agenten per SSE, mTLS,
API-Key-Middleware, SSE-Streaming, Multipart-Upload, Task-Tracking,
LangServe-kompatible Envelopes und ein wählbarer ASGI-Server (Uvicorn oder
Hypercorn).

## Installieren

```bash
uv add "kibo-fwk[uvicorn]"        # oder: pip install "kibo-fwk[uvicorn]"
uv add --group dev pytest pytest-asyncio pytest-cov ruff ty import-linter
```

### Extras

```bash
uv add "kibo-fwk[uvicorn]"                    # Standard-ASGI-Server
uv add "kibo-fwk[a2a]" "kibo-fwk[mcp]" "kibo-fwk[agui]"   # Protokolle
uv add "kibo-fwk[mcp-events]"                 # MCP mit Events (experimentell)
uv add "kibo-fwk[langfuse]" "kibo-fwk[instructor]" "kibo-fwk[memory]"
uv add "kibo-fwk[cache]" "kibo-fwk[resilience]" "kibo-fwk[hypercorn]"
uv add "kibo-fwk[deepeval]" "kibo-fwk[ragas]" "kibo-fwk[eval]"   # eval = beide
uv add "kibo-fwk[guardrails]" "kibo-fwk[examples]"
uv add "kibo-fwk[all]"                        # alles Obige außer examples
```

## Dein erster gesteuerter Service in 10 Minuten

Ziel: ein FastAPI-Service, der standardmäßig geschlossen ist, mit Berechtigungen
pro Scope, Health-Probes und einem Test, der sicherstellt, dass die öffentliche
Oberfläche eine geschlossene Liste ist.

### 1. Projekt

```bash
uv init --lib orders-api && cd orders-api
uv add "kibo-fwk[uvicorn]"
uv add --group dev pytest pytest-asyncio pytest-cov ruff ty import-linter
```

Endgültige Struktur:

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

### 3. DTO und Router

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

`Security(current_principal, scopes=[...])` setzt das Schloss und die Scopes in
OpenAPI und prüft jede Berechtigung mit dem `PermissionChecker` der App. Ohne
Scopes genügt es, authentifiziert zu sein. Ein Maschinen-Principal (interner
Key oder Service-Key) erhält auf jedem Endpoint, der Scopes verlangt, ein 403.

### 4. Berechtigungen

Das Framework schreibt kein Autorisierungssystem vor: Jeder Service bringt einen
eigenen `PermissionChecker` mit. Er muss fail-closed sein: Antwortet das System,
das entscheidet, nicht, wirft er `SecurityError(503, ...)`, statt den Zugriff zu
gewähren.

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

### 5. App Factory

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

SESSIONS: dict[str, Principal] = {}   # in Produktion: Session-Store des BFF
PUBLIC_SURFACE = PublicSurface.declare({("GET", "/auth/login"): "SSO-Anmeldung"})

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

`create_service_app` richtet in dieser Reihenfolge ein: eine einheitliche
Fehler-Hülle (`{"error": {code, message, status, request_id, timestamp}}`), den
Guard `FailClosedGuard`, die `X-Request-ID`-Middleware und die Probes
`GET /health` und `GET /ready` (Letztere führt die `checks` aus und antwortet
mit 503, sobald einer fehlschlägt). Beide Probes werden automatisch zur
öffentlichen Oberfläche hinzugefügt.

### 6. Start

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
curl -i http://127.0.0.1:8000/orders        # 401 UNAUTHENTICATED: standardmäßig geschlossen
curl -i http://127.0.0.1:8000/health        # 200 {"status":"ok"}
```

### 7. Test: geschlossene öffentliche Oberfläche und Berechtigungen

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

Der Lauf stoppt beim ersten fehlschlagenden Schritt: `secrets → format →
type-check → lint-fix → architecture → limits → complexity → duplication →
security → tests`. Beim ersten Lauf wird `.secrets.baseline` angelegt; füge die
Datei dem Repository hinzu. Details in [cli.md](cli.md).

## Was schiefgehen kann

- **`ImportError: Optional dependency for 'KiboFwkMcp' is not installed`**:
  Installiere das Extra, das die Meldung nennt (`uv add "kibo-fwk[mcp]"`).
- **`/ready` antwortet 503**: Eine Probe aus `checks` hat `False` zurückgegeben
  oder eine Exception geworfen; der Body nennt, welche
  (`{"status": "degraded", "checks": {...}}`).
- **`503 PERMISSIONS_NOT_CONFIGURED`**: Ein Endpoint verlangt Scopes, aber die
  App wurde ohne `permission_checker` erstellt.
- **`assert_public_surface` schlägt mit „no responden 401“ fehl**: Du hast eine
  Route hinzugefügt, die nicht in `PublicSurface.declare(...)` steht;
  entscheide, ob sie öffentlich ist (und schreibe die Begründung dazu) oder ob
  ihr `Security()` fehlt.
