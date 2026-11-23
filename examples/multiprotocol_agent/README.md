# Multi-agent example — UI → AG-UI → A → B → MCP

A usable starting template for the flow **UI → AG-UI → Agent A → (A2A) → Agent B
→ MCP**:

```
 CopilotKit UI ──AG-UI──▶ Agent A (:8000) ──A2A──▶ Agent B (:8001) ──MCP──▶ DeepWiki
                          AG-UI /agui              A2A + MCP client   (public, no auth)
                          A2A   /a2a   ◀───────────  (B can ask A back: "ask peer:")
```

- **Agent A** exposes only **AG-UI** (UI) and **A2A** (peer of B). It answers
  normal messages **directly**; its **LLM decides** (via a tool) when a question
  is about a software repo/docs and **consults Agent B** over A2A.
- **Agent B** is an **A2A peer** with an **MCP client**; it answers using the
  public **DeepWiki** MCP (`https://mcp.deepwiki.com/mcp`, no auth). B can also
  ask A back with the **`ask peer:`** prefix (`B → A`).
- One `ApiKeyMiddleware` guards A's endpoints (`/ping` exempt).

### Routing (who answers)

The example uses a **deterministic demo rule** in Agent A so the two paths are
obvious:

- `historia de España` (any message mentioning *España*) → A delegates to **Agent
  B**, which answers in **streaming**; A relays B's tokens verbatim to the front.
- `historia de Argentina` (anything else) → **Agent A** answers itself, in
  **streaming**.

Both stream token-by-token (MCP is left as-is — B only calls DeepWiki for repo
questions). With an LLM (`OPENAI_API_KEY`) you get real answers; demo mode emits
placeholder text.

> For **LLM-/AgentCard-driven routing** instead of the keyword rule, use
> `agent.stream_via_peer`: A binds a `consult_knowledge_agent` tool whose
> description is **derived from B's AgentCard** (`KiboFwkA2AClient.agent_card`),
> and the model decides when to consult B. That keeps the capability/schema in
> B's card (A2A's discovery contract), not hard-coded.

> **REST / MCP-server are deliberately NOT exposed here.** Exposing those is
> *framework* support (`KiboFwkRestApp` + `attach_agui`/`attach_a2a`/`attach_mcp`,
> see the framework README "Multi-protocolo") for other deployments — not part
> of this flow. A is a `KiboFwkRestApp(default_routes=False)`, so only the
> attached protocols (plus `/ping`) are served.
>
> **A2A modes:** the framework supports all three — (1) sync request/response
> (`message/send`), (2) **streaming** (`message/stream`, SSE `TaskStatusUpdate`/
> `TaskArtifactUpdate`) and (3) push notifications (webhooks) — via
> `A2AServerParams(streaming=True, push_notifications=True)`. **This example uses
> streaming**: both agents advertise `streaming` in their AgentCard, B emits its
> answer as incremental `TaskStatusUpdate` events (`TaskUpdater`), and A consumes
> them with `send_stream`. When A delegates, it shows a *"Consulting the
> knowledge agent…"* note and then **relays B's tokens verbatim** to the front
> (no second LLM round) — so the UI sees B's answer stream live.

## Files

| File | Role |
|---|---|
| `settings.py` | Typed secrets (`DEMO_AGENT_*`): endpoint API key + MCP server auth |
| `mcp_repository.py` | `McpServerSpec` + `McpRepositoryPort` (Protocol) + `InMemoryMcpRepository` |
| `agent.py` | `agent_stream` (MCP answer, LLM tool-calling or demo), `respond`, `ask_peer` |
| `main.py` | Agent A — AG-UI + A2A only; delegates UI traffic to B |
| `peer_agent.py` | Agent B — A2A peer + MCP client (DeepWiki) |
| `talk.py` | Driver: send a message to an agent over A2A |

## Run

```bash
# from the kibo_fwk/ package root (hypercorn enables auto-reload)
uv sync --extra agui --extra a2a --extra mcp --extra examples --extra hypercorn

# Optional — real LLM answers + tool-calling (otherwise: key-free demo mode):
export OPENAI_API_KEY=sk-...
# Optional — different MCP server (default: public DeepWiki):
export DEMO_AGENT_MCP_URL=https://my-mcp.example.com/mcp
export DEMO_AGENT_MCP_API_KEY=...   # or DEMO_AGENT_MCP_BEARER_TOKEN / _USE_OAUTH=true

uv run python -m examples.multiprotocol_agent.main          # terminal 1 — Agent A :8000
uv run python -m examples.multiprotocol_agent.peer_agent    # terminal 2 — Agent B :8001
```

Talk to Agent A over AG-UI (it forwards to B → DeepWiki):

```bash
curl -s -N localhost:8000/agui -H 'x-api-key: sk-agui-xyz' \
  -H 'content-type: application/json' \
  -d '{"threadId":"t","runId":"r","messages":[{"id":"1","role":"user","content":"hola"}],"tools":[],"context":[],"state":{},"forwardedProps":{}}'
```

Or point the CopilotKit frontend at `http://localhost:8000/agui` (set
`AGUI_ENDPOINT` / `AGUI_API_KEY` in `examples/copilotkit_ui/`, already wired).

### What to ask

```
cuéntame la historia de España      → Agent B answers (streamed back through A)
cuéntame la historia de Argentina   → Agent A answers directly (streamed)
```

Both stream token-by-token. (B still uses DeepWiki only for repo questions, e.g.
`¿qué es el repo modelcontextprotocol/servers?`, which trigger its MCP tools.)

`B → A` (the peer direction) via the CLI driver:

```bash
uv run python -m examples.multiprotocol_agent.talk "ask peer: ¿quién eres?"   # B → A → MCP
uv run python -m examples.multiprotocol_agent.talk "hola"                      # B → MCP
```

## Adding more MCP servers

`InMemoryMcpRepository` is the simple adapter behind `McpRepositoryPort`. Add
servers in `peer_agent.py` (B) — each picks its own auth:

```python
mcp_repo.add(McpServerSpec(name="github", url="https://gh-mcp/mcp", bearer_token="ghp_..."))
mcp_repo.add(McpServerSpec(name="internal", url="https://int-mcp/mcp", api_key="sk-..."))
mcp_repo.add(McpServerSpec(name="documents", url="https://docs-mcp/mcp", use_oauth=True))
```

Swap in a DB/Redis-backed implementation of `McpRepositoryPort` without changing
the agent — it only depends on the port.
