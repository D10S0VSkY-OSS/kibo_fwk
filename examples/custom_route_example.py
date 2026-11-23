"""Custom route example — POST /analyze with typed Pydantic DTOs.

Demonstrates how to register a fully custom endpoint with a path and
request/response models of your own, without using @app.entrypoint or the
LangServe envelope.

No LLM or external API needed — runs entirely in-process.

Run:
    uv run python examples/custom_route_example.py

Test with curl:
    # Successful analysis
    curl -s -X POST http://127.0.0.1:8080/analyze \\
         -H "Content-Type: application/json" \\
         -d '{"text": "Hello world from kibo_fwk!", "language": "en"}' | python -m json.tool

    # Validation error (text is required)
    curl -s -X POST http://127.0.0.1:8080/analyze \\
         -H "Content-Type: application/json" \\
         -d '{}' | python -m json.tool

    # Health check still works
    curl -s http://127.0.0.1:8080/ping | python -m json.tool

Or use the companion client:
    uv run python examples/custom_route_client.py
"""

from __future__ import annotations

import os
from typing import Any

from pydantic import BaseModel, Field

from kibo_fwk import KiboFwkRestApp

# -----------------------------------------------------------------------------
# DTOs
# -----------------------------------------------------------------------------


class AnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=1, description="Text to analyze")
    language: str = Field("en", description="ISO-639-1 language code")


class AnalyzeResponse(BaseModel):
    word_count: int
    char_count: int
    sentence_count: int
    language: str
    preview: str = Field(..., description="First 60 chars of the text")


# -----------------------------------------------------------------------------
# App
# -----------------------------------------------------------------------------

app = KiboFwkRestApp()


@app.route("/analyze", input_schema=AnalyzeRequest, output_schema=AnalyzeResponse)
async def analyze(payload: AnalyzeRequest, context: Any) -> AnalyzeResponse:
    """Simple text analysis — word/char/sentence counts, no external calls."""
    text = payload.text
    words = text.split()
    sentences = [
        s.strip() for s in text.replace("!", ".").replace("?", ".").split(".") if s.strip()
    ]
    return AnalyzeResponse(
        word_count=len(words),
        char_count=len(text),
        sentence_count=len(sentences),
        language=payload.language,
        preview=text[:60],
    )


if __name__ == "__main__":
    app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8080")),
    )
