# Installation

`kibo_fwk` est publié sur PyPI sous le nom `kibo-fwk`. Ce chapitre couvre
l'installation, les extras et un service gouverné complet, de zéro à
`kibo verify`, en dix minutes.

## Ce que le framework inclut

| Protocole | Serveur | Client | Usage recommandé |
|---|---|---|---|
| HTTP/REST | `KiboFwkRestApp` | `KiboFwkRestClient` | Frontends web et mobile, BFF, intégrations REST |
| A2A | `KiboFwkAgentA2A` | `KiboFwkA2AClient` | Communication d'agent à agent avec Agent Card |
| MCP | `KiboFwkMcp` | `KiboFwkMcpClient` | Exposer des outils aux IDE et aux agents MCP |
| AG-UI | `KiboFwkAgui` | CopilotKit (JS) | Frontends de chat agentique par événements SSE typés |

Il fournit aussi : FastAPI comme moteur ASGI (`/docs` en mode debug), l'app
factory `create_service_app` avec une garde fermée par défaut, des settings
typés, des schémas partagés (`AgentParams`, `ChatCompletionRequest[T]`,
`KiboRuntimeContext`), la délégation à des agents distants par SSE, le mTLS, un
middleware de clé d'API, le streaming SSE, l'envoi de fichiers multipart, le
suivi de tâches, des envelopes compatibles avec LangServe et un serveur ASGI au
choix (Uvicorn ou Hypercorn).

## Installer

```bash
uv add "kibo-fwk[uvicorn]"        # ou : pip install "kibo-fwk[uvicorn]"
uv add --group dev pytest pytest-asyncio pytest-cov ruff ty import-linter
```

### Extras

```bash
uv add "kibo-fwk[uvicorn]"                    # serveur ASGI par défaut
uv add "kibo-fwk[a2a]" "kibo-fwk[mcp]" "kibo-fwk[agui]"   # protocoles
uv add "kibo-fwk[mcp-events]"                 # MCP avec événements (expérimental)
uv add "kibo-fwk[langfuse]" "kibo-fwk[instructor]" "kibo-fwk[memory]"
uv add "kibo-fwk[cache]" "kibo-fwk[resilience]" "kibo-fwk[hypercorn]"
uv add "kibo-fwk[deepeval]" "kibo-fwk[ragas]" "kibo-fwk[eval]"   # eval = les deux
uv add "kibo-fwk[guardrails]" "kibo-fwk[examples]"
uv add "kibo-fwk[all]"                        # tout ce qui précède sauf examples
```

## Votre premier service gouverné en 10 minutes

Objectif : un service FastAPI fermé par défaut, avec des permissions par scope,
des sondes de santé et un test qui garantit que la surface publique est une
liste fermée.

### 1. Projet

```bash
uv init --lib orders-api && cd orders-api
uv add "kibo-fwk[uvicorn]"
uv add --group dev pytest pytest-asyncio pytest-cov ruff ty import-linter
```

Structure finale :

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

### 3. DTO et router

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

`Security(current_principal, scopes=[...])` laisse le cadenas et les scopes
dans OpenAPI et vérifie chaque permission avec le `PermissionChecker` de l'app.
Sans scopes, il suffit d'être authentifié ; un principal machine (clé interne
ou de service) reçoit un 403 sur tout endpoint qui exige des scopes.

### 4. Permissions

Le framework n'impose pas de système d'autorisation : chaque service fournit
son `PermissionChecker`. Il doit être fail-closed : si le système qui décide ne
répond pas, il lève `SecurityError(503, ...)` au lieu d'accorder l'accès.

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

SESSIONS: dict[str, Principal] = {}   # en production : magasin de sessions du BFF
PUBLIC_SURFACE = PublicSurface.declare({("GET", "/auth/login"): "connexion SSO"})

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

`create_service_app` monte, dans cet ordre : une enveloppe unique d'erreurs
(`{"error": {code, message, status, request_id, timestamp}}`), la garde
`FailClosedGuard`, le middleware `X-Request-ID` et les sondes `GET /health` et
`GET /ready` (cette dernière exécute les `checks` et répond 503 si l'un d'eux
échoue). Les deux sondes s'ajoutent d'elles-mêmes à la surface publique.

### 6. Démarrage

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
curl -i http://127.0.0.1:8000/orders        # 401 UNAUTHENTICATED : fermé par défaut
curl -i http://127.0.0.1:8000/health        # 200 {"status":"ok"}
```

### 7. Test : surface publique fermée et permissions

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

La commande s'arrête au premier pas qui échoue : `secrets → format →
type-check → lint-fix → architecture → limits → complexity → duplication →
security → tests`. La première exécution crée `.secrets.baseline` ; ajoutez-le
au dépôt. Détail dans [cli.md](cli.md).

## Ce qui peut échouer

- **`ImportError: Optional dependency for 'KiboFwkMcp' is not installed`** :
  installez l'extra indiqué par le message (`uv add "kibo-fwk[mcp]"`).
- **`/ready` répond 503** : une sonde de `checks` a renvoyé `False` ou a levé
  une exception ; le corps indique laquelle (`{"status": "degraded", "checks": {...}}`).
- **`503 PERMISSIONS_NOT_CONFIGURED`** : un endpoint exige des scopes, mais
  l'app a été créée sans `permission_checker`.
- **`assert_public_surface` échoue avec « no responden 401 »** : vous avez
  ajouté une route qui n'est pas dans `PublicSurface.declare(...)` ; décidez si
  elle est publique (et écrivez la raison) ou s'il lui manque `Security()`.
