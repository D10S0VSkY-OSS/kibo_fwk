# Instalação

O `kibo_fwk` é publicado no PyPI como `kibo-fwk`. Este capítulo cobre a
instalação, os extras e um serviço governado completo, do zero até o
`kibo verify`, em dez minutos.

## O que o framework inclui

| Protocolo | Servidor | Cliente | Uso recomendado |
|---|---|---|---|
| HTTP/REST | `KiboFwkRestApp` | `KiboFwkRestClient` | Frontends web e mobile, BFF, integrações REST |
| A2A | `KiboFwkAgentA2A` | `KiboFwkA2AClient` | Comunicação agente a agente com Agent Card |
| MCP | `KiboFwkMcp` | `KiboFwkMcpClient` | Expor ferramentas a IDEs e agentes MCP |
| AG-UI | `KiboFwkAgui` | CopilotKit (JS) | Frontends de chat agêntico por eventos SSE tipados |

Além disso: FastAPI como motor ASGI (`/docs` em modo debug), app factory
`create_service_app` com guarda fechada por padrão, settings tipados, schemas
compartilhados (`AgentParams`, `ChatCompletionRequest[T]`, `KiboRuntimeContext`),
delegação a agentes remotos por SSE, mTLS, middleware de API key, streaming
SSE, upload multipart, acompanhamento de tarefas, envelopes compatíveis com
LangServe e servidor ASGI à escolha (Uvicorn ou Hypercorn).

## Instalar

```bash
uv add "kibo-fwk[uvicorn]"        # ou: pip install "kibo-fwk[uvicorn]"
uv add --group dev pytest pytest-asyncio pytest-cov ruff ty import-linter
```

### Extras

```bash
uv add "kibo-fwk[uvicorn]"                    # servidor ASGI padrão
uv add "kibo-fwk[a2a]" "kibo-fwk[mcp]" "kibo-fwk[agui]"   # protocolos
uv add "kibo-fwk[mcp-events]"                 # MCP com eventos (experimental)
uv add "kibo-fwk[langfuse]" "kibo-fwk[instructor]" "kibo-fwk[memory]"
uv add "kibo-fwk[cache]" "kibo-fwk[resilience]" "kibo-fwk[hypercorn]"
uv add "kibo-fwk[deepeval]" "kibo-fwk[ragas]" "kibo-fwk[eval]"   # eval = ambos
uv add "kibo-fwk[guardrails]" "kibo-fwk[examples]"
uv add "kibo-fwk[all]"                        # tudo acima, exceto examples
```

## Seu primeiro serviço governado em 10 minutos

Objetivo: um serviço FastAPI fechado por padrão, com permissões por scope,
probes de saúde e um teste que garante que a superfície pública é uma lista
fechada.

### 1. Projeto

```bash
uv init --lib orders-api && cd orders-api
uv add "kibo-fwk[uvicorn]"
uv add --group dev pytest pytest-asyncio pytest-cov ruff ty import-linter
```

Estrutura final:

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

### 3. DTO e router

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

`Security(current_principal, scopes=[...])` deixa o cadeado e os scopes no
OpenAPI e verifica cada permissão com o `PermissionChecker` da app. Sem
scopes, basta estar autenticado; um principal de máquina (chave interna ou
de serviço) recebe 403 em qualquer endpoint que peça scopes.

### 4. Permissões

O framework não impõe um sistema de autorização: cada serviço fornece um
`PermissionChecker`. Ele deve ser fail-closed: se o sistema que decide não
responde, lance `SecurityError(503, ...)` em vez de conceder.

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

SESSIONS: dict[str, Principal] = {}   # em produção: armazenamento de sessões do BFF
PUBLIC_SURFACE = PublicSurface.declare({("GET", "/auth/login"): "login SSO"})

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

`create_service_app` monta, nesta ordem: wrapper único de erros
(`{"error": {code, message, status, request_id, timestamp}}`), guarda
`FailClosedGuard`, middleware `X-Request-ID` e as probes `GET /health` e
`GET /ready` (esta última executa os `checks` e responde 503 se algum falhar).
As duas probes são adicionadas sozinhas à superfície pública.

### 6. Inicialização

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
curl -i http://127.0.0.1:8000/orders        # 401 UNAUTHENTICATED: fechado por padrão
curl -i http://127.0.0.1:8000/health        # 200 {"status":"ok"}
```

### 7. Teste: superfície pública fechada e permissões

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

Ele para no primeiro passo que falha: `secrets → format → type-check →
lint-fix → architecture → limits → complexity → duplication → security →
tests`. A primeira execução cria o `.secrets.baseline`; adicione-o ao repositório.
Detalhes em [cli.md](cli.md).

## O que pode dar errado

- **`ImportError: Optional dependency for 'KiboFwkMcp' is not installed`**:
  instale o extra indicado na mensagem (`uv add "kibo-fwk[mcp]"`).
- **`/ready` responde 503**: algum probe de `checks` devolveu `False` ou lançou
  uma exceção; o corpo da resposta diz qual (`{"status": "degraded", "checks": {...}}`).
- **`503 PERMISSIONS_NOT_CONFIGURED`**: um endpoint pede scopes, mas a app foi
  criada sem `permission_checker`.
- **`assert_public_surface` falha com "no responden 401"**: você adicionou uma
  rota e ela não está em `PublicSurface.declare(...)`; decida se ela é pública
  (e escreva o motivo) ou se falta um `Security()`.
