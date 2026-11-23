import os

"""Example: KiboFwkRestApp with Short + Long memory.

Demonstrates how an agent can use both memory types:

- **ShortMemory**: Keeps recent conversation per session (in-memory).
  Used to build conversation context for the LLM.
- **LongMemory**: Stores persistent facts about the user via Mem0.
  Survives restarts and enables cross-session personalization.

Required env vars:
    OPENAI_API_KEY=sk-...   (for both the LLM and Mem0 embeddings)

Run:
    OPENAI_API_KEY=sk-... uv run python examples/memory_example.py

Test conversation flow:
    # 1. First message — no memory yet
    curl -X POST http://127.0.0.1:8080/invoke \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -H "X-Session-Id: session-1" \
        -d '{"input": {"prompt": "Hi, I am Alex and I love basketball"}}'

    # 2. Second message — short memory remembers the conversation
    curl -X POST http://127.0.0.1:8080/invoke \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -H "X-Session-Id: session-1" \
        -d '{"input": {"prompt": "What do you know about me?"}}'

    # 3. New session — short memory is empty, but long memory persists
    curl -X POST http://127.0.0.1:8080/invoke \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -H "X-Session-Id: session-2" \
        -d '{"input": {"prompt": "Do you remember anything about me?"}}'
"""

from langchain_openai import ChatOpenAI
from langgraph.graph import START, MessagesState, StateGraph

from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.memory import ShortMemory, LongMemory

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))

# -- Memory stores --
short_memory = ShortMemory(max_messages=50, ttl_seconds=3600)  # 1h TTL
long_memory = LongMemory()  # Mem0 defaults (OpenAI + Qdrant on-disk)

# -- LLM + Graph --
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
    user_id = context.client_id or "anonymous"
    session_id = context.session_id or context.request_id

    # 1. Retrieve short-term context (current conversation)
    conversation = short_memory.get(session_id)

    # 2. Retrieve long-term memories about this user
    long_memories = await long_memory.search(prompt, user_id=user_id, limit=5)
    memory_context = "\n".join(f"- {m['memory']}" for m in long_memories if "memory" in m)

    # 3. Build messages with both memory types
    system_parts = ["You are a helpful assistant."]
    if memory_context:
        system_parts.append(f"You know these facts about the user:\n{memory_context}")

    messages = [{"role": "system", "content": "\n\n".join(system_parts)}]
    messages.extend(conversation)
    messages.append({"role": "user", "content": prompt})

    # 4. Run the LLM
    result = await graph.ainvoke({"messages": messages})
    response = result["messages"][-1].content

    # 5. Save to short-term memory (conversation buffer)
    short_memory.add(session_id, {"role": "user", "content": prompt})
    short_memory.add(session_id, {"role": "assistant", "content": response})

    # 6. Save to long-term memory (Mem0 extracts facts automatically)
    await long_memory.add(
        [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": response},
        ],
        user_id=user_id,
    )

    return {
        "response": response,
        "short_memory_size": short_memory.size(session_id),
        "long_memories_used": len(long_memories),
    }


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8080")))
