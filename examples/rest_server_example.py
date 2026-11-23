"""Example: Kibo agent server emulating a custom bot.

Demonstrates the production pattern used by kibo agent apps:
- POST /agents/run_kibo_agent — SSE streaming with ChatCompletionRequest[AgentParams]
- GET /ping — health check
- GET /health — health check (alias)

The agent simulates a custom bot that echoes back the user's query
with metadata from AgentParams and KiboRuntimeContext.

No LLM or external API needed — runs entirely in-process.

Run:
    uv run python examples/rest_server_example.py

Test with curl:
    curl -N -X POST http://127.0.0.1:8080/agents/run_kibo_agent \\
        -H "Content-Type: application/json" \\
        -d '{
            "model": "gpt-4",
            "messages": [{"role": "user", "content": "What is kibo_fwk?"}],
            "agentParams": {
                "sessionId": "550e8400-e29b-41d4-a716-446655440000",
                "userId": "user-1",
                "kiboModelId": "660e8400-e29b-41d4-a716-446655440000",
                "userEmail": "user@example.com",
                "userName": "Test User",
                "customBotId": "770e8400-e29b-41d4-a716-446655440000",
                "collectionName": "demo_collection"
            }
        }'
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncGenerator

from fastapi.responses import StreamingResponse

from kibo_fwk import (
    AgentParams,
    ChatCompletionRequest,
    HttpServerParams,
    RequestContext,
    KiboFwkRestApp,
    KiboRuntimeContext,
    sse_stream_response,
)

app = KiboFwkRestApp(HttpServerParams(debug=True, default_routes=False))


@app.route(
    "/agents/run_kibo_agent",
    methods=["POST"],
    input_schema=ChatCompletionRequest[AgentParams],
)
async def run_kibo_agent(
    request: ChatCompletionRequest[AgentParams],
    context: RequestContext,
) -> StreamingResponse:
    """SSE streaming endpoint emulating a custom bot agent."""
    ctx = KiboRuntimeContext.from_params(
        request.agent_params,
        request,
        llm_call_budget_limit=40,
        forward_cookies=context.request.cookies,
    )

    user_query = ""
    for msg in reversed(request.messages):
        if msg.get("role") == "user":
            user_query = msg.get("content", "")
            break

    return await sse_stream_response(
        _simulate_agent_stream(ctx, user_query),
    )


async def _simulate_agent_stream(
    ctx: KiboRuntimeContext,
    query: str,
) -> AsyncGenerator[str, None]:
    """Simulate a custom bot agent that streams token-by-token."""

    def _sse(mode: str, payload: dict) -> str:
        return f"data: {json.dumps([mode, payload], ensure_ascii=False)}\n\n"

    yield _sse(
        "values",
        {"agent_start": True, "model": ctx.llm_model, "session": ctx.session_id},
    )

    response = f"Hello {ctx.user_name}! You asked: '{query}'. I'm running as model {ctx.llm_model} on collection {ctx.collection_name}."

    words = response.split()
    for word in words:
        token = word + " "
        yield _sse("messages", {"content": token, "type": "AIMessageChunk"})
        await asyncio.sleep(0.05)

    yield _sse("values", {"output": response})


@app.route("/health", methods=["GET"])
async def health(payload: dict, context: RequestContext) -> dict:
    return {"status": "ok"}


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    app.run(host=host, port=port, server="uvicorn")
