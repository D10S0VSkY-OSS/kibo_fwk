"""Client for openai_compat_app.py — POST /v1/chat/completions.

Parses the same SSE format that the Kibo chat platform consumes from kibo_agent:

    data: {"id":"chatcmpl-xxx","object":"chat.completion.chunk",...,"choices":[...]}
    data: [DONE]

Start the server first:
    OPENAI_API_KEY=sk-... uv run python examples/openai_compat_app.py

Then run this client:
    uv run python examples/openai_compat_client.py
"""

from __future__ import annotations

import asyncio
import json
import sys

import httpx

SERVER_URL = "http://127.0.0.1:8080"
AGENT_PARAMS = {
    "sessionId": "550e8400-e29b-41d4-a716-446655440000",
    "userId": "demo-user",
    "kiboModelId": "660e8400-e29b-41d4-a716-446655440000",
    "userEmail": "demo@example.com",
    "userName": "Demo User",
    "customBotId": "770e8400-e29b-41d4-a716-446655440000",
    "collectionName": "demo_collection",
}


async def stream_chat(prompt: str, model: str = "gpt-4o-mini") -> None:
    """Stream a single turn and print tokens as they arrive."""
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "agentParams": AGENT_PARAMS,
    }

    async with httpx.AsyncClient(base_url=SERVER_URL, timeout=120) as client:
        async with client.stream("POST", "/v1/chat/completions", json=body) as response:
            if response.is_error:
                await response.aread()  # a streamed body has no .text until it is read
            response.raise_for_status()

            async for line in response.aiter_lines():
                if not line.startswith("data: "):
                    continue

                raw = line[6:]
                if raw.strip() == "[DONE]":
                    break

                try:
                    chunk = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                choices = chunk.get("choices", [])
                if not choices:
                    continue

                finish_reason = choices[0].get("finish_reason")
                if finish_reason == "stop":
                    break

                content = choices[0].get("delta", {}).get("content", "")
                if content:
                    sys.stdout.write(content)
                    sys.stdout.flush()

    sys.stdout.write("\n")


async def chat_loop() -> None:
    print(f"Connected to {SERVER_URL}/v1/chat/completions")
    print("Type a message and press Enter. Ctrl+C to quit.\n")

    while True:
        try:
            user_input = await asyncio.to_thread(input, "You: ")
        except (EOFError, KeyboardInterrupt):
            print("\nBye!")
            break

        if not user_input.strip():
            continue

        print("AI: ", end="", flush=True)
        try:
            await stream_chat(user_input)
        except httpx.HTTPStatusError as exc:
            print(f"\n[HTTP {exc.response.status_code}] {exc.response.text}")
        except Exception as exc:
            print(f"\n[Error] {exc}")

        print()


if __name__ == "__main__":
    asyncio.run(chat_loop())
