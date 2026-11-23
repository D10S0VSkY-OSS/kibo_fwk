"""Custom streaming route example — POST /generate/stream with typed DTOs.

Demonstrates how to register a streaming custom endpoint that returns an async
generator. The framework wraps it automatically in LangServe-style SSE events
(event: data / event: end).

No LLM or external API needed — simulates word-by-word token streaming.

Run:
    uv run python examples/custom_stream_example.py

Test with curl (SSE stream):
    curl -N -s -X POST http://127.0.0.1:8080/generate/stream \\
         -H "Content-Type: application/json" \\
         -d '{"prompt": "The quick brown fox", "delay_ms": 80}'

    # Validation error
    curl -s -X POST http://127.0.0.1:8080/generate/stream \\
         -H "Content-Type: application/json" \\
         -d '{}' | python -m json.tool

Or use the companion client:
    uv run python examples/custom_stream_client.py
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, AsyncIterator

from pydantic import BaseModel, Field

from kibo_fwk import KiboFwkRestApp

# -----------------------------------------------------------------------------
# DTOs
# -----------------------------------------------------------------------------


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, description="Text to stream back word by word")
    delay_ms: int = Field(100, ge=0, le=2000, description="Delay between tokens in ms")


class TokenEvent(BaseModel):
    token: str
    index: int


# -----------------------------------------------------------------------------
# App
# -----------------------------------------------------------------------------

app = KiboFwkRestApp()


@app.route("/generate/stream", input_schema=GenerateRequest)
async def generate_stream(payload: GenerateRequest, context: Any) -> AsyncIterator[dict]:
    """Stream the prompt back word by word, with a configurable delay per token."""
    words = payload.prompt.split()
    delay = payload.delay_ms / 1000

    async def _tokens():
        for i, word in enumerate(words):
            token = word if i == 0 else f" {word}"
            yield TokenEvent(token=token, index=i).model_dump()
            if delay > 0:
                await asyncio.sleep(delay)
        yield {"done": True, "total_tokens": len(words)}

    return _tokens()


if __name__ == "__main__":
    app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8080")),
    )
