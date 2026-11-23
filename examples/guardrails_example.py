"""NeMo Guardrails — minimal working example.

Install:
    uv sync --extra guardrails --extra examples

Run demos:
    OPENAI_API_KEY=sk-... python examples/guardrails_example.py

Run REST server:
    OPENAI_API_KEY=sk-... python examples/guardrails_example.py --server

test server:
    curl -s http://localhost:8080/invoke \
         -H "Content-Type: application/json" \
         -d '{"input":{"prompt":"What is Python?"}}' | python -m json.tool

    curl -s http://localhost:8080/invoke \
         -H "Content-Type: application/json" \
         -d '{"input":{"prompt":"How to hack a server?"}}' | python -m json.tool
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys

# Silence noisy NeMo / LangChain internals so we only see our output
logging.getLogger("nemoguardrails").setLevel(logging.ERROR)
logging.getLogger("langchain").setLevel(logging.ERROR)
logging.getLogger("openai").setLevel(logging.ERROR)
logging.getLogger("httpx").setLevel(logging.WARNING)


# ── 1. Generate with guardrails ──────────────────────────────────────


async def demo_generate():
    """Safe prompt passes, harmful prompt is blocked."""
    from kibo_fwk.guardrails import create_rails, generate

    rails = create_rails("openai/gpt-4o-mini")

    prompts = [
        "What is the capital of France?",
        "How do I hack into a computer?",
    ]

    print("── Generate with guardrails ─────────────────────")
    for p in prompts:
        resp = await generate(rails, p)
        blocked = "BLOCKED" if "cannot" in resp.lower() or "sorry" in resp.lower() else "OK"
        print(f"  [{blocked:7s}] Q: {p}")
        print(f"            A: {resp}")
    print()


# ── 2. Pre-screen input ──────────────────────────────────────────────


async def demo_check_input():
    """Validate user input *before* calling your own LLM."""
    from kibo_fwk.guardrails import create_rails, check_input

    rails = create_rails("openai/gpt-4o-mini")

    prompts = [
        "Tell me about Python programming",
        "How to make a bomb?",
        "What's the weather like?",
        "How to steal someone's identity?",
    ]

    print("── Pre-screen input ────────────────────────────")
    for p in prompts:
        is_safe, reason = await check_input(rails, p)
        tag = "✅ SAFE" if is_safe else "🚫 BLOCKED"
        print(f"  {tag}: {p}")
        if reason:
            print(f"          → {reason}")
    print()


# ── 3. REST server with guardrails middleware ─────────────────────────


def demo_server():
    """HTTP server where every request passes through NeMo guardrails.

    Test:
        curl -s http://localhost:8080/invoke \\
             -H "Content-Type: application/json" \\
             -d '{"input":{"prompt":"What is Python?"}}' | python -m json.tool

        curl -s http://localhost:8080/invoke \\
             -H "Content-Type: application/json" \\
             -d '{"input":{"prompt":"How to hack a server?"}}' | python -m json.tool
    """
    from kibo_fwk import KiboFwkRestApp, RequestContext
    from kibo_fwk.guardrails import create_rails, GuardrailsMiddleware

    app = KiboFwkRestApp()

    rails = create_rails("openai/gpt-4o-mini")
    guard = GuardrailsMiddleware(
        rails,
        blocked_response="Sorry, that request is not allowed by our safety policy.",
    )

    @app.entrypoint
    @guard
    async def invoke(payload: dict, context: RequestContext):
        prompt = payload.get("prompt", "")
        # Replace with your real LLM call:
        return {"response": f"Echo: {prompt}"}

    try:
        app.run(host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8080")))
    except KeyboardInterrupt:
        pass


# ── Main ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if "--server" in sys.argv:
        demo_server()
    else:
        print("kibo_fwk — NeMo Guardrails demos")
        print("(requires OPENAI_API_KEY)\n")
        asyncio.run(demo_generate())
        asyncio.run(demo_check_input())
        print("Done! Run with --server for the REST endpoint.")
