# Protokolle

Derselbe Agent kann über REST, AG-UI (CopilotKit), A2A und MCP bereitgestellt
werden, einzeln oder kombiniert auf einem einzigen FastAPI-Server. Dieses
Kapitel erklärt jedes Protokoll, wie du sie kombinierst und wie du den
ASGI-Server auswählst.

## AG-UI / CopilotKit

`KiboFwkAgui` stellt einen Agenten über das offene Protokoll [AG-UI](https://ag-ui.com)
bereit: typisierte SSE-Events (`RUN_STARTED`, `TEXT_MESSAGE_*`, `TOOL_CALL_*`,
`STATE_SNAPSHOT`, `RUN_FINISHED`…). Jedes AG-UI-Frontend, insbesondere
CopilotKit, kann sich verbinden.

```
CopilotKit (React)  ──CopilotRuntime + HttpAgent──▶  KiboFwkAgui  ──AG-UI SSE──▶  Client
```

Der Handler ist ein **asynchroner Generator**. Jeder Wert, den er liefert, ist
entweder Text (`str` oder dict), der in `TEXT_MESSAGE_*` übersetzt wird, oder
ein Event aus `ag_ui.core`, das unverändert weitergereicht wird (*Passthrough*:
Tool Calls, State, generative UI). Der Server rahmt jeden Run mit
`RUN_STARTED`/`RUN_FINISHED` ein und meldet Fehler als `RUN_ERROR`. Er ist
unabhängig von der Engine: LangGraph oder andere liefern aus `@app.agent`.

```python
from kibo_fwk.agui import AguiServerParams, RunAgentInput, StateSnapshotEvent
from kibo_fwk.agui.server import KiboFwkAgui

app = KiboFwkAgui(AguiServerParams(name="My Agent", api_keys={"sk-agui-xyz": "ui"}))


@app.agent
async def run(run_input: RunAgentInput, context):
    yield "Hallo"                                 # Text → TEXT_MESSAGE_*
    yield {"content": " Welt"}                    # dict mit Text
    yield StateSnapshotEvent(snapshot={"k": 1})   # Passthrough


app.run()   # AG-UI-Endpoint auf POST /
```

Um ihn als native Route in eine bestehende FastAPI-App einzubetten (teilt
`/docs` und Middleware): `add_agui_route(api, app, path="/copilotkit")`. Als
isolierte Sub-App: `mount_agui(...)`.

> **CopilotKit Python ist nicht nötig.** CopilotKit konsumiert den nativen
> AG-UI-Endpoint aus seiner Node-Runtime (`CopilotRuntime` + `HttpAgent`). Das
> Python-Paket `copilotkit` würde ein Upgrade von `pydantic` erzwingen und
> koppelt an LangGraph.

Beispiele: `examples/agui_server_example.py` (Backend),
`examples/agui_fastapi_route_example.py` (Route in bestehendem FastAPI),
`examples/copilotkit_ui/` (vollständiges Frontend mit Next.js + CopilotKit) und
`examples/multiprotocol_agent/` (AG-UI + A2A + MCP-Client mit API-Key).

## Multiprotokoll: alles von einem einzigen Server

`KiboFwkRestApp` ist der Host (FastAPI), und das Framework setzt die übrigen
Protokolle darauf zusammen. Jedes `attach_*` teilt dasselbe API-Key-Gate, die
OpenAPI-Docs und den Lifespan (auch den des Session-Managers von MCP, der
automatisch zusammengeführt wird):

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-...": "ui"}))


@app.entrypoint                       # REST   POST /invoke
async def invoke(payload, ctx): ...


app.attach_agui(agui, path="/agui")   # AG-UI  (CopilotKit)
app.attach_a2a(a2a, path="/a2a")      # A2A    (setzt die URL der AgentCard)
app.attach_mcp(mcp, path="/mcp")      # MCP    (führt den Lifespan zusammen)

app.run()   # ein einziger Server stellt REST + AG-UI + A2A + MCP bereit
```

Jedes Protokoll lässt sich weiterhin einzeln starten (`KiboFwkAgui`,
`KiboFwkAgentA2A`, `KiboFwkMcp`, `KiboFwkRestApp`). Vollständiges Beispiel mit
zwei Agenten (UI → AG-UI → Agent A → A2A → Agent B → öffentliches MCP):
`examples/multiprotocol_agent/`.

## ASGI-Server: Uvicorn oder Hypercorn

Das Framework ist unabhängig vom ASGI-Server; ausgewählt wird er mit `server=`
in `run()`.

### Uvicorn (Standard)

```python
app.run(host="0.0.0.0", port=8080, server="uvicorn")
app.run(host="0.0.0.0", port=8080, server="uvicorn", show_banner=False)  # ohne Banner
app.run(port=8080, workers=4)     # mehrere Prozesse
app.run(port=8080, reload=True)   # Reload in der Entwicklung
```

```bash
uv run uvicorn examples.rest_server_example:app --host 0.0.0.0 --port 8080 --workers 4
```

Vorteile: Performance mit `uvloop`, ausgereiftes Ökosystem, `--reload` und
`--workers` nativ. Das ist die Wahl für den allgemeinen Fall.

### Hypercorn

Native Unterstützung für HTTP/2 und HTTP/3 (QUIC) sowie für Trio zusätzlich zu
asyncio.

```bash
uv add "kibo-fwk[hypercorn]"
OPENAI_API_KEY=sk-... uv run python examples/rest_hypercorn_example.py
```

```python
app.run(host="0.0.0.0", port=8080, reload=True, server="hypercorn")
```

Wähle Hypercorn, wenn du HTTP/2-Multiplexing, mobile Clients in instabilen
Netzen (HTTP/3) oder Trio brauchst. In allen anderen Fällen bleib bei Uvicorn.
Endpoints, Verträge und Clients sind mit beiden identisch.

## A2A (Agent-to-Agent)

A2A-Protokoll 1.0 über JSON-RPC (SDK 1.x). Um Tasks bereitzustellen, die deine
Anwendung bereits speichert, nutze `kibo_fwk.a2a.gateway.a2a_routes`: Du
implementierst `A2AGateway`, und die Authentifizierung ist verpflichtend.
Implementierst du zusätzlich `stream_message` und `subscribe_to_task`
(`A2AStreamingGateway`), bedient es `SendStreamingMessage` und
`SubscribeToTask` per SSE; ohne sie lehnt es diese ab. Beim Umstieg von 0.3:
`new_agent_text_message` wird zu `new_text_message`, und die Typen sind Protobuf
(`TaskState.TASK_STATE_WORKING`).

`KiboFwkAgentA2A` veröffentlicht eine Agent Card und bearbeitet Tasks;
`KiboFwkA2AClient` sendet sie.

```bash
uv add "kibo-fwk[a2a]"
OPENAI_API_KEY=sk-... uv run python examples/a2a_server_example.py   # KIBO_A2A_PORT, Standard 8000
uv run python examples/a2a_client_example.py
```

- Die Card wird unter `http://localhost:8000/.well-known/agent-card.json`
  veröffentlicht.
- Der Client löst die `agent_card` auf; `client.send("...")` liefert das letzte
  serialisierte Event, und mit `client.send_stream("...")` kannst du alle
  konsumieren.
- Beim Zusammensetzen mit `attach_a2a(a2a, path="/a2a")` setzt das Framework
  die URL der Agent Card auf die des Hosts.

```python
from kibo_fwk import KiboFwkA2AClient, A2AClientConfig

async with KiboFwkA2AClient(config=A2AClientConfig(base_url="http://localhost:8000")) as client:
    print(await client.send("Was ist die Hauptstadt von Frankreich?"))
    async for event in client.send_stream("Erzähl mir die Geschichte Roms"):
        print(event)
```

## MCP

`KiboFwkMcp` stellt Tools mit `@app.tool()` bereit; `KiboFwkMcpClient` listet
sie auf und ruft sie auf.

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
    return f"Antwort auf: {question}"


app.run()
```

```python
from kibo_fwk import KiboFwkMcpClient, McpClientConfig

async with KiboFwkMcpClient(config=McpClientConfig(url="http://localhost:8000/mcp")) as client:
    tools = await client.list_tools()          # auch list_tools_raw()
    result = await client.call_tool("ask", {"question": "Hauptstadt von Frankreich?"})
```

Transporte: Streamable HTTP mit oder ohne State (`KIBO_MCP_STATELESS_HTTP`,
`KIBO_MCP_JSON_RESPONSE`) und SSE (`KIBO_MCP_TRANSPORT=sse`). Beispiele pro
Transport: `mcp_server_stateful_sse_example.py`,
`mcp_server_stateless_json_example.py` und ihre Clients. Um den MCP-Server mit
JWT zu schützen: `mcp_jwt_verifier_from_env()` in `kibo_fwk.oauth`.

### Skills, Prompts, Ressourcen, Events und Fragen

Ab 0.3 läuft das Extra `mcp` auf FastMCP 4 und der Protokollversion
2026-07-28. Neben Tools bietet ein Server:

| Was | Server | Client |
|---|---|---|
| Prompts | `@app.prompt()` | `list_prompts()`, `get_prompt(name, args)` |
| Ressourcen | `@app.resource("uri")` | `list_resources()`, `read_resource(uri)` |
| Skills | `app.add_skill(...)`, `app.add_skills_directory(path)` | `list_skills()`, `read_skill(uri)` |
| Events (Extra `mcp-events`, experimentell) | `@app.event("name")`, `await app.emit(payload)` | `list_events()`, `subscribe_events(name)` |
| Fortschritt und Logs | `ctx.report_progress(...)`, `ctx.info(...)` | `progress_handler=`, `log_handler=` |
| Fragen an den Benutzer | `await ask(ctx, message, Model)` | `elicitation_handler=` |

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

Im Protokoll 2026-07-28 kann ein Server mitten in einem Aufruf keine Anfrage
senden: Das Tool gibt die Frage zurück, und der Client ruft es mit der Antwort
erneut auf. `ask` übernimmt das, und im früheren Protokoll fragt es direkt.
Daraus folgen zwei Regeln: Der Rückgabetyp des Tools enthält `InputRequired`,
und der Code vor `ask` läuft zweimal; also erst fragen, dann handeln.

Ein zustandsloser Server hält keine Verbindung offen, seine Events werden
daher per Polling gelesen: `app.enable_events(push=False, poll_interval_ms=1000)`.

### Typisierte Submit-Tools

Wenn ein Agent, der in einer anderen Runtime läuft, eine Aufgabe abschließt, ist
es sinnvoll, dass er das Ergebnis durch den Aufruf eines Tools abliefert, dessen
Argument ein Pydantic-Modell ist, und nicht als freien Text. `SubmitTool` (in
`kibo_fwk.mcp`, ohne Abhängigkeit vom MCP-SDK) validiert den Payload mit dem
Modell und mit einer optionalen Domänenprüfung; schlägt sie fehl, gibt es dem
Agenten die Fehler als `Feld: Grund` zurück (die Eingabe wird nie wiederholt),
damit er korrigiert und es erneut versucht, mit einer maximalen Anzahl von
Versuchen pro Task. Es ist das Muster von `kibo_fwk.instructor`, an die
MCP-Grenze getragen.

```python
from kibo_fwk.mcp import SubmitTool

async def tables_exist(plan: Plan) -> list[str]:
    return [f"tables: unknown table {t}" for t in plan.tables if t not in known]

submit_plan = SubmitTool(
    Plan,
    accept=store_plan,          # async (task_id, plan): speichert das Ergebnis
    validate=tables_exist,      # async (plan) -> Liste von Fehlern
    reject=mark_failed,         # async (task_id, outcome): outcome.exhausted am Ende
    attempts=draft_attempts,    # AttemptCounter, gestützt auf das Register des Tasks
    max_attempts=3,
)

@mcp.tool()
async def submit_load_plan(task_id: str, plan: dict) -> dict:
    return (await submit_plan.submit(task_id, plan)).as_answer()
```

`MemoryAttemptCounter` zählt im Arbeitsspeicher (ein Prozess, Tests); in
Produktion lebt der Zähler im selben Register wie der Task, damit die Versuche
einen Neustart überstehen.

### Server mit Tools abhängig vom Aufrufer

`GatedFastMCP` (`kibo_fwk.mcp.gated`, Extra `mcp-sdk`: nur das offizielle
SDK `mcp`, ohne `fastmcp`) ist ein `FastMCP`, dessen Tool-Liste vom Aufrufer
abhängt: Jedes Tool mit Gate wird nur aufgelistet, wenn sein Gate
(`async () -> bool`) zustimmt; ein Gate, das ablehnt oder fehlschlägt, blendet
es aus (fail-closed). Ausblenden ist keine Autorisierung: Jedes Tool prüft die
Berechtigung beim Aufruf erneut.

```python
from kibo_fwk.mcp.gated import GatedFastMCP

server = GatedFastMCP("kibo", gates={"run_workflow": caller_may_run})
```

Opake Tokens werden per Hash mit `kibo_fwk.security.hash_token` (SHA-256)
gespeichert; das nutzt der MCP-Autorisierungsserver.

## Was schiefgehen kann

- **CopilotKit empfängt keine Events**: Die Node-Runtime muss auf den
  AG-UI-Endpoint zeigen (`POST /` oder den `path` von `add_agui_route`) und den
  API-Key senden.
- **Die Agent Card zeigt auf `localhost`** nach `attach_a2a`: Setze
  `KIBO_A2A_RUN_URL` auf die öffentliche URL des Hosts.
- **MCP fällt beim Start des Hosts aus**: Rufe `attach_mcp` nicht nach `run()`
  auf; der Lifespan wird im Moment des Attach zusammengeführt.
- **Ein eigenes `auth=` wird nach dem Upgrade auf 0.3 abgelehnt**: Der
  MCP-Client von FastMCP 4 nutzt `httpx2`. Leite die Klasse von `httpx2.Auth`
  ab; `api_key=` und ein Bearer-Token als String bleiben unverändert.
- **`ctx.elicit` schlägt nach dem Upgrade auf 0.3 fehl**: Das Protokoll
  2026-07-28 kennt keine Anfragen des Servers während eines Aufrufs. Nutze
  `ask` aus `kibo_fwk.mcp`; es funktioniert mit beiden Protokollversionen.
- **`ImportError` beim Import eines Protokolls**: Das Extra fehlt (`[agui]`,
  `[a2a]`, `[mcp]`); die Meldung enthält den genauen Befehl.
- **Hypercorn mit `reload=True` und Workern**: Kombiniere beides nicht; nutze
  `reload` nur in der Entwicklung.
