"""Tests for the KiboFwkAgui AG-UI server."""

from __future__ import annotations

import re

import pytest
from starlette.testclient import TestClient

pytest.importorskip("ag_ui", reason="extra agui (ag-ui-protocol) no instalado")

from fastapi import FastAPI

from kibo_fwk.agui import (
    AguiServerParams,
    KiboFwkAgui,
    ToolCallChunkEvent,
    add_agui_route,
)

# Minimal valid RunAgentInput payload (camelCase, as CopilotKit sends it).
BODY = {
    "threadId": "t1",
    "runId": "r1",
    "messages": [{"id": "1", "role": "user", "content": "hi"}],
    "tools": [],
    "context": [],
    "state": {},
    "forwardedProps": {},
}


def _event_types(sse_text: str) -> list[str]:
    """Extract the ordered list of AG-UI event ``type`` values from an SSE body."""
    return [
        m.group(1)
        for block in sse_text.strip().split("\n\n")
        if (m := re.search(r'"type":"([A-Z_]+)"', block))
    ]


def _make(name: str = "Test", api_keys=None) -> KiboFwkAgui:
    return KiboFwkAgui(AguiServerParams(name=name, api_keys=api_keys))


def test_text_and_passthrough_event_sequence() -> None:
    app = _make()

    @app.agent
    async def run(run_input, context):
        yield "Hola"
        yield {"content": " mundo"}
        yield ToolCallChunkEvent(tool_call_id="c1", tool_call_name="search", delta="{}")

    client = TestClient(app.to_asgi())
    resp = client.post("/", json=BODY)

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert _event_types(resp.text) == [
        "RUN_STARTED",
        "TEXT_MESSAGE_START",
        "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_END",  # closed before the passthrough tool-call event
        "TOOL_CALL_CHUNK",
        "RUN_FINISHED",
    ]


def test_handler_without_context_param() -> None:
    app = _make()

    @app.agent
    async def run(run_input):  # no context param
        yield "ok"

    client = TestClient(app.to_asgi())
    resp = client.post("/", json=BODY)
    assert resp.status_code == 200
    assert "RUN_FINISHED" in _event_types(resp.text)


def test_handler_exception_emits_run_error() -> None:
    app = _make()

    @app.agent
    async def boom(run_input, context):
        yield "partial"
        raise RuntimeError("kaboom")

    client = TestClient(app.to_asgi())
    resp = client.post("/", json=BODY)

    types = _event_types(resp.text)
    assert types[-1] == "RUN_ERROR"
    assert "TEXT_MESSAGE_END" in types  # open text message is closed first
    assert "kaboom" in resp.text


def test_invalid_run_input_returns_422() -> None:
    app = _make()

    @app.agent
    async def run(run_input, context):
        yield "x"

    client = TestClient(app.to_asgi())
    resp = client.post("/", json={"threadId": "t1"})  # missing required fields
    # FastAPI validates the typed RunAgentInput body and returns its 422 shape.
    assert resp.status_code == 422
    assert "detail" in resp.json()


def test_missing_handler_returns_500() -> None:
    # Build the app manually to bypass _build_app's handler guard.
    app = KiboFwkAgui(AguiServerParams(name="NoHandler"))
    with pytest.raises(RuntimeError, match="No agent registered"):
        app.to_asgi()


def test_api_key_auth() -> None:
    app = _make(api_keys={"sk-ok": "web"})

    @app.agent
    async def run(run_input, context):
        yield "x"

    client = TestClient(app.to_asgi())
    assert client.post("/", json=BODY).status_code == 401
    assert client.post("/", json=BODY, headers={"x-api-key": "nope"}).status_code == 403
    assert client.post("/", json=BODY, headers={"x-api-key": "sk-ok"}).status_code == 200


def test_agent_rejects_non_async_generator() -> None:
    app = _make()
    with pytest.raises(ValueError, match="async generator"):

        @app.agent
        async def not_a_generator(run_input, context):  # no yield → coroutine
            return "nope"


def test_add_agui_route_native_fastapi() -> None:
    api = FastAPI()

    @api.get("/health")
    async def health():
        return {"status": "ok"}

    agui = KiboFwkAgui(AguiServerParams(name="Embedded"))

    @agui.agent
    async def run(run_input, context):
        yield "embedded-ok"

    add_agui_route(api, agui, path="/copilotkit")

    client = TestClient(api)
    assert client.get("/health").json() == {"status": "ok"}
    resp = client.post("/copilotkit", json=BODY)
    assert resp.status_code == 200
    assert "RUN_FINISHED" in _event_types(resp.text)
    # The AG-UI endpoint is a native route → present in the app's OpenAPI schema.
    assert "/copilotkit" in client.get("/openapi.json").json()["paths"]


def test_add_agui_route_requires_handler() -> None:
    api = FastAPI()
    agui = KiboFwkAgui(AguiServerParams(name="NoHandler"))
    with pytest.raises(RuntimeError, match="No agent registered"):
        add_agui_route(api, agui, path="/copilotkit")


def test_custom_path() -> None:
    app = KiboFwkAgui(AguiServerParams(name="Custom", path="/agui"))

    @app.agent
    async def run(run_input, context):
        yield "x"

    client = TestClient(app.to_asgi())
    assert client.post("/agui", json=BODY).status_code == 200
    assert client.post("/", json=BODY).status_code == 404
