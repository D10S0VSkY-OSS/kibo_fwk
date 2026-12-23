"""KiboFwkMcp takes its settings like the other servers do, and logs its tools."""

import pytest

pytest.importorskip("fastmcp")

from fastmcp import Client

from kibo_fwk import KiboFwkMcp, McpServerParams

PARAMS = McpServerParams(name="tools", api_keys={"key": "client"})


@pytest.mark.parametrize(
    "app",
    [KiboFwkMcp("tools"), KiboFwkMcp(name="tools"), KiboFwkMcp(PARAMS), KiboFwkMcp(params=PARAMS)],
    ids=["name", "name-keyword", "params", "params-keyword"],
)
async def test_every_constructor_form_answers_a_client(app: KiboFwkMcp) -> None:
    @app.tool()
    async def ask(question: str) -> str:
        return f"Answer to: {question}"

    async with Client(app._mcp) as client:
        assert client.server_info.name == "tools"
        assert (await client.call_tool("ask", {"question": "hi"})).data == "Answer to: hi"


def test_positional_params_keep_the_api_keys() -> None:
    assert KiboFwkMcp(PARAMS)._api_keys == {"key": "client"}


def test_params_twice_is_an_error() -> None:
    with pytest.raises(TypeError, match="once"):
        KiboFwkMcp(PARAMS, params=PARAMS)


def _logged_tools(app: KiboFwkMcp, monkeypatch: pytest.MonkeyPatch) -> str:
    lines: list[str] = []
    monkeypatch.setattr(app.logger, "info", lambda message, *args: lines.append(message % args))
    app._log_tools()
    return lines[0]


def test_startup_log_names_the_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    app = KiboFwkMcp("tools")
    assert _logged_tools(app, monkeypatch) == "Tools: (none)"
    app.tool()(_ask)
    assert _logged_tools(app, monkeypatch) == "Tools: _ask"
    monkeypatch.delattr(app._mcp._local_provider, "_components")
    assert _logged_tools(app, monkeypatch) == "Tools: (unknown)"


def _ask(question: str) -> str:
    return question


def test_mtls_reaches_uvicorn_through_fastmcp(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from kibo_fwk.shared.tls import MTLSConfig

    app, seen = KiboFwkMcp("tools"), {}
    monkeypatch.setattr(app._mcp, "run", lambda **kwargs: seen.update(kwargs))
    app.run(mtls=MTLSConfig(certs_dir=tmp_path), show_banner=False)
    assert set(seen["uvicorn_config"]) >= {"ssl_certfile", "ssl_keyfile", "ssl_ca_certs"}
    assert "ssl_certfile" not in seen
