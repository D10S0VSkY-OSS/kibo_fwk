"""Agent A — the UI-facing agent in the flow: UI → AG-UI → A → B → MCP.

Agent A exposes only **AG-UI** (where the CopilotKit UI connects) and **A2A**
(it is a peer of Agent B). A answers normal messages **directly**; its LLM
decides — via a tool — when a message is about a software repo/docs and
**consults Agent B over A2A** (B answers using the public DeepWiki MCP). A and B
are peers, so B can also ask A back (`ask peer:`), which A answers via its MCP.

Routing is the model's job: "hola" → A answers; "explica el repo X" → A consults
B. Without an LLM (demo mode) there is no router, so A just answers directly.

REST and MCP-server are intentionally NOT exposed here — that is framework
support (KiboFwkRestApp + attach_*) for other deployments, not part of this
flow. The host is still KiboFwkRestApp with `default_routes=False`, so only the
attached protocols (plus `/ping`) are served.

Note: A→B is A2A (request/response), so the UI receives B's answer as one block,
not token-by-token (A2A does not stream tokens).

Install + run:
    uv sync --extra agui --extra a2a --extra mcp --extra examples --extra hypercorn
    uv run python -m examples.multiprotocol_agent.main          # :8000
"""

from __future__ import annotations

import os

# A2A is mounted at /a2a; its AgentCard must advertise that path (trailing slash
# — Starlette mounts 307-redirect /a2a → /a2a/, which A2A clients won't follow).
os.environ.setdefault("KIBO_A2A_RUN_URL", "http://localhost:8000/a2a/")

from kibo_fwk import HttpServerParams, KiboFwkRestApp
from kibo_fwk.a2a import A2AServerParams
from kibo_fwk.a2a.server import AgentExecutor, AgentSkill, KiboFwkAgentA2A
from kibo_fwk.agui import AguiServerParams, RunAgentInput, KiboFwkAgui

from examples.multiprotocol_agent.agent import agent_stream, stream_llm, stream_peer
from examples.multiprotocol_agent.mcp_repository import (
    InMemoryMcpRepository,
    McpServerSpec,
)
from examples.multiprotocol_agent.settings import Settings

settings = Settings()
KEY = settings.frontend_api_key

# Agent B (peer_agent.py). A delegates UI traffic to B; B can ask A back.
PEER_B_URL = "http://localhost:8001"

# A's MCP client (DeepWiki) — used when B asks A over A2A.
mcp_repo = InMemoryMcpRepository()
if settings.mcp_url:
    mcp_repo.add(
        McpServerSpec(
            name=settings.mcp_name,
            url=settings.mcp_url,
            api_key=settings.mcp_api_key.get_secret_value() or None,
            bearer_token=settings.mcp_bearer_token.get_secret_value() or None,
            use_oauth=settings.mcp_use_oauth,
        )
    )

# Host: only the attached protocols (no REST routes), one API-key gate.
app = KiboFwkRestApp(HttpServerParams(api_keys={KEY: "frontend"}, default_routes=False, debug=True))


# AG-UI (CopilotKit): every UI message is delegated to Agent B over A2A.
agui = KiboFwkAgui(AguiServerParams(name="Agent A (UI gateway)"))


@agui.agent
async def run(run_input: RunAgentInput, context):
    user_text = next((m.content for m in reversed(run_input.messages) if m.role == "user"), "")
    # Demo routing: questions about Spain are delegated to Agent B (streamed back
    # verbatim); everything else (e.g. Argentina) is answered by Agent A itself.
    # (For LLM/AgentCard-driven routing instead, use agent.stream_via_peer.)
    low = user_text.lower()
    if "españa" in low or "espana" in low:
        yield "_🔎 Pregunta sobre España → consulto al Agente B…_\n\n"
        async for delta in stream_peer(user_text, peer_url=PEER_B_URL, api_key=KEY):
            yield delta
    else:
        async for delta in stream_llm(user_text):
            yield delta


# A2A: peer endpoint — answers via A's own MCP when Agent B asks A.
a2a = KiboFwkAgentA2A(
    A2AServerParams(
        name="Agent A",
        description="A2A peer of Agent B; answers via its MCP (DeepWiki).",
        api_keys={KEY: "peer-client"},
        streaming=True,  # advertise message/stream so B can stream from A
        skills=[
            AgentSkill(
                id="chat",
                name="Chat",
                description="Answer via MCP.",
                tags=["a2a", "mcp"],
            )
        ],
    )
)


@a2a.executor
class ChatExecutor(AgentExecutor):
    async def execute(self, context, event_queue):
        # Stream A's answer over A2A as incremental TaskStatusUpdate events.
        from a2a.helpers import new_task
        from a2a.server.tasks import TaskUpdater
        from a2a.types import Part, TaskState

        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        # A2A 1.0: the task must exist before its first status update.
        await event_queue.enqueue_event(
            new_task(context.task_id, context.context_id, TaskState.TASK_STATE_SUBMITTED)
        )
        await updater.start_work()
        async for delta in agent_stream(context.get_user_input(), mcp_repo):
            await updater.update_status(
                TaskState.TASK_STATE_WORKING,
                message=updater.new_agent_message([Part(text=delta)]),
            )
        await updater.complete()

    async def cancel(self, context, event_queue): ...


# Compose: only AG-UI + A2A on this server (no REST, no MCP-server).
app.attach_agui(agui, path="/agui")
app.attach_a2a(a2a, path="/a2a")


if __name__ == "__main__":
    # hypercorn + auto-reload for local dev (requires the hypercorn extra).
    app.run(host="127.0.0.1", port=8000, server="hypercorn", reload=True)
