# CopilotKit UI for a kibo_fwk AG-UI agent

A minimal **Next.js + CopilotKit** frontend that talks to a `kibo_fwk` agent
exposed over the **AG-UI protocol**.

```
┌────────────────────┐   AG-UI (CopilotRuntime + HttpAgent)   ┌──────────────────────┐
│  CopilotKit (React)│ ─────────────────────────────────────▶ │ Next.js runtime route │
│  <CopilotChat>     │                                         │ /api/copilotkit       │
└────────────────────┘                                         └──────────┬───────────┘
                                                                           │ AG-UI SSE
                                                                           ▼
                                                          ┌─────────────────────────────┐
                                                          │ kibo_fwk KiboFwkAgui (Py)  │
                                                          │ examples/agui_server_example │
                                                          └─────────────────────────────┘
```

The backend emits **native AG-UI events** (`ag-ui-protocol`). No CopilotKit
*Python* package is involved — CopilotKit consumes the endpoint through its Node
`CopilotRuntime` + `HttpAgent`.

## Run

### 1. Start the AG-UI backend (Python)

From the `kibo_fwk/` package root:

```bash
uv sync --extra agui --extra uvicorn --extra examples
OPENAI_API_KEY=sk-... uv run python examples/agui_server_example.py
# AG-UI endpoint now on http://localhost:8000/  (api key: sk-agui-xyz)
```

### 2. Start the CopilotKit frontend (Node)

From this directory (`examples/copilotkit_ui/`):

```bash
npm install        # or: bun install
cp .env.example .env.local   # then pick your backend in .env.local
npm run dev        # or: bun run dev
# open http://localhost:3000
```

Backend config lives in `.env.local` (gitignored). Both backend examples share
the same demo API key (`sk-agui-xyz`) and differ only in the AG-UI path:

| Backend | `AGUI_ENDPOINT` | `AGUI_API_KEY` |
|---|---|---|
| `examples/agui_server_example.py` (standalone) | `http://localhost:8000/` | `sk-agui-xyz` |
| `examples/multiprotocol_agent` (AG-UI + A2A + MCP) | `http://localhost:8000/agui` | `sk-agui-xyz` |

(If `AGUI_ENDPOINT` / `AGUI_API_KEY` are unset, `route.ts` falls back to the
standalone defaults: `http://localhost:8000/` and `sk-agui-xyz`.)

Type a question in the chat: the answer **streams** in (backend
`TEXT_MESSAGE_*` events) and the right-hand panel shows the **shared state**
synced from the backend `StateSnapshotEvent` (an AG-UI passthrough event).

## Files

| File | Role |
|---|---|
| `app/api/copilotkit/route.ts` | `CopilotRuntime` (v1) + `HttpAgent` → AG-UI backend |
| `app/api/copilotkit/threads/route.ts` | Conversation-history stub — returns an empty list (no persistence) to silence the `GET /threads` 404 |
| `app/page.tsx` | `<CopilotKit>` + `<CopilotChat>` + shared-state panel |
| `app/layout.tsx` | Root layout |

## Notes

- Package versions in `package.json` were current at authoring time. If
  `npm install` complains, bump them: `npm install @copilotkit/react-core@latest @copilotkit/react-ui@latest @copilotkit/runtime@latest @ag-ui/client@latest`.
- The agent name (`kibo_agent`) must match between `route.ts` (`agents` key)
  and `page.tsx` (`<CopilotKit agent=...>` / `useCoAgent({ name })`).
- To embed the AG-UI endpoint inside an existing FastAPI service instead of a
  standalone process, see `examples/agui_fastapi_route_example.py`
  (`add_agui_route`) and point `AGUI_ENDPOINT` at `.../copilotkit`.
