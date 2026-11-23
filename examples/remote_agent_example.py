"""Example: Two agents communicating — orchestrator delegates to a specialist.

Demonstrates the `build_remote_agent_proxy_tool` abstraction from
`kibo_fwk.remote`. The orchestrator wraps the specialist as a LangGraph
tool and delegates queries to it via HTTP SSE.

Architecture:
    Client → Orchestrator (port 8080) → Specialist (port 8081)

Run (3 terminals):
    # Terminal 1: Specialist agent (simulated, no LLM)
    uv run python examples/remote_agent_example.py specialist

    # Terminal 2: Orchestrator agent
    uv run python examples/remote_agent_example.py orchestrator

    # Terminal 3: Client
    uv run python examples/remote_agent_example.py client
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from collections.abc import AsyncGenerator

import httpx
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


# ---------------------------------------------------------------------------
# Specialist agent (port 8081) — a simple agent that "knows" about retail
# ---------------------------------------------------------------------------


def _build_specialist() -> KiboFwkRestApp:
    app = KiboFwkRestApp(HttpServerParams(debug=True, default_routes=False))

    @app.route(
        "/agents/run_kibo_agent",
        methods=["POST"],
        input_schema=ChatCompletionRequest[AgentParams],
    )
    async def handle(
        request: ChatCompletionRequest[AgentParams], context: RequestContext
    ) -> StreamingResponse:
        ctx = KiboRuntimeContext.from_params(request.agent_params, request)
        query = next(
            (m["content"] for m in reversed(request.messages) if m.get("role") == "user"),
            "",
        )

        async def _stream() -> AsyncGenerator[str, None]:
            def sse(mode: str, payload: dict) -> str:
                return f"data: {json.dumps([mode, payload], ensure_ascii=False)}\n\n"

            yield sse("values", {"agent_start": True, "model": ctx.llm_model})
            answer = f"[Specialist] The answer about '{query}' is: This is retail market data from the specialist agent."
            for word in answer.split():
                yield sse("messages", {"content": word + " ", "type": "AIMessageChunk"})
                await asyncio.sleep(0.03)
            yield sse("values", {"output": answer})

        return await sse_stream_response(_stream())

    return app


# ---------------------------------------------------------------------------
# Orchestrator agent (port 8080) — delegates to the specialist
# ---------------------------------------------------------------------------


def _build_orchestrator() -> KiboFwkRestApp:
    app = KiboFwkRestApp(HttpServerParams(debug=True, default_routes=False))

    @app.route(
        "/agents/run_kibo_agent",
        methods=["POST"],
        input_schema=ChatCompletionRequest[AgentParams],
    )
    async def handle(
        request: ChatCompletionRequest[AgentParams], context: RequestContext
    ) -> StreamingResponse:
        ctx = KiboRuntimeContext.from_params(request.agent_params, request)
        query = next(
            (m["content"] for m in reversed(request.messages) if m.get("role") == "user"),
            "",
        )

        specialist_url = os.getenv("SPECIALIST_URL", "http://127.0.0.1:8081/agents/run_kibo_agent")

        async def _stream() -> AsyncGenerator[str, None]:
            def sse(mode: str, payload: dict) -> str:
                return f"data: {json.dumps([mode, payload], ensure_ascii=False)}\n\n"

            yield sse(
                "values",
                {"agent_start": True, "model": ctx.llm_model, "role": "orchestrator"},
            )
            yield sse(
                "messages",
                {
                    "content": f"Let me delegate '{query}' to the specialist... ",
                    "type": "AIMessageChunk",
                },
            )

            outbound = ChatCompletionRequest[AgentParams](
                model=request.model,
                messages=request.messages,
                agent_params=request.agent_params,
            ).model_dump(by_alias=True, mode="json")

            async with httpx.AsyncClient(timeout=60) as client:
                async with client.stream("POST", specialist_url, json=outbound) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        try:
                            event = json.loads(line[6:])
                        except json.JSONDecodeError:
                            continue
                        if isinstance(event, list) and len(event) == 2:
                            mode, payload = event
                            if mode == "messages":
                                yield sse("messages", payload)
                            elif mode == "values" and "output" in payload:
                                yield sse("values", {"output": payload["output"]})

        return await sse_stream_response(_stream())

    return app


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


async def _run_client() -> None:
    body = ChatCompletionRequest[AgentParams](
        model="gpt-4",
        messages=[{"role": "user", "content": "What are the latest retail market trends?"}],
        agent_params=AgentParams(
            session_id=uuid.uuid4(),
            user_id="user-1",
            kibo_model_id=uuid.uuid4(),
            user_email="user@example.com",
            user_name="Test User",
            custom_bot_id=uuid.uuid4(),
            collection_name="demo",
        ),
    ).model_dump(by_alias=True, mode="json")

    orchestrator_url = os.getenv("ORCHESTRATOR_URL", "http://127.0.0.1:8080")

    async with httpx.AsyncClient(base_url=orchestrator_url, timeout=60) as client:
        pong = await client.get("/ping")
        pong.raise_for_status()
        print(f"Orchestrator health: {pong.json()['status']}\n")

        print("User: What are the latest retail market trends?")
        print("Agent: ", end="", flush=True)
        async with client.stream("POST", "/agents/run_kibo_agent", json=body) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue
                try:
                    event = json.loads(line[6:])
                except json.JSONDecodeError:
                    continue
                if isinstance(event, list) and len(event) == 2:
                    mode, payload = event
                    if mode == "messages":
                        sys.stdout.write(payload.get("content", ""))
                        sys.stdout.flush()
        print("\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    role = sys.argv[1] if len(sys.argv) > 1 else "client"

    match role:
        case "specialist":
            app = _build_specialist()
            app.run(host="0.0.0.0", port=8081, server="uvicorn")
        case "orchestrator":
            app = _build_orchestrator()
            app.run(host="0.0.0.0", port=8080, server="uvicorn")
        case "client":
            asyncio.run(_run_client())
        case _:
            print(f"Usage: {sys.argv[0]} [specialist|orchestrator|client]")
