"""Example: Interactive chat client for the streaming agent server.

Connects to stream_server_example.py (with real LLM) and prints tokens
as they arrive via SSE.

First start the server:
    OPENAI_API_KEY=sk-... uv run python examples/stream_server_example.py

Then run this client:
    uv run python examples/stream_client_example.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid

import httpx

SERVER_URL = "http://localhost:8080"

AGENT_PARAMS = {
    "sessionId": str(uuid.uuid4()),
    "userId": "user-1",
    "kiboModelId": str(uuid.uuid4()),
    "userEmail": "user@example.com",
    "userName": "Test User",
    "customBotId": str(uuid.uuid4()),
    "collectionName": "demo_collection",
}


async def chat_turn(client: httpx.AsyncClient, user_message: str) -> None:
    body = {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": user_message}],
        "agentParams": AGENT_PARAMS,
    }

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
            if mode == "messages" and "content" in payload:
                sys.stdout.write(payload["content"])
                sys.stdout.flush()
            elif mode == "values" and "error" in payload:
                sys.stderr.write(f"\n[ERROR] {payload['error']}\n")


async def main() -> None:
    async with httpx.AsyncClient(base_url=SERVER_URL, timeout=120) as client:
        pong = await client.get("/ping")
        pong.raise_for_status()
        sys.stdout.write(f"Connected to {SERVER_URL} ({pong.json()['status']})\n\n")

        while True:
            try:
                user_input = await asyncio.to_thread(input, "You: ")
            except (EOFError, KeyboardInterrupt):
                sys.stdout.write("\nBye!\n")
                break

            if not user_input.strip():
                continue

            sys.stdout.write("Agent: ")
            sys.stdout.flush()
            await chat_turn(client, user_input)
            sys.stdout.write("\n\n")


if __name__ == "__main__":
    asyncio.run(main())
