"""Example: KiboFwkRestApp running on Hypercorn instead of Uvicorn.

Same handler code — only the ``server="hypercorn"`` parameter changes.
Hypercorn supports HTTP/2 and HTTP/3 (QUIC) out of the box.

Install hypercorn:
    uv add hypercorn
    # or: uv add "kibo_fwk[hypercorn]" (or pip install)

Run:
    OPENAI_API_KEY=sk-... uv run python examples/rest_hypercorn_example.py

Test (identical to uvicorn-based examples):
    curl -X POST http://127.0.0.1:8080/invoke \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -d '{"input": {"prompt": "What is the capital of France?"}}'

    curl -N -X POST http://127.0.0.1:8080/stream \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -d '{"input": {"prompt": "Tell me a short joke"}}'

    curl http://127.0.0.1:8080/ping -H "X-API-Key: sk-frontend-abc"
"""

import os
from langchain_openai import ChatOpenAI
from langgraph.graph import START, MessagesState, StateGraph

from kibo_fwk import KiboFwkRestApp, HttpServerParams, LLMUsage

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))

llm = ChatOpenAI(model="gpt-4o-mini")

graph_builder = StateGraph(MessagesState)


def chatbot(state: MessagesState):
    return {"messages": [llm.invoke(state["messages"])]}


graph_builder.add_node("chatbot", chatbot)
graph_builder.add_edge(START, "chatbot")
graph = graph_builder.compile()


def _extract_llm_usage(ai_message) -> LLMUsage:
    """Extract LLM usage metadata from a LangChain AIMessage."""
    usage_meta = getattr(ai_message, "usage_metadata", None) or {}
    resp_meta = getattr(ai_message, "response_metadata", None) or {}
    return LLMUsage(
        model=resp_meta.get("model_name") or resp_meta.get("model"),
        provider="openai",
        input_tokens=usage_meta.get("input_tokens"),
        output_tokens=usage_meta.get("output_tokens"),
        total_tokens=usage_meta.get("total_tokens"),
    )


@app.entrypoint
async def invoke(payload, context):
    prompt = payload.get("prompt", "")
    result = await graph.ainvoke({"messages": [{"role": "user", "content": prompt}]})
    last_message = result["messages"][-1]

    usage = _extract_llm_usage(last_message)
    context._llm_usage = usage

    return {
        "response": last_message.content,
        "called_by": context.client_id,
        "llm_usage": usage.to_dict(),
    }


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    server = os.getenv("ASGI_SERVER", "hypercorn")
    # Default server is hypercorn here, override with ASGI_SERVER if needed
    try:
        app.run(host=host, port=port, server=server)
    except KeyboardInterrupt:
        pass
