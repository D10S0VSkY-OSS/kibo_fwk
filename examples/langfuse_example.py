import os

"""Example: KiboFwkRestApp with Langfuse observability.

Traces every invocation to Langfuse with user/session attribution.
The agent works normally even if Langfuse is not configured — the
helpers return empty configs and no-ops.

Required env vars for Langfuse:
    LANGFUSE_PUBLIC_KEY=pk-lf-...
    LANGFUSE_SECRET_KEY=sk-lf-...
    LANGFUSE_HOST=https://cloud.langfuse.com   (or your self-hosted URL)

Run:
    OPENAI_API_KEY=sk-... uv run python examples/langfuse_example.py

Test:
    curl -X POST http://127.0.0.1:8080/invoke \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -H "X-Session-Id: demo-session-1" \
        -d '{"input": {"prompt": "What is the capital of France?"}}'
"""

from langchain_openai import ChatOpenAI
from langgraph.graph import START, MessagesState, StateGraph

from kibo_fwk import KiboFwkRestApp, HttpServerParams, build_langfuse_runtime

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))

llm = ChatOpenAI(model="gpt-4o-mini")

graph_builder = StateGraph(MessagesState)


def chatbot(state: MessagesState):
    return {"messages": [llm.invoke(state["messages"])]}


graph_builder.add_node("chatbot", chatbot)
graph_builder.add_edge(START, "chatbot")
graph = graph_builder.compile()


@app.entrypoint
async def invoke(payload, context):
    prompt = payload.get("prompt", "")

    # Build Langfuse config from request context — no-op if unconfigured.
    lf_config, lf_close = build_langfuse_runtime(
        user_id=context.client_id,
        session_id=context.session_id,
    )

    try:
        result = await graph.ainvoke(
            {"messages": [{"role": "user", "content": prompt}]},
            config={**lf_config},
        )
    finally:
        lf_close()

    return {"response": result["messages"][-1].content}


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8080")))
