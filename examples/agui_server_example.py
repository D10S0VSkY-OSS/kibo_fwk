"""Example: KiboFwkAgui (AG-UI protocol) with LangGraph + OpenAI GPT-4o-mini.

Exposes a streaming chat agent over the open AG-UI protocol so a CopilotKit
frontend can connect (see ``examples/copilotkit_ui/``).

Demonstrates the two ways a handler can produce output:
  1. **Plain text deltas** — yielded ``str`` tokens are auto-translated into
     ``TEXT_MESSAGE_*`` events.
  2. **Passthrough events** — yielding an ``ag_ui.core`` event object emits it
     verbatim (here a ``StateSnapshotEvent`` to sync shared state with the UI).

Run:
    OPENAI_API_KEY=sk-... uv run python examples/agui_server_example.py

Then POST a RunAgentInput, or point a CopilotKit frontend at http://localhost:8000/
"""

from langchain_openai import ChatOpenAI

from kibo_fwk.agui import AguiServerParams, RunAgentInput, StateSnapshotEvent
from kibo_fwk.agui.server import KiboFwkAgui

llm = ChatOpenAI(model="gpt-4o-mini")

app = KiboFwkAgui(
    AguiServerParams(
        name="LangGraph AG-UI Chat Agent",
        description="Streaming chat agent over AG-UI, powered by GPT-4o-mini",
        api_keys={"sk-agui-xyz": "copilotkit-ui"},
    )
)


def _latest_user_text(run_input: RunAgentInput) -> str:
    """Return the content of the most recent user message."""
    for message in reversed(run_input.messages):
        if getattr(message, "role", None) == "user":
            return getattr(message, "content", "") or ""
    return ""


@app.agent
async def run(run_input: RunAgentInput, context):
    user_text = _latest_user_text(run_input)

    # 1. Stream the LLM answer as plain text deltas (auto-translated).
    answer = ""
    async for chunk in llm.astream(user_text):
        delta = chunk.content if isinstance(chunk.content, str) else ""
        if delta:
            answer += delta
            yield delta

    # 2. Passthrough: sync a shared-state snapshot the UI can render.
    yield StateSnapshotEvent(snapshot={"last_question": user_text, "answer": answer})


if __name__ == "__main__":
    try:
        app.run()
    except KeyboardInterrupt:
        pass
