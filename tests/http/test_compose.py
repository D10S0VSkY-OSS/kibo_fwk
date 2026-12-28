"""Multi-protocol composition: KiboFwkRestApp.attach_agui/attach_a2a/attach_mcp.

A2A is checked at the mount level here and end to end in ``tests/a2a``.
"""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

pytest.importorskip("a2a", reason="extra a2a (a2a-sdk) no instalado")
pytest.importorskip("ag_ui", reason="extra agui (ag-ui-protocol) no instalado")
pytest.importorskip("fastmcp", reason="extra mcp (fastmcp) no instalado")

from kibo_fwk import HttpServerParams, KiboFwkRestApp
from kibo_fwk.a2a import A2AServerParams
from kibo_fwk.a2a.server import AgentExecutor, KiboFwkAgentA2A
from kibo_fwk.agui import AguiServerParams, KiboFwkAgui
from kibo_fwk.mcp import KiboFwkMcp

AGUI_BODY = {
    "threadId": "t",
    "runId": "r",
    "messages": [{"id": "1", "role": "user", "content": "hi"}],
    "tools": [],
    "context": [],
    "state": {},
    "forwardedProps": {},
}


def _agui() -> KiboFwkAgui:
    agui = KiboFwkAgui(AguiServerParams(name="AGUI"))

    @agui.agent
    async def run(ri, ctx):
        yield "hola"

    return agui


def test_attach_methods_are_chainable() -> None:
    app = KiboFwkRestApp(HttpServerParams())
    assert app.attach_agui(_agui()) is app  # returns self for chaining


def test_mode_label_reflects_attached_protocols() -> None:
    assert KiboFwkRestApp(HttpServerParams())._mode_label() == "Agent (REST)"
    assert KiboFwkRestApp(HttpServerParams(default_routes=False))._mode_label() == ("HTTP Agent")
    app = KiboFwkRestApp(HttpServerParams(default_routes=False))
    app.attach_agui(_agui(), path="/agui")
    assert app._mode_label() == "Agent (AG-UI)"


def test_attach_agui_serves_native_route() -> None:
    app = KiboFwkRestApp(HttpServerParams())

    @app.entrypoint
    async def invoke(payload, ctx):
        return {"echo": payload}

    app.attach_agui(_agui(), path="/agui")

    with TestClient(app) as client:
        assert client.post("/invoke", json={"input": {"x": 1}}).status_code == 200
        agui_resp = client.post("/agui", json=AGUI_BODY)
        assert agui_resp.status_code == 200
        assert "RUN_FINISHED" in agui_resp.text


def test_attach_a2a_mounts_under_path() -> None:
    app = KiboFwkRestApp(HttpServerParams())
    a2a = KiboFwkAgentA2A(A2AServerParams(name="A2A", description="d", skills=[]))

    @a2a.executor
    class _Exec(AgentExecutor):
        async def execute(self, context, event_queue): ...
        async def cancel(self, context, event_queue): ...

    assert app.attach_a2a(a2a, path="/a2a") is app
    assert any(getattr(r, "path", None) == "/a2a" for r in app.routes)


def test_attach_mcp_merges_lifespan_and_serves() -> None:
    app = KiboFwkRestApp(HttpServerParams())
    mcp = KiboFwkMcp(name="MCP")

    @mcp.tool()
    def add(a: int, b: int) -> int:
        return a + b

    app.attach_mcp(mcp, path="/mcp")

    # Entering the context runs the merged lifespan; if attach_mcp failed to
    # wire the MCP session-manager lifespan, the endpoint would report it.
    with TestClient(app) as client:
        resp = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
        assert resp.status_code != 404
        assert "not initialized" not in resp.text.lower()


def test_attach_mcp_after_start_is_an_error() -> None:
    app = KiboFwkRestApp(HttpServerParams())
    with TestClient(app):
        with pytest.raises(RuntimeError, match="before run"):
            app.attach_mcp(KiboFwkMcp(name="late"))
    app.attach_mcp(KiboFwkMcp(name="stopped"))  # the server is not running any more


def test_agui_events_are_not_buffered_by_a_proxy() -> None:
    app = KiboFwkRestApp(HttpServerParams()).attach_agui(_agui())
    with TestClient(app) as client:
        response = client.post("/agui", json=AGUI_BODY)
    assert response.headers["x-accel-buffering"] == "no"
    assert "no-cache" in response.headers["cache-control"]
