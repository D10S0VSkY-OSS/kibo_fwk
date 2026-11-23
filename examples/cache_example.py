"""Example: KiboFwkRestApp with cache (memory and Redis).

Demonstrates three caching patterns:

1. **Manual cache**: Check/store in handler with ``cache.get``/``cache.set``.
2. **Decorator cache**: ``@cached(ttl=...)`` on a helper function.
3. **Redis swap**: Change one line to switch from memory to Redis.

Required env vars:
    OPENAI_API_KEY=sk-...

Run (in-memory cache, no Redis needed):
    OPENAI_API_KEY=sk-... uv run python examples/cache_example.py

Run (Redis cache — requires a running Redis):
    CACHE_BACKEND=redis REDIS_URL=redis://localhost:6379 \
    OPENAI_API_KEY=sk-... uv run python examples/cache_example.py

Test:
    # First call — hits the LLM (~1-2s)
    curl -X POST http://127.0.0.1:8080/invoke \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -d '{"input": {"prompt": "What is the capital of France?"}}'

    # Second call with same prompt — instant from cache
    curl -X POST http://127.0.0.1:8080/invoke \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -d '{"input": {"prompt": "What is the capital of France?"}}'

    # Decorator-cached function
    curl -X POST http://127.0.0.1:8080/invoke \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -d '{"input": {"prompt": "Summarize: Python is a programming language"}}'
"""

import hashlib
import os

from langchain_openai import ChatOpenAI
from langgraph.graph import START, MessagesState, StateGraph

from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.cache import cached, create_cache

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))

# -- Cache setup (swap backend via env var) --
CACHE_BACKEND = os.getenv("CACHE_BACKEND", "memory")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

cache = create_cache(
    backend=CACHE_BACKEND,
    url=REDIS_URL if CACHE_BACKEND == "redis" else None,
    ttl=300,  # 5 minutes default TTL
    namespace="example",
)

# -- LLM + Graph --
llm = ChatOpenAI(model="gpt-4o-mini")

graph_builder = StateGraph(MessagesState)


def chatbot(state: MessagesState):
    return {"messages": [llm.invoke(state["messages"])]}


graph_builder.add_node("chatbot", chatbot)
graph_builder.add_edge(START, "chatbot")
graph = graph_builder.compile()


# -- Pattern 2: Decorator cache on a helper function --
@cached(ttl=600)  # 10 minutes
async def llm_call(prompt: str) -> str:
    """Cached LLM call — same prompt returns cached result."""
    result = await graph.ainvoke({"messages": [{"role": "user", "content": prompt}]})
    return result["messages"][-1].content


def _cache_key(prompt: str) -> str:
    """Deterministic cache key from prompt."""
    return hashlib.sha256(prompt.encode()).hexdigest()[:16]


# -- Handler --
@app.entrypoint
async def invoke(payload, context):
    prompt = payload.get("prompt", "")
    key = _cache_key(prompt)

    # Pattern 1: Manual cache check
    hit = await cache.get(key)
    if hit is not None:
        return {
            "response": hit["response"],
            "from_cache": True,
            "cache_backend": CACHE_BACKEND,
        }

    # Call LLM
    response = await llm_call(prompt)

    # Store in cache
    await cache.set(key, {"response": response})

    return {
        "response": response,
        "from_cache": False,
        "cache_backend": CACHE_BACKEND,
    }


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8080")))
