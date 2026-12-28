"""OpenAI-compatible streaming endpoint — wire-compatible with kibo_agent.

Uses the same SSE format that kibo_agent emits and the Kibo chat platform consumes:

    data: {"id":"chatcmpl-xxx","object":"chat.completion.chunk","created":...,"model":"...","choices":[{"index":0,"delta":{"role":"assistant","content":"Hola"},"finish_reason":null}]}

    data: {"id":"chatcmpl-xxx","object":"chat.completion.chunk","created":...,"model":"...","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}

    data: [DONE]

How to run:
    OPENAI_API_KEY=sk-... uv run python examples/openai_compat_app.py

Test with curl (streaming):
    curl -N -s \\
      -H "Content-Type: application/json" \\
      -X POST http://127.0.0.1:8080/v1/chat/completions \\
      -d '{
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": "Hola desde curl"}],
        "agentParams": {
          "sessionId": "550e8400-e29b-41d4-a716-446655440000",
          "userId": "123",
          "kiboModelId": "660e8400-e29b-41d4-a716-446655440000",
          "userEmail": "user@example.com",
          "userName": "User",
          "customBotId": "770e8400-e29b-41d4-a716-446655440000",
          "collectionName": "demo_collection"
        }
      }'

Or use the companion client:
    OPENAI_API_KEY=sk-... uv run python examples/openai_compat_client.py
"""

from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any

from fastapi.responses import StreamingResponse

from kibo_fwk import (
    AgentParams,
    ChatCompletionRequest,
    HttpServerParams,
    KiboFwkRestApp,
)
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------


def _to_text(content: Any) -> str:
    if not content:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, bytes):
        return content.decode("utf-8", errors="ignore")
    if isinstance(content, list):
        parts = [
            str(p.get("text", "")) if isinstance(p, dict) and p.get("type") == "text" else str(p)
            for p in content
        ]
        return "".join(parts)
    if isinstance(content, dict):
        return str(content.get("text") or content.get("content") or "")
    return str(content)


def _to_langchain(messages: list[dict[str, Any]]) -> list[Any]:
    role_map = {"system": SystemMessage, "user": HumanMessage, "assistant": AIMessage}
    return [
        role_map[m["role"]](content=_to_text(m.get("content")))
        for m in messages
        if m.get("role") in role_map
    ]


def _sse_chunk(chunk_id: str, created: int, model: str, content: str) -> bytes:
    """Token delta — same structure as kibo_agent's format_text_chunk."""
    data = {
        "id": chunk_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [
            {
                "index": 0,
                "delta": {"role": "assistant", "content": content},
                "finish_reason": None,
            }
        ],
    }
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")


def _sse_finish(chunk_id: str, created: int, model: str) -> bytes:
    """Final chunk with finish_reason — same as kibo_agent's format_completion_chunk."""
    data = {
        "id": chunk_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
    }
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")


# -----------------------------------------------------------------------------
# App
# -----------------------------------------------------------------------------

app = KiboFwkRestApp(HttpServerParams(default_routes=False))


@app.route("/v1/chat/completions", input_schema=ChatCompletionRequest[AgentParams])
async def openai_chat_handler(
    payload: ChatCompletionRequest[AgentParams], context: Any
) -> StreamingResponse:
    """Stream OpenAI-compatible chunks in the same format as kibo_agent."""
    llm = ChatOpenAI(model=payload.model, temperature=0, streaming=True)
    lc_messages = _to_langchain(payload.messages)

    chunk_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    created = int(time.time())
    model = payload.model

    async def _stream():
        try:
            async for chunk in llm.astream(lc_messages):
                content = _to_text(getattr(chunk, "content", None))
                if content:
                    yield _sse_chunk(chunk_id, created, model, content)

            yield _sse_finish(chunk_id, created, model)
            yield b"data: [DONE]\n\n"

        except Exception as exc:
            error = json.dumps({"error": {"message": str(exc), "type": "server_error"}})
            yield f"data: {error}\n\n".encode("utf-8")

    return StreamingResponse(_stream(), media_type="text/event-stream")


if __name__ == "__main__":
    app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8080")),
    )
