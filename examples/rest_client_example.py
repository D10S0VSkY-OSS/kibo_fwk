"""Example: Client consuming the Kibo agent SSE stream.

Two approaches demonstrated:
1. **Typed (Python agent-to-agent)**: builds the request with shared schemas
   via ChatCompletionRequest[AgentParams].model_dump(by_alias=True)
2. **Raw (emulating chatbot/external)**: builds the JSON dict by hand, as
   a Next.js or non-Python client would.

First start the server:
    uv run python examples/rest_server_example.py

Then run this client:
    uv run python examples/rest_client_example.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid

import httpx

from kibo_fwk.schemas import AgentParams, ChatCompletionRequest

SERVER_URL = "http://127.0.0.1:8080"


def _build_typed_body(user_message: str) -> dict:
    """Build a request body using the shared schemas (agent-to-agent pattern)."""
    request = ChatCompletionRequest[AgentParams](
        model="gpt-4",
        messages=[{"role": "user", "content": user_message}],
        agent_params=AgentParams(
            session_id=uuid.uuid4(),
            user_id="user-1",
            kibo_model_id=uuid.uuid4(),
            user_email="user@example.com",
            user_name="Test User",
            custom_bot_id=uuid.uuid4(),
            collection_name="demo_collection",
        ),
    )
    return request.model_dump(by_alias=True, mode="json")


def _build_raw_body(user_message: str) -> dict:
    """Build a request body by hand (chatbot / external client pattern)."""
    return {
        "model": "gpt-4",
        "messages": [{"role": "user", "content": user_message}],
        "agentParams": {
            "sessionId": str(uuid.uuid4()),
            "userId": "user-1",
            "kiboModelId": str(uuid.uuid4()),
            "userEmail": "user@example.com",
            "userName": "Test User",
            "customBotId": str(uuid.uuid4()),
            "collectionName": "demo_collection",
        },
    }


async def send_chat(client: httpx.AsyncClient, body: dict) -> None:
    """Send a ChatCompletionRequest and consume the SSE stream."""
    async with client.stream("POST", "/agents/run_kibo_agent", json=body) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line.startswith("data: "):
                continue
            try:
                event = json.loads(line[6:])
            except json.JSONDecodeError:
                continue

            if not isinstance(event, list) or len(event) != 2:
                continue

            mode, payload = event
            match mode:
                case "messages":
                    sys.stdout.write(payload.get("content", ""))
                    sys.stdout.flush()
                case "values":
                    if "error" in payload:
                        sys.stderr.write(f"\n[ERROR] {payload['error']}\n")
                    elif "agent_start" in payload:
                        sys.stdout.write(f"[model={payload.get('model')}] ")


async def main() -> None:
    async with httpx.AsyncClient(base_url=SERVER_URL, timeout=60) as client:
        pong = await client.get("/ping")
        pong.raise_for_status()
        print(f"Server health: {pong.json()['status']}\n")

        print("── Typed request (shared schemas) ──")
        print("User: What is kibo_fwk?")
        print("Agent: ", end="", flush=True)
        await send_chat(client, _build_typed_body("What is kibo_fwk?"))
        print("\n")

        print("── Raw request (chatbot / external) ──")
        print("User: Tell me about custom bots")
        print("Agent: ", end="", flush=True)
        await send_chat(client, _build_raw_body("Tell me about custom bots"))
        print("\n")


if __name__ == "__main__":
    asyncio.run(main())
