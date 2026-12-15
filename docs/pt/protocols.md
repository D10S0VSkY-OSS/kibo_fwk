# Protocolos

Um mesmo agente pode ser exposto por REST, AG-UI (CopilotKit), A2A e MCP, de
forma separada ou combinados em um único servidor FastAPI. Este capítulo explica
cada protocolo, como combiná-los e como escolher o servidor ASGI.

## AG-UI / CopilotKit

O `KiboFwkAgui` expõe um agente pelo protocolo aberto [AG-UI](https://ag-ui.com):
eventos SSE tipados (`RUN_STARTED`, `TEXT_MESSAGE_*`, `TOOL_CALL_*`,
`STATE_SNAPSHOT`, `RUN_FINISHED`…). Qualquer frontend AG-UI, em especial o
CopilotKit, pode se conectar.

```
CopilotKit (React)  ──CopilotRuntime + HttpAgent──▶  KiboFwkAgui  ──AG-UI SSE──▶  cliente
```

O handler é um **gerador assíncrono**. Cada valor que ele emite é texto (`str`
ou dict), que é traduzido para `TEXT_MESSAGE_*`, ou um evento de `ag_ui.core`, que
é repassado como está (*passthrough*: tool calls, estado, UI generativa). O
servidor delimita cada run com `RUN_STARTED`/`RUN_FINISHED` e reporta falhas
como `RUN_ERROR`. Ele é agnóstico ao motor: LangGraph ou outros emitem a partir de
`@app.agent`.

```python
from kibo_fwk.agui import AguiServerParams, RunAgentInput, StateSnapshotEvent
from kibo_fwk.agui.server import KiboFwkAgui

app = KiboFwkAgui(AguiServerParams(name="My Agent", api_keys={"sk-agui-xyz": "ui"}))


@app.agent
async def run(run_input: RunAgentInput, context):
    yield "Olá"                                   # texto → TEXT_MESSAGE_*
    yield {"content": " mundo"}                   # dict com texto
    yield StateSnapshotEvent(snapshot={"k": 1})   # passthrough


app.run()   # endpoint AG-UI em POST /
```

Para embuti-lo em um FastAPI existente como rota nativa (compartilha o `/docs` e
os middlewares): `add_agui_route(api, app, path="/copilotkit")`. Como sub-app
isolada: `mount_agui(...)`.

> **O CopilotKit Python não é necessário.** O CopilotKit consome o endpoint AG-UI
> nativo a partir do runtime Node (`CopilotRuntime` + `HttpAgent`). O pacote
> Python `copilotkit` exigiria atualizar o `pydantic` e acopla ao LangGraph.

Exemplos: `examples/agui_server_example.py` (backend),
`examples/agui_fastapi_route_example.py` (rota em um FastAPI existente),
`examples/copilotkit_ui/` (frontend Next.js + CopilotKit completo) e
`examples/multiprotocol_agent/` (AG-UI + A2A + cliente MCP com API key).

## Multiprotocolo: todos a partir de um único servidor

O `KiboFwkRestApp` é o host (FastAPI) e o framework compõe os demais
protocolos sobre ele. Cada `attach_*` compartilha o mesmo gate de API key, a
documentação OpenAPI e o lifespan (inclusive o do session-manager do MCP, que é
mesclado automaticamente):

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-...": "ui"}))


@app.entrypoint                       # REST   POST /invoke
async def invoke(payload, ctx): ...


app.attach_agui(agui, path="/agui")   # AG-UI  (CopilotKit)
app.attach_a2a(a2a, path="/a2a")      # A2A    (define a url do AgentCard)
app.attach_mcp(mcp, path="/mcp")      # MCP    (mescla o lifespan)

app.run()   # um único servidor expõe REST + AG-UI + A2A + MCP
```

Cada protocolo continua podendo ser iniciado separadamente (`KiboFwkAgui`,
`KiboFwkAgentA2A`, `KiboFwkMcp`, `KiboFwkRestApp`). Exemplo completo com dois
agentes (UI → AG-UI → Agente A → A2A → Agente B → MCP público):
`examples/multiprotocol_agent/`.

## Servidor ASGI: Uvicorn ou Hypercorn

O framework é agnóstico ao servidor ASGI; a escolha é feita com `server=` no `run()`.

### Uvicorn (padrão)

```python
app.run(host="0.0.0.0", port=8080, server="uvicorn")
app.run(host="0.0.0.0", port=8080, server="uvicorn", show_banner=False)  # sem banner
app.run(port=8080, workers=4)     # multiprocesso
app.run(port=8080, reload=True)   # reload em desenvolvimento
```

```bash
uv run uvicorn examples.rest_server_example:app --host 0.0.0.0 --port 8080 --workers 4
```

Vantagens: desempenho com `uvloop`, ecossistema maduro, `--reload` e
`--workers` nativos. É a opção para o caso geral.

### Hypercorn

Suporte nativo a HTTP/2 e HTTP/3 (QUIC) e a Trio, além do asyncio.

```bash
uv add "kibo-fwk[hypercorn]"
OPENAI_API_KEY=sk-... uv run python examples/rest_hypercorn_example.py
```

```python
app.run(host="0.0.0.0", port=8080, reload=True, server="hypercorn")
```

Escolha o Hypercorn se precisar de multiplexação HTTP/2, de clientes mobile em
redes instáveis (HTTP/3) ou de Trio. Fique com o Uvicorn nos demais casos. Os
endpoints, contratos e clientes são idênticos com ambos.

## A2A (Agent-to-Agent)

Protocolo A2A 1.0 por JSON-RPC (SDK 1.x). Para expor tarefas que a sua
aplicação já guarda, use `kibo_fwk.a2a.gateway.a2a_routes`: você implementa o `A2AGateway` e a
autenticação é obrigatória. Se você também implementar `stream_message` e
`subscribe_to_task` (`A2AStreamingGateway`), ele atende `SendStreamingMessage` e
`SubscribeToTask` por SSE; sem eles, rejeita essas chamadas. Ao migrar da 0.3: `new_agent_text_message` passa a
`new_text_message` e os tipos são protobuf (`TaskState.TASK_STATE_WORKING`).

O `KiboFwkAgentA2A` publica um Agent Card e atende tarefas; o `KiboFwkA2AClient`
as envia.

```bash
uv add "kibo-fwk[a2a]"
OPENAI_API_KEY=sk-... uv run python examples/a2a_server_example.py   # KIBO_A2A_PORT, padrão 8000
uv run python examples/a2a_client_example.py
```

- O card é publicado em `http://localhost:8000/.well-known/agent-card.json`.
- O cliente resolve o `agent_card`; `client.send("...")` devolve o último
  evento serializado e `client.send_stream("...")` permite consumir todos.
- Ao compô-lo com `attach_a2a(a2a, path="/a2a")`, o framework define a URL
  do Agent Card como a do host.

```python
from kibo_fwk import KiboFwkA2AClient, A2AClientConfig

async with KiboFwkA2AClient(config=A2AClientConfig(base_url="http://localhost:8000")) as client:
    print(await client.send("Qual é a capital da França?"))
    async for event in client.send_stream("Conte a história de Roma"):
        print(event)
```

## MCP

O `KiboFwkMcp` expõe ferramentas com `@app.tool()`; o `KiboFwkMcpClient` as
lista e as invoca.

```bash
uv add "kibo-fwk[mcp]"
OPENAI_API_KEY=sk-... uv run python examples/mcp_server_example.py    # KIBO_MCP_PORT, KIBO_MCP_TRANSPORT
uv run python examples/mcp_client_example.py
```

```python
from kibo_fwk import KiboFwkMcp, McpServerParams

app = KiboFwkMcp(McpServerParams(name="tools"))


@app.tool()
async def ask(question: str) -> str:
    return f"Resposta a: {question}"


app.run()
```

```python
from kibo_fwk import KiboFwkMcpClient, McpClientConfig

async with KiboFwkMcpClient(config=McpClientConfig(url="http://localhost:8000/mcp")) as client:
    tools = await client.list_tools()          # também list_tools_raw()
    result = await client.call_tool("ask", {"question": "Capital da França?"})
```

Transportes: streamable HTTP com ou sem estado (`KIBO_MCP_STATELESS_HTTP`,
`KIBO_MCP_JSON_RESPONSE`) e SSE (`KIBO_MCP_TRANSPORT=sse`). Exemplos por
transporte: `mcp_server_stateful_sse_example.py`,
`mcp_server_stateless_json_example.py` e seus clientes. Para proteger o
servidor MCP com JWT: `mcp_jwt_verifier_from_env()` em `kibo_fwk.oauth`.

### Ferramentas de envio tipadas

Quando um agente que roda em outro runtime termina uma tarefa, convém que ele entregue o
resultado chamando uma ferramenta cujo argumento é um modelo Pydantic, e não como texto
livre. O `SubmitTool` (em `kibo_fwk.mcp`, sem depender do SDK do MCP) valida o payload com o
modelo e com uma verificação de domínio opcional; se falhar, devolve ao agente os erros
como `campo: motivo` (nunca repete a entrada) para que ele corrija e tente de novo, com um
máximo de tentativas por tarefa. É o padrão do `kibo_fwk.instructor` levado à fronteira do MCP.

```python
from kibo_fwk.mcp import SubmitTool

async def tables_exist(plan: Plan) -> list[str]:
    return [f"tables: unknown table {t}" for t in plan.tables if t not in known]

submit_plan = SubmitTool(
    Plan,
    accept=store_plan,          # async (task_id, plan): salva o resultado
    validate=tables_exist,      # async (plan) -> lista de erros
    reject=mark_failed,         # async (task_id, outcome): outcome.exhausted no final
    attempts=draft_attempts,    # AttemptCounter apoiado no registro da tarefa
    max_attempts=3,
)

@mcp.tool()
async def submit_load_plan(task_id: str, plan: dict) -> dict:
    return (await submit_plan.submit(task_id, plan)).as_answer()
```

O `MemoryAttemptCounter` conta em memória (um processo, testes); em produção o contador vive
no mesmo registro da tarefa, para que as tentativas sobrevivam a uma reinicialização.

### Servidor com ferramentas conforme quem chama

O `GatedFastMCP` (`kibo_fwk.mcp.gated`, extra `mcp-sdk`: apenas o SDK oficial `mcp`, sem
`fastmcp`) é um `FastMCP` cuja listagem de ferramentas depende de quem chama: cada ferramenta
com gate só é listada se o seu gate (`async () -> bool`) disser que sim; um gate que diz
que não, ou que falha, a oculta (fail-closed). Ocultar não é autorizar: cada ferramenta volta a
verificar a permissão quando é chamada.

```python
from kibo_fwk.mcp.gated import GatedFastMCP

server = GatedFastMCP("kibo", gates={"run_workflow": caller_may_run})
```

Os tokens opacos são armazenados por hash com `kibo_fwk.security.hash_token`
(SHA-256); o servidor de autorização MCP o utiliza.

## O que pode dar errado

- **O CopilotKit não recebe eventos**: o runtime Node deve apontar para o endpoint
  AG-UI (`POST /` ou o `path` do `add_agui_route`) e enviar a API key.
- **O Agent Card aponta para `localhost`** após o `attach_a2a`: defina
  `KIBO_A2A_RUN_URL` com a URL pública do host.
- **O MCP cai ao iniciar o host**: não chame `attach_mcp` depois do
  `run()`; o lifespan é mesclado no momento do attach.
- **`ImportError` ao importar um protocolo**: falta o extra (`[agui]`,
  `[a2a]`, `[mcp]`); a mensagem inclui o comando exato.
- **Hypercorn com `reload=True` e workers**: não combine os dois; use o `reload`
  apenas em desenvolvimento.
