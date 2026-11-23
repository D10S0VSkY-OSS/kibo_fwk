"""Client for custom_route_example.py — POST /analyze.

Start the server first:
    uv run python examples/custom_route_example.py

Then run this client:
    uv run python examples/custom_route_client.py

The /analyze endpoint uses a plain JSON request/response (no LangServe envelope),
so we use httpx directly.
"""

from __future__ import annotations

import asyncio

import httpx

SERVER_URL = "http://127.0.0.1:8080"

SAMPLES = [
    {"text": "Hello world from kibo_fwk!", "language": "en"},
    {
        "text": "El zorro marrón rápido salta sobre el perro perezoso. ¡Hola mundo!",
        "language": "es",
    },
    {
        "text": "One sentence. Two sentences. Three sentences make a paragraph.",
        "language": "en",
    },
]


async def main() -> None:
    async with httpx.AsyncClient(base_url=SERVER_URL, timeout=30) as client:
        # Health check
        pong = await client.get("/ping")
        pong.raise_for_status()
        print(f"Server health: {pong.json()['status']}\n")

        for sample in SAMPLES:
            response = await client.post("/analyze", json=sample)
            response.raise_for_status()
            result = response.json()
            print(f"Input:    {sample['text']!r}")
            print(f"Language: {result['language']}")
            print(
                f"Words:    {result['word_count']}  Chars: {result['char_count']}  Sentences: {result['sentence_count']}"
            )
            print(f"Preview:  {result['preview']!r}")
            print()


if __name__ == "__main__":
    asyncio.run(main())
