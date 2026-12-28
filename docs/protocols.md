# Protocols

A single agent can be exposed over REST, AG-UI (CopilotKit), A2A and MCP,
separately or composed on one FastAPI server. This chapter explains each
protocol, how to combine them, and how to choose the ASGI server.

## AG-UI / CopilotKit

`KiboFwkAgui` exposes an agent over the open [AG-UI](https://ag-ui.com) protocol:
typed SSE events (`RUN_STARTED`, `TEXT_MESSAGE_*`, `TOOL_CALL_*`,
`STATE_SNAPSHOT`, `RUN_FINISHED`…). Any AG-UI frontend, CopilotKit in
particular, can connect.

```
CopilotKit (React)  ──CopilotRuntime + HttpAgent──▶  KiboFwkAgui  ──AG-UI SSE──▶  client
```

The handler is an **async generator**. Each value it yields is either text
(`str` or dict), which is translated into `TEXT_MESSAGE_*`, or an `ag_ui.core`
event, which is forwarded as is (*passthrough*: tool calls, state, generative
UI). The server wraps each run in `RUN_STARTED`/`RUN_FINISHED` and reports
failures as `RUN_ERROR`. It is engine-agnostic: LangGraph or others emit from
`@app.agent`.

```python
from kibo_fwk.agui import AguiServerParams, RunAgentInput, StateSnapshotEvent
from kibo_fwk.agui.server import KiboFwkAgui

app = KiboFwkAgui(AguiServerParams(name="My Agent", api_keys={"sk-agui-xyz": "ui"}))


@app.agent
async def run(run_input: RunAgentInput, context):
    yield "Hello"                                 # text → TEXT_MESSAGE_*
    yield {"content": " world"}                   # dict with text
    yield StateSnapshotEvent(snapshot={"k": 1})   # passthrough


app.run()   # AG-UI endpoint at POST /
```

To embed it in an existing FastAPI app as a native route (it shares `/docs` and
middleware): `add_agui_route(api, app, path="/copilotkit")`. As an isolated
sub-app: `mount_agui(...)`.

> **The CopilotKit Python package is not needed.** CopilotKit consumes the
> native AG-UI endpoint from its Node runtime (`CopilotRuntime` + `HttpAgent`).
> The `copilotkit` Python package would require bumping `pydantic` and ties you
> to LangGraph.

Examples: `examples/agui_server_example.py` (backend),
`examples/agui_fastapi_route_example.py` (route in an existing FastAPI app),
`examples/copilotkit_ui/` (complete Next.js + CopilotKit frontend) and
`examples/multiprotocol_agent/` (AG-UI + A2A + MCP client with API key).

## Multi-protocol: everything from a single server

`KiboFwkRestApp` is the host (FastAPI) and the framework composes the other
protocols on top of it. Each `attach_*` shares the same API key gate, the
OpenAPI docs and the lifespan (including the MCP session manager's, which is
merged automatically):

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-...": "ui"}))


@app.entrypoint                       # REST   POST /invoke
async def invoke(payload, ctx): ...


app.attach_agui(agui, path="/agui")   # AG-UI  (CopilotKit)
app.attach_a2a(a2a, path="/a2a")      # A2A    (sets the AgentCard url)
app.attach_mcp(mcp, path="/mcp")      # MCP    (merges the lifespan)

app.run()   # a single server exposes REST + AG-UI + A2A + MCP
```

Each protocol can still be started on its own (`KiboFwkAgui`,
`KiboFwkAgentA2A`, `KiboFwkMcp`, `KiboFwkRestApp`). A complete example with two
agents (UI → AG-UI → Agent A → A2A → Agent B → public MCP):
`examples/multiprotocol_agent/`.

## ASGI server: Uvicorn or Hypercorn

The framework is ASGI-server agnostic; you choose with `server=` in `run()`.

### Uvicorn (default)

```python
app.run(host="0.0.0.0", port=8080, server="uvicorn")
app.run(host="0.0.0.0", port=8080, server="uvicorn", show_banner=False)  # no banner
app.run(port=8080, workers=4)     # multiprocess
app.run(port=8080, reload=True)   # reload in development
```

```bash
uv run uvicorn examples.rest_server_example:app --host 0.0.0.0 --port 8080 --workers 4
```

Advantages: performance with `uvloop`, a mature ecosystem, and native
`--reload` and `--workers`. It is the choice for the general case.

### Hypercorn

Native support for HTTP/2 and HTTP/3 (QUIC) and for Trio in addition to asyncio.

```bash
uv add "kibo-fwk[hypercorn]"
OPENAI_API_KEY=sk-... uv run python examples/rest_hypercorn_example.py
```

```python
app.run(host="0.0.0.0", port=8080, reload=True, server="hypercorn")
```

Choose Hypercorn if you need HTTP/2 multiplexing, mobile clients on unstable
networks (HTTP/3) or Trio. Stick with Uvicorn in every other case. Endpoints,
contracts and clients are identical with both.

## A2A (Agent-to-Agent)

A2A 1.0 protocol over JSON-RPC (SDK 1.x). To expose tasks your application
already stores, use `kibo_fwk.a2a.gateway.a2a_routes`: you implement
`A2AGateway` and authentication is mandatory. If you also implement
`stream_message` and `subscribe_to_task` (`A2AStreamingGateway`), it serves
`SendStreamingMessage` and `SubscribeToTask` over SSE; without them it rejects
them. If you are coming from 0.3: `new_agent_text_message` becomes
`new_text_message` and the types are protobuf (`TaskState.TASK_STATE_WORKING`).

`KiboFwkAgentA2A` publishes an Agent Card and serves tasks; `KiboFwkA2AClient`
sends them.

```bash
uv add "kibo-fwk[a2a]"
OPENAI_API_KEY=sk-... uv run python examples/a2a_server_example.py   # KIBO_A2A_PORT, 8000 by default
uv run python examples/a2a_client_example.py
```

- The card is published at `http://localhost:8000/.well-known/agent-card.json`.
- The client resolves `agent_card`; `client.send("...")` returns the last
  serialized event and `client.send_stream("...")` lets you consume all of them.
- When you compose it with `attach_a2a(a2a, path="/a2a")`, the framework sets
  the Agent Card URL to the host's.

```python
from kibo_fwk import KiboFwkA2AClient, A2AClientConfig

async with KiboFwkA2AClient(config=A2AClientConfig(base_url="http://localhost:8000")) as client:
    print(await client.send("What is the capital of France?"))
    async for event in client.send_stream("Tell me the history of Rome"):
        print(event)
```

## MCP

`KiboFwkMcp` exposes tools with `@app.tool()`; `KiboFwkMcpClient` lists and
calls them.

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
    return f"Answer to: {question}"


app.run()
```

```python
from kibo_fwk import KiboFwkMcpClient, McpClientConfig

async with KiboFwkMcpClient(config=McpClientConfig(url="http://localhost:8000/mcp")) as client:
    tools = await client.list_tools()          # also list_tools_raw()
    result = await client.call_tool("ask", {"question": "Capital of France?"})
```

Transports: streamable HTTP, stateful or stateless (`KIBO_MCP_STATELESS_HTTP`,
`KIBO_MCP_JSON_RESPONSE`), and SSE (`KIBO_MCP_TRANSPORT=sse`). Examples per
transport: `mcp_server_stateful_sse_example.py`,
`mcp_server_stateless_json_example.py` and their clients. To protect the MCP
server with JWT: `mcp_jwt_verifier_from_env()` in `kibo_fwk.oauth`.

### Skills, prompts, resources, events and questions

From 0.3 the `mcp` extra runs on FastMCP 4 and the 2026-07-28 version of the
protocol. Besides tools, a server offers:

| What | Server | Client |
|---|---|---|
| Prompts | `@app.prompt()` | `list_prompts()`, `get_prompt(name, args)` |
| Resources | `@app.resource("uri")` | `list_resources()`, `read_resource(uri)` |
| Skills | `app.add_skill(...)`, `app.add_skills_directory(path)` | `list_skills()`, `read_skill(uri)` |
| Events (extra `mcp-events`, experimental) | `@app.event("name")`, `await app.emit(payload)` | `list_events()`, `subscribe_events(name)` |
| Progress and logs | `ctx.report_progress(...)`, `ctx.info(...)` | `progress_handler=`, `log_handler=` |
| Questions to the user | `await ask(ctx, message, Model)` | `elicitation_handler=` |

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

On the 2026-07-28 protocol a server cannot send a request in the middle of a
call: the tool returns the question, and the client calls it again with the
answer. `ask` does that, and on the earlier protocol it asks directly. Two
rules follow: the return type of the tool includes `InputRequired`, and the
code before `ask` runs twice, so ask first and act afterwards.

A stateless server keeps no connection open, so its events are read by
polling: `app.enable_events(push=False, poll_interval_ms=1000)`.

### Typed submit tools

When an agent running in another runtime finishes a task, it is better for it to
deliver the result by calling a tool whose argument is a Pydantic model, rather
than as free text. `SubmitTool` (in `kibo_fwk.mcp`, with no dependency on the
MCP SDK) validates the payload with the model and with an optional domain check;
if it fails, it returns the errors to the agent as `field: reason` (it never
echoes the input back) so the agent can fix them and try again, up to a maximum
number of attempts per task. It is the `kibo_fwk.instructor` pattern brought to
the MCP boundary.

```python
from kibo_fwk.mcp import SubmitTool

async def tables_exist(plan: Plan) -> list[str]:
    return [f"tables: unknown table {t}" for t in plan.tables if t not in known]

submit_plan = SubmitTool(
    Plan,
    accept=store_plan,          # async (task_id, plan): stores the result
    validate=tables_exist,      # async (plan) -> list of errors
    reject=mark_failed,         # async (task_id, outcome): outcome.exhausted at the end
    attempts=draft_attempts,    # AttemptCounter backed by the task's record
    max_attempts=3,
)

@mcp.tool()
async def submit_load_plan(task_id: str, plan: dict) -> dict:
    return (await submit_plan.submit(task_id, plan)).as_answer()
```

`MemoryAttemptCounter` counts in memory (a single process, tests); in
production the counter lives in the same record as the task, so attempts
survive a restart.

### Server with tools that depend on the caller

`GatedFastMCP` (`kibo_fwk.mcp.gated`, extra `mcp-sdk`: only the official `mcp`
SDK, without `fastmcp`) is a `FastMCP` whose tool listing depends on the caller:
each gated tool is listed only if its gate (`async () -> bool`) says yes; a gate
that says no, or that fails, hides it (fail-closed). Hiding is not authorizing:
each tool checks the permission again when it is called.

```python
from kibo_fwk.mcp.gated import GatedFastMCP

server = GatedFastMCP("kibo", gates={"run_workflow": caller_may_run})
```

Opaque tokens are stored by hash with `kibo_fwk.security.hash_token`
(SHA-256); the MCP authorization server uses it.

## What can go wrong

- **CopilotKit does not receive events**: the Node runtime must point at the
  AG-UI endpoint (`POST /` or the `path` of `add_agui_route`) and send the API
  key. If the key is missing or wrong, the server log says so. If the answer
  arrives all at once behind nginx with gzip, send `X-Accel-Buffering: no` from
  the runtime route too, as `examples/copilotkit_ui` does.
- **The Agent Card points to `localhost`**: the server cannot know its public
  address. Set `KIBO_A2A_RUN_URL` to the host's public URL; the path of
  `attach_a2a` is added to it. At startup a warning reminds you.
- **`attach_mcp() was called after the server started`**: call it before
  `run()`; the lifespan is merged at the moment of the attach.
- **`ctx.elicit` fails after upgrading to 0.3**: the 2026-07-28 protocol has no
  requests from the server during a call. Use `ask` from `kibo_fwk.mcp`, which
  works on both versions of the protocol.
- **`ImportError` when importing a protocol**: the extra is missing (`[agui]`,
  `[a2a]`, `[mcp]`); the message includes the exact command.
