"""Example: add an AG-UI endpoint to an existing FastAPI service.

`KiboFwkAgui` builds its endpoint with **FastAPI** (same engine as
`KiboFwkRestApp`), so `add_agui_route` registers it as a **first-class route**
on your app — it shares the app's `/docs`, middleware and lifespan. No separate
process or sub-application. A CopilotKit frontend points its `CopilotRuntime` +
`HttpAgent` at `http://localhost:8000/copilotkit`.

(If you instead need the agui app isolated — its own middleware / lifecycle, or
a plain Starlette parent — use `mount_agui`, which nests it as a sub-app.)

Run:
    OPENAI_API_KEY=sk-... uv run python examples/agui_fastapi_route_example.py
    # AG-UI endpoint: POST http://localhost:8000/copilotkit  (also in /docs)
"""

from fastapi import FastAPI
from langchain_openai import ChatOpenAI

from kibo_fwk.agui import (
    AguiServerParams,
    RunAgentInput,
    KiboFwkAgui,
    add_agui_route,
)

llm = ChatOpenAI(model="gpt-4o-mini")

api = FastAPI(title="My service + AG-UI")


@api.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


agui = KiboFwkAgui(AguiServerParams(name="Embedded AG-UI Agent"))


@agui.agent
async def run(run_input: RunAgentInput, context):
    user_text = next((m.content for m in reversed(run_input.messages) if m.role == "user"), "")
    async for chunk in llm.astream(user_text or "Hello"):
        if isinstance(chunk.content, str) and chunk.content:
            yield chunk.content


# Register the AG-UI endpoint as a native FastAPI route alongside /health.
add_agui_route(api, agui, path="/copilotkit")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(api, host="127.0.0.1", port=8000)
