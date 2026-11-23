"""Client for custom_stream_example.py — SSE streaming from POST /generate/stream.

Start the server first:
    uv run python examples/custom_stream_example.py

Then run this client:
    uv run python examples/custom_stream_client.py

The response uses LangServe-style SSE events (event: data / event: end).
We parse them manually with httpx — or you can use KiboFwkRestClient._stream_sse
if you adapt it for a custom path.
"""

from __future__ import annotations

import asyncio
import json
import sys

import httpx

SERVER_URL = "http://127.0.0.1:8080"


async def stream_generate(prompt: str, delay_ms: int = 80) -> None:
    """Stream tokens from /generate/stream and print them as they arrive."""
    body = {"prompt": prompt, "delay_ms": delay_ms}

    async with httpx.AsyncClient(base_url=SERVER_URL, timeout=60) as client:
        async with client.stream("POST", "/generate/stream", json=body) as response:
            response.raise_for_status()

            current_event = "data"
            async for line in response.aiter_lines():
                if line.startswith("event: "):
                    current_event = line[7:].strip()
                    continue
                if not line.startswith("data: "):
                    continue

                raw = line[6:]
                try:
                    chunk = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                match current_event:
                    case "data":
                        token = chunk.get("token")
                        if token is not None:
                            sys.stdout.write(token)
                            sys.stdout.flush()
                        elif chunk.get("done"):
                            sys.stdout.write(f"\n[{chunk.get('total_tokens', '?')} tokens]\n")
                    case "end":
                        break
                    case "error":
                        sys.stderr.write(f"\n[error] {chunk}\n")
                        break


async def main() -> None:
    async with httpx.AsyncClient(base_url=SERVER_URL, timeout=10) as probe:
        pong = await probe.get("/ping")
        pong.raise_for_status()
        print(f"Server health: {pong.json()['status']}\n")

    prompts = [
        ("The quick brown fox jumps over the lazy dog", 60),
        ("kibo_fwk makes building AI agent APIs simple and fast", 40),
    ]

    for prompt, delay in prompts:
        print(f"Prompt: {prompt!r}")
        print("Stream: ", end="", flush=True)
        await stream_generate(prompt, delay_ms=delay)
        print()


if __name__ == "__main__":
    asyncio.run(main())
