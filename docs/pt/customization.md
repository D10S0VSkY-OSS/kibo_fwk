# Personalização

O framework define o envelope HTTP e a segurança; quase todo o resto é seu:
o formato de `input` e `output`, rotas adicionais, servidor ASGI, guardrails ou
métricas próprias. Este capítulo enumera esses pontos de extensão e cataloga
os exemplos de `examples/`.

## Como personalizar sem sair do framework

### 1. O formato interno de `input`

O frontend mantém o envelope (`{"input": ...}`); você decide o conteúdo:
`{"input": {"prompt": "..."}}`, `{"input": {"messages": [...]}}` ou
`{"input": {"my_domain_payload": {...}}}`.

### 2. O formato de `output`

O handler devolve qualquer estrutura serializável em JSON. Com Pydantic,
devolva `model_dump()` ou declare `output_schema=` no entrypoint.

### 3. Campos extras

Os envelopes (`InvokeRequest`, `BatchRequest`, …) usam `extra="allow"`:
metadados adicionais não quebram nada.

### 4. Adaptadores de compatibilidade

Exponha rotas adicionais (`/agents/run_kibo_agent`, `/v1/chat/completions`)
e mapeie esse contrato para o seu fluxo interno, como em
`examples/stream_server_example.py` e `examples/openai_compat_app.py`.

```python
@app.route("/v1/chat/completions", methods=["POST"])
async def openai_compat(request, context):
    ...
```

### 5. Handlers sync e async

Ambos são aceitos. Para clientes e operações de rede ou disco, use async.

### 6. Arquivos binários

`@app.upload("name")` recebe imagens, áudio ou documentos por
`multipart/form-data`. Veja `examples/multipart_example.py` e
[rest.md](rest.md).

### 7. Servidor ASGI

```python
app.run(server="uvicorn")    # padrão
app.run(server="hypercorn")  # HTTP/2, HTTP/3
```

### 8. Guardrails

```python
from kibo_fwk.guardrails import GuardrailsMiddleware, create_rails

guard = GuardrailsMiddleware(create_rails("openai/gpt-4o-mini"))


@app.entrypoint
@guard
async def invoke(payload, context):
    ...  # entrada validada, saída sanitizada
```

Regras Colang próprias ou configuração a partir do disco: [evaluation.md](evaluation.md).

### 9. Métricas próprias no eval

```python
from deepeval.metrics import AnswerRelevancyMetric
from kibo_fwk.eval import deepeval_evaluate

custom = AnswerRelevancyMetric(threshold=0.9, model="gpt-4o")
results = deepeval_evaluate(test_cases=[tc], metrics=[custom])
```

### 10. Segurança de serviço

Para um serviço com usuários e permissões, em vez do `KiboFwkRestApp` use
`create_service_app` com seus resolvers (`SessionCookieResolver`,
`BearerResolver`, `InternalKeyResolver`, `ServiceKeyResolver` ou um próprio
que implemente `Resolver`) e `Security(current_principal, scopes=[...])` em
cada endpoint. Detalhes em [install.md](install.md).

Os nomes de header são configuráveis para conviver com clientes que já
existiam: `InternalKeyResolver(expected, header="X-Mi-Clave", also=("X-Clave-Antigua",))`
e `ServiceKeyResolver(keys, header=..., on_behalf_of_header=..., also=..., on_behalf_of_also=...)`.
`header` é o nome principal; `also` são os nomes anteriores, que continuam
sendo aceitos. O mesmo vale para a sessão: `CookiePolicy(name=...)` e
`RedisSessionStore(redis, idle_seconds, prefix=...)` mantêm o cookie e as
chaves do Redis de um deploy anterior, assim ninguém perde a sessão ao migrar.

### 11. Configuração própria

Estenda o `KiboSettings` com seus campos e aliases explícitos; nada de
`os.environ` no código de negócio ([configuration.md](configuration.md)).

## Tabela de exemplos

Todos ficam em `examples/` e são executados com `uv run python examples/<arquivo>`
(ou `uv run kibo start examples/<arquivo>`). O `uv run kibo check-examples`
inicia cada servidor da tabela e verifica o `/ping`.

| Caso | Arquivo | Extra |
|---|---|---|
| Servidor REST (custom bot, sem LLM) | `examples/rest_server_example.py` | core |
| Cliente REST (tipado e raw) | `examples/rest_client_example.py` | core |
| Servidor REST com Hypercorn | `examples/rest_hypercorn_example.py` | `[hypercorn]` |
| Stream server (LLM real) | `examples/stream_server_example.py` | `[examples]` |
| Stream client interativo | `examples/stream_client_example.py` | core |
| Rota e stream personalizados | `examples/custom_route_example.py`, `examples/custom_stream_example.py` (+ clientes) | core |
| Tarefa longa com cancelamento | `examples/async_task_example.py` | core |
| Agente a agente remoto | `examples/remote_agent_example.py` | core |
| Endpoint compatível com OpenAI | `examples/openai_compat_app.py`, `examples/openai_compat_client.py` | `[examples]` |
| Upload multipart | `examples/multipart_example.py` | core |
| OAuth local (servidor e cliente) | `examples/oauth_server_local.py`, `examples/oauth_client_local.py` | core |
| OAuth Azure (servidor e cliente) | `examples/oauth_server_azure.py`, `examples/oauth_client_azure.py` | core |
| OAuth OBO para o Graph | `examples/obo_server_azure.py` | core |
| mTLS | `examples/mtls_example.py` | core |
| A2A servidor e cliente | `examples/a2a_server_example.py`, `examples/a2a_client_example.py` | `[a2a]` |
| MCP servidor e cliente | `examples/mcp_server_example.py`, `examples/mcp_client_example.py` | `[mcp]` |
| MCP SSE com estado | `examples/mcp_server_stateful_sse_example.py`, `examples/mcp_client_stateful_sse_example.py` | `[mcp]` |
| MCP JSON sem estado | `examples/mcp_server_stateless_json_example.py`, `examples/mcp_client_stateless_json_example.py` | `[mcp]` |
| MCP com skills, prompts, eventos e perguntas | `examples/mcp_features_server.py`, `examples/mcp_features_client.py` | `[mcp-events]` |
| AG-UI servidor | `examples/agui_server_example.py` | `[agui]` |
| AG-UI como rota em FastAPI | `examples/agui_fastapi_route_example.py` | `[agui]` |
| Frontend CopilotKit (Next.js) | `examples/copilotkit_ui/` | Node |
| Multiprotocolo (AG-UI + A2A + MCP) | `examples/multiprotocol_agent/` | `[agui]` `[a2a]` `[mcp]` |
| Langfuse (observabilidade) | `examples/langfuse_example.py` | `[langfuse]` |
| Prompts versionados | `examples/prompts_example.py` | `[langfuse]` |
| Instructor | `examples/instructor_example.py` | `[instructor]` |
| Memória curta e longa | `examples/memory_example.py` | `[memory]` |
| Cache local e Redis | `examples/cache_example.py` | `[cache]` |
| Eval combinado (DeepEval + RAGAS) | `examples/eval_example.py` | `[eval]` |
| RAGAS (pytest) | `examples/ragas_example.py` | `[ragas]` |
| Guardrails NeMo | `examples/guardrails_example.py`, `examples/guardrails_config/` | `[guardrails]` |

O `kibo check-examples` ignora os que exigem infraestrutura externa
(`guardrails_example.py`, `mtls_example.py`, `oauth_server_azure.py`,
`obo_server_azure.py`) e marca como `SKIP` os que falham por um extra não
instalado.

## O que pode dar errado

- **Um exemplo não inicia por causa de `ModuleNotFoundError`**: instale o extra da
  tabela; o `check-examples` o reporta como `SKIP (No module named ...)`.
- **Avisos do IDE sobre imports**: extras não instalados nesse ambiente;
  não afetam a execução.
