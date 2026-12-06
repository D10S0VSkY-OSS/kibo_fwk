# 04 · Protocolos: AG-UI, multi-protocolo, ASGI, A2A y MCP

Un mismo agente puede exponerse por REST, AG-UI (CopilotKit), A2A y MCP, por
separado o compuestos sobre un único servidor FastAPI. Este capítulo explica
cada protocolo, cómo combinarlos y cómo elegir el servidor ASGI.

## AG-UI / CopilotKit

`KiboFwkAgui` expone un agente por el protocolo abierto [AG-UI](https://ag-ui.com):
eventos SSE tipados (`RUN_STARTED`, `TEXT_MESSAGE_*`, `TOOL_CALL_*`,
`STATE_SNAPSHOT`, `RUN_FINISHED`…). Cualquier frontend AG-UI, en especial
CopilotKit, puede conectarse.

```
CopilotKit (React)  ──CopilotRuntime + HttpAgent──▶  KiboFwkAgui  ──AG-UI SSE──▶  cliente
```

El handler es un **generador asíncrono**. Cada valor que emite es texto (`str`
o dict), que se traduce a `TEXT_MESSAGE_*`, o un evento de `ag_ui.core`, que
se reenvía tal cual (*passthrough*: tool calls, estado, UI generativa). El
servidor enmarca cada run con `RUN_STARTED`/`RUN_FINISHED` y reporta fallos
como `RUN_ERROR`. Es agnóstico al motor: LangGraph u otros emiten desde
`@app.agent`.

```python
from kibo_fwk.agui import AguiServerParams, RunAgentInput, StateSnapshotEvent
from kibo_fwk.agui.server import KiboFwkAgui

app = KiboFwkAgui(AguiServerParams(name="My Agent", api_keys={"sk-agui-xyz": "ui"}))


@app.agent
async def run(run_input: RunAgentInput, context):
    yield "Hola"                                  # texto → TEXT_MESSAGE_*
    yield {"content": " mundo"}                   # dict con texto
    yield StateSnapshotEvent(snapshot={"k": 1})   # passthrough


app.run()   # endpoint AG-UI en POST /
```

Para incrustarlo en un FastAPI existente como ruta nativa (comparte `/docs` y
middleware): `add_agui_route(api, app, path="/copilotkit")`. Como sub-app
aislada: `mount_agui(...)`.

> **CopilotKit Python no es necesario.** CopilotKit consume el endpoint AG-UI
> nativo desde su runtime Node (`CopilotRuntime` + `HttpAgent`). El paquete
> Python `copilotkit` exigiría subir `pydantic` y acopla a LangGraph.

Ejemplos: `examples/agui_server_example.py` (backend),
`examples/agui_fastapi_route_example.py` (ruta en FastAPI existente),
`examples/copilotkit_ui/` (frontend Next.js + CopilotKit completo) y
`examples/multiprotocol_agent/` (AG-UI + A2A + cliente MCP con API key).

## Multi-protocolo: todos desde un solo servidor

`KiboFwkRestApp` es el host (FastAPI) y el framework compone los demás
protocolos sobre él. Cada `attach_*` comparte el mismo gate de API key, los
docs OpenAPI y el lifespan (incluido el del session-manager de MCP, que se
fusiona automáticamente):

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-...": "ui"}))


@app.entrypoint                       # REST   POST /invoke
async def invoke(payload, ctx): ...


app.attach_agui(agui, path="/agui")   # AG-UI  (CopilotKit)
app.attach_a2a(a2a, path="/a2a")      # A2A    (fija la url del AgentCard)
app.attach_mcp(mcp, path="/mcp")      # MCP    (fusiona el lifespan)

app.run()   # un solo servidor expone REST + AG-UI + A2A + MCP
```

Cada protocolo sigue pudiendo levantarse por separado (`KiboFwkAgui`,
`KiboFwkAgentA2A`, `KiboFwkMcp`, `KiboFwkRestApp`). Ejemplo completo con dos
agentes (UI → AG-UI → Agente A → A2A → Agente B → MCP público):
`examples/multiprotocol_agent/`.

## Servidor ASGI: Uvicorn o Hypercorn

El framework es agnóstico al servidor ASGI; se elige con `server=` en `run()`.

### Uvicorn (por defecto)

```python
app.run(host="0.0.0.0", port=8080, server="uvicorn")
app.run(host="0.0.0.0", port=8080, server="uvicorn", show_banner=False)  # sin banner
app.run(port=8080, workers=4)     # multiproceso
app.run(port=8080, reload=True)   # recarga en desarrollo
```

```bash
uv run uvicorn examples.rest_server_example:app --host 0.0.0.0 --port 8080 --workers 4
```

Ventajas: rendimiento con `uvloop`, ecosistema maduro, `--reload` y
`--workers` nativos. Es la opción para el caso general.

### Hypercorn

Soporte nativo de HTTP/2 y HTTP/3 (QUIC) y de Trio además de asyncio.

```bash
uv add "kibo-fwk[hypercorn]"
OPENAI_API_KEY=sk-... uv run python examples/rest_hypercorn_example.py
```

```python
app.run(host="0.0.0.0", port=8080, reload=True, server="hypercorn")
```

Elige Hypercorn si necesitas multiplexación HTTP/2, clientes móviles en redes
inestables (HTTP/3) o Trio. Quédate con Uvicorn en el resto de casos. Los
endpoints, contratos y clientes son idénticos con ambos.

## A2A (Agent-to-Agent)

Protocolo A2A 1.0 por JSON-RPC (SDK 1.x). Para exponer tareas que ya guarda tu
aplicación, usa `kibo_fwk.a2a.gateway.a2a_routes`: implementas `A2AGateway` y la
autenticación es obligatoria. Si además implementas `stream_message` y
`subscribe_to_task` (`A2AStreamingGateway`), atiende `SendStreamingMessage` y
`SubscribeToTask` por SSE; sin ellos los rechaza. Al venir de 0.3: `new_agent_text_message` pasa a
`new_text_message` y los tipos son protobuf (`TaskState.TASK_STATE_WORKING`).

`KiboFwkAgentA2A` publica un Agent Card y atiende tareas; `KiboFwkA2AClient`
las envía.

```bash
uv add "kibo-fwk[a2a]"
OPENAI_API_KEY=sk-... uv run python examples/a2a_server_example.py   # KIBO_A2A_PORT, por defecto 8000
uv run python examples/a2a_client_example.py
```

- El card se publica en `http://localhost:8000/.well-known/agent-card.json`.
- El cliente resuelve `agent_card`; `client.send("...")` devuelve el último
  evento serializado y `client.send_stream("...")` permite consumir todos.
- Al componerlo con `attach_a2a(a2a, path="/a2a")` el framework fija la URL
  del Agent Card a la del host.

```python
from kibo_fwk import KiboFwkA2AClient, A2AClientConfig

async with KiboFwkA2AClient(config=A2AClientConfig(base_url="http://localhost:8000")) as client:
    print(await client.send("¿Cuál es la capital de Francia?"))
    async for event in client.send_stream("Cuéntame la historia de Roma"):
        print(event)
```

## MCP

`KiboFwkMcp` expone herramientas con `@app.tool()`; `KiboFwkMcpClient` las
lista y las invoca.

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
    return f"Respuesta a: {question}"


app.run()
```

```python
from kibo_fwk import KiboFwkMcpClient, McpClientConfig

async with KiboFwkMcpClient(config=McpClientConfig(url="http://localhost:8000/mcp")) as client:
    tools = await client.list_tools()          # también list_tools_raw()
    result = await client.call_tool("ask", {"question": "¿Capital de Francia?"})
```

Transportes: streamable HTTP con estado o sin estado (`KIBO_MCP_STATELESS_HTTP`,
`KIBO_MCP_JSON_RESPONSE`) y SSE (`KIBO_MCP_TRANSPORT=sse`). Ejemplos por
transporte: `mcp_server_stateful_sse_example.py`,
`mcp_server_stateless_json_example.py` y sus clientes. Para proteger el
servidor MCP con JWT: `mcp_jwt_verifier_from_env()` en `kibo_fwk.oauth`.

### Herramientas de envío tipadas

Cuando un agente que corre en otro runtime termina una tarea, conviene que entregue el
resultado llamando a una herramienta cuyo argumento es un modelo Pydantic, y no como texto
libre. `SubmitTool` (en `kibo_fwk.mcp`, sin depender del SDK de MCP) valida el payload con el
modelo y con una comprobación de dominio opcional; si falla, devuelve al agente los errores
como `campo: motivo` (nunca repite la entrada) para que corrija y vuelva a intentarlo, con un
máximo de intentos por tarea. Es el patrón de `kibo_fwk.instructor` llevado a la frontera MCP.

```python
from kibo_fwk.mcp import SubmitTool

async def tables_exist(plan: Plan) -> list[str]:
    return [f"tables: unknown table {t}" for t in plan.tables if t not in known]

submit_plan = SubmitTool(
    Plan,
    accept=store_plan,          # async (task_id, plan): guarda el resultado
    validate=tables_exist,      # async (plan) -> lista de errores
    reject=mark_failed,         # async (task_id, outcome): outcome.exhausted al final
    attempts=draft_attempts,    # AttemptCounter respaldado por el registro de la tarea
    max_attempts=3,
)

@mcp.tool()
async def submit_load_plan(task_id: str, plan: dict) -> dict:
    return (await submit_plan.submit(task_id, plan)).as_answer()
```

`MemoryAttemptCounter` cuenta en memoria (un proceso, tests); en producción el contador vive
en el mismo registro que la tarea, para que los intentos sobrevivan a un reinicio.

### Servidor con herramientas según quién llama

`GatedFastMCP` (`kibo_fwk.mcp.gated`, extra `mcp-sdk`: solo el SDK oficial `mcp`, sin
`fastmcp`) es un `FastMCP` cuyo listado de herramientas depende del llamante: cada herramienta
con puerta se lista solo si su puerta (`async () -> bool`) dice que sí; una puerta que dice
que no o que falla la oculta (fail-closed). Ocultar no es autorizar: cada herramienta vuelve a
comprobar el permiso cuando se la llama.

```python
from kibo_fwk.mcp.gated import GatedFastMCP

server = GatedFastMCP("kibo", gates={"run_workflow": caller_may_run})
```

Los tokens opacos se guardan por hash con `kibo_fwk.security.hash_token`
(SHA-256); lo usa el servidor de autorización MCP.

## Qué puede fallar

- **CopilotKit no recibe eventos**: el runtime Node debe apuntar al endpoint
  AG-UI (`POST /` o la `path` de `add_agui_route`) y enviar la API key.
- **El Agent Card apunta a `localhost`** tras `attach_a2a`: fija
  `KIBO_A2A_RUN_URL` con la URL pública del host.
- **El MCP se cae al arrancar el host**: no llames a `attach_mcp` después de
  `run()`; el lifespan se fusiona en el momento del attach.
- **`ImportError` al importar un protocolo**: falta el extra (`[agui]`,
  `[a2a]`, `[mcp]`); el mensaje incluye el comando exacto.
- **Hypercorn con `reload=True` y workers**: no combines ambos; usa `reload`
  solo en desarrollo.
