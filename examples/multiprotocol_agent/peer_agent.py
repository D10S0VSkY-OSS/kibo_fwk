"""Agent B — an A2A peer of the multi-protocol agent (Agent A).

A and B are **symmetric A2A peers**: each has its own MCP client and can ask the
other over A2A (send a message starting with ``ask peer:``). Only the CopilotKit
UI talks to Agent A (over AG-UI); B is reachable only via A2A.

By default B answers using the public DeepWiki MCP server, so:

    UI ──AG-UI──▶ Agent A ──"ask peer: …" (A2A)──▶ Agent B ──MCP──▶ DeepWiki

Run (from the kibo_fwk/ package root):

    uv run python -m examples.multiprotocol_agent.main          # Agent A :8000
    uv run python -m examples.multiprotocol_agent.peer_agent    # Agent B :8001
    uv run python -m examples.multiprotocol_agent.talk "ask peer: hello"   # B → A

Requires: uv sync --extra a2a --extra mcp --extra hypercorn
"""

from __future__ import annotations

import os

# Advertise B's own address in its AgentCard regardless of how it is launched.
os.environ.setdefault("KIBO_A2A_RUN_URL", "http://localhost:8001")

from kibo_fwk.a2a import A2AServerParams
from kibo_fwk.a2a.server import AgentExecutor, AgentSkill, KiboFwkAgentA2A

from examples.multiprotocol_agent.agent import agent_stream, ask_peer, peer_request
from examples.multiprotocol_agent.mcp_repository import (
    InMemoryMcpRepository,
    McpServerSpec,
)
from examples.multiprotocol_agent.settings import Settings

settings = Settings()
API_KEY = settings.frontend_api_key

# Agent A's A2A endpoint (mounted under /a2a in main.py). B can ask A back.
PEER_A_URL = "http://localhost:8000/a2a"

# B's own MCP client repository (defaults to the public DeepWiki MCP).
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

app = KiboFwkAgentA2A(
    A2AServerParams(
        name="Knowledge Agent B",
        description=(
            "Answers questions about software repositories, libraries and their "
            "documentation using the DeepWiki MCP."
        ),
        api_keys={API_KEY: "peer-client"},
        # Advertise A2A streaming (message/stream) in the AgentCard, so A can
        # stream B's answer via send_stream.
        streaming=True,
        # The AgentCard advertises B's capability + I/O schema; Agent A reads
        # this card to decide when to consult B (see agent.stream_via_peer).
        skills=[
            AgentSkill(
                id="repo-docs",
                name="Repository docs Q&A",
                description=(
                    "Answer questions about a GitHub repository, library or its "
                    "documentation (e.g. 'what is owner/repo?'). Backed by DeepWiki."
                ),
                tags=["deepwiki", "repos", "docs", "mcp"],
                input_modes=["text/plain"],
                output_modes=["text/plain"],
            )
        ],
    )
)


@app.executor
class PeerExecutor(AgentExecutor):
    async def execute(self, context, event_queue):
        # Stream B's answer over A2A as incremental TaskStatusUpdate events.
        from a2a.helpers import new_task
        from a2a.server.tasks import TaskUpdater
        from a2a.types import Part, TaskState

        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        # A2A 1.0: the task must exist before its first status update.
        await event_queue.enqueue_event(
            new_task(context.task_id, context.context_id, TaskState.TASK_STATE_SUBMITTED)
        )
        await updater.start_work()

        async def emit(text: str) -> None:
            await updater.update_status(
                TaskState.TASK_STATE_WORKING,
                message=updater.new_agent_message([Part(text=text)]),
            )

        question = context.get_user_input()
        forwarded = peer_request(question)
        if forwarded is not None:
            # B asks A back ("ask peer:") — A2A request to A, then emit.
            await emit(await ask_peer(forwarded, peer_url=PEER_A_URL, api_key=API_KEY))
        else:
            async for delta in agent_stream(question, mcp_repo):
                await emit(delta)
        await updater.complete()

    async def cancel(self, context, event_queue): ...


if __name__ == "__main__":
    # hypercorn + auto-reload (reload resolves this module's `app` import string)
    app.run(port=8001, server="hypercorn", reload=True)
