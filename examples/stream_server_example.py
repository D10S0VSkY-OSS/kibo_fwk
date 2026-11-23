"""Example: Kibo agent with LangGraph + OpenAI streaming.

Same protocol as rest_server_example.py but with a real LLM backend
(requires OPENAI_API_KEY).

Endpoints:
    POST /agents/run_kibo_agent — SSE streaming
    GET  /ping                   — health check
    GET  /health                 — health check (alias)

Run:
    OPENAI_API_KEY=sk-... uv run python examples/stream_server_example.py

Test with curl:
    curl -N -X POST http://127.0.0.1:8080/agents/run_kibo_agent \\
        -H "Content-Type: application/json" \\
        -d '{
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "Tell me a short joke"}],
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

import json
import os
from collections.abc import AsyncGenerator

from fastapi.responses import StreamingResponse
from langchain_openai import ChatOpenAI
from langgraph.graph import START, MessagesState, StateGraph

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


def _build_graph():
    builder = StateGraph(MessagesState)

    def chatbot(state: MessagesState):
        llm = ChatOpenAI(model="gpt-4o-mini", streaming=True)
        return {"messages": [llm.invoke(state["messages"])]}

    builder.add_node("chatbot", chatbot)
    builder.add_edge(START, "chatbot")
    return builder.compile()


graph = _build_graph()


@app.route(
    "/agents/run_kibo_agent",
    methods=["POST"],
    input_schema=ChatCompletionRequest[AgentParams],
)
async def run_kibo_agent(
    request: ChatCompletionRequest[AgentParams],
    context: RequestContext,
) -> StreamingResponse:
    ctx = KiboRuntimeContext.from_params(
        request.agent_params,
        request,
        llm_call_budget_limit=40,
        forward_cookies=context.request.cookies,
    )

    return await sse_stream_response(_stream_langgraph(ctx, request.messages))


async def _stream_langgraph(
    ctx: KiboRuntimeContext,
    messages: list[dict],
) -> AsyncGenerator[str, None]:
    def _sse(mode: str, payload: dict) -> str:
        return f"data: {json.dumps([mode, payload], ensure_ascii=False)}\n\n"

    yield _sse("values", {"agent_start": True, "model": ctx.llm_model})

    async for event in graph.astream_events({"messages": messages}, version="v2"):
        kind = event.get("event")
        if kind == "on_chat_model_stream":
            content = event["data"]["chunk"].content
            if content:
                yield _sse("messages", {"content": content, "type": "AIMessageChunk"})

    yield _sse("values", {"done": True})


@app.route("/health", methods=["GET"])
async def health(payload: dict, context: RequestContext) -> dict:
    return {"status": "ok"}


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    app.run(host=host, port=port, server="uvicorn")
