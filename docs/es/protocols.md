# Protocolos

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

### Skills, prompts, recursos, eventos y preguntas

Desde la 0.3 el extra `mcp` funciona sobre FastMCP 4 y la versión 2026-07-28
del protocolo. Además de herramientas, un servidor ofrece:

| Qué | Servidor | Cliente |
|---|---|---|
| Prompts | `@app.prompt()` | `list_prompts()`, `get_prompt(name, args)` |
| Recursos | `@app.resource("uri")` | `list_resources()`, `read_resource(uri)` |
| Skills | `app.add_skill(...)`, `app.add_skills_directory(path)` | `list_skills()`, `read_skill(uri)` |
| Eventos (extra `mcp-events`, experimental) | `@app.event("name")`, `await app.emit(payload)` | `list_events()`, `subscribe_events(name)` |
| Progreso y logs | `ctx.report_progress(...)`, `ctx.info(...)` | `progress_handler=`, `log_handler=` |
| Preguntas al usuario | `await ask(ctx, message, Model)` | `elicitation_handler=` |

```python
from pydantic import BaseModel

from kibo_fwk import KiboFwkMcp
from kibo_fwk.mcp import Context, InputRequired, ask

app = KiboFwkMcp(name="Release desk")
app.add_skill(
    name="release-notes",
    description="Write release notes from the merged changes.",
    instructions="# Release notes\n\nGroup the changes by theme.\n",
)


@app.event("release.published")
class ReleasePublished(BaseModel):
    version: str
    channel: str


class Channel(BaseModel):
    channel: str


@app.tool()
async def publish(version: str, ctx: Context) -> str | InputRequired:
    answer = await ask(ctx, f"Which channel gets {version}?", Channel)
    if isinstance(answer, InputRequired):
        return answer
    if answer.action != "accept":
        return f"{version} not published"
    await ctx.info(f"{version}: push the tag")
    await ctx.report_progress(1, 1, "push the tag")
    await app.emit(ReleasePublished(version=version, channel=answer.data.channel))
    return f"{version} published to {answer.data.channel}"
```

```python
async def choose(message, response_type, params, context):
    return response_type(channel="stable")


async with KiboFwkMcpClient(
    url, api_key=key, elicitation_handler=choose, log_handler=show_log, progress_handler=show_progress
) as client:
    skill = await client.read_skill((await client.list_skills())[0].uri)
    prompt = await client.get_prompt("announce", {"version": "1.4.0"})
    result = await client.call_tool("publish", {"version": "1.4.0"})
    async for event in client.subscribe_events("release.published"):
        ...
```

```bash
uv add "kibo-fwk[mcp-events]"
uv run python examples/mcp_features_server.py
KIBO_MCP_CLIENT_API_KEY=sk-mcp-demo uv run python examples/mcp_features_client.py
```

En el protocolo 2026-07-28 un servidor no puede enviar una petición en mitad
de una llamada: la herramienta devuelve la pregunta y el cliente la vuelve a
llamar con la respuesta. `ask` hace eso, y en el protocolo anterior pregunta
directamente. De ahí salen dos reglas: el tipo de retorno de la herramienta
incluye `InputRequired`, y el código anterior a `ask` se ejecuta dos veces, así
que primero se pregunta y después se actúa.

Un servidor sin estado no mantiene ninguna conexión abierta, así que sus
eventos se leen por sondeo: `app.enable_events(push=False, poll_interval_ms=1000)`.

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
  AG-UI (`POST /` o la `path` de `add_agui_route`) y enviar la API key. Si la
  clave falta o no es válida, el log del servidor lo dice. Si la respuesta llega
  de golpe detrás de nginx con gzip, envía `X-Accel-Buffering: no` también desde la
  ruta del runtime, como hace `examples/copilotkit_ui`.
- **El Agent Card apunta a `localhost`**: el servidor no puede saber su dirección
  pública. Fija `KIBO_A2A_RUN_URL` con la URL pública del host; la ruta de
  `attach_a2a` se añade sola. Al arrancar, un aviso lo recuerda.
- **`attach_mcp() was called after the server started`**: llámalo antes de
  `run()`; el lifespan se fusiona en el momento del attach.
- **`ctx.elicit` falla al subir a la 0.3**: el protocolo 2026-07-28 no admite
  peticiones del servidor durante una llamada. Usa `ask` de `kibo_fwk.mcp`, que
  funciona en las dos versiones del protocolo.
- **`ImportError` al importar un protocolo**: falta el extra (`[agui]`,
  `[a2a]`, `[mcp]`); el mensaje incluye el comando exacto.
