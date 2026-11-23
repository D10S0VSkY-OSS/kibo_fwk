"""GatedFastMCP: open gates list the tool, closed and failing gates hide it."""

from __future__ import annotations

from kibo_fwk.mcp.gated import GatedFastMCP


async def _open() -> bool:
    return True


async def _closed() -> bool:
    return False


async def _broken() -> bool:
    raise RuntimeError("gate store down")


def _server() -> GatedFastMCP:
    server = GatedFastMCP(
        "test",
        gates={"open_tool": _open, "closed_tool": _closed, "broken_tool": _broken},
    )
    for name in ("open_tool", "closed_tool", "broken_tool", "plain_tool"):
        server.add_tool(lambda: "ok", name=name)
    return server


async def test_only_open_and_ungated_tools_are_listed() -> None:
    names = {tool.name for tool in await _server().list_tools()}
    assert names == {"open_tool", "plain_tool"}
