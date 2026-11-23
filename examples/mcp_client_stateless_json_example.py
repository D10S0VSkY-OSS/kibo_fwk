"""Example: client for ``mcp_server_stateless_json_example.py``.

Connects with :class:`KiboFwkMcpClient`, lists the tools the server
advertises and exercises ``add`` and ``reverse``. The transport mode
(stateless + JSON response) is decided server-side; the client just
points at the endpoint URL — FastMCP's client handles the negotiation.

Steps::

    # Terminal 1 — start the server
    uv run python examples/mcp_server_stateless_json_example.py

    # Terminal 2 — run this client
    uv run python examples/mcp_client_stateless_json_example.py
"""

from __future__ import annotations

import asyncio

from kibo_fwk import KiboFwkMcpClient


async def main() -> None:
    async with KiboFwkMcpClient("http://localhost:8000/mcp") as client:
        tools = await client.list_tools()
        print("Available tools:")
        for tool in tools:
            print(f"  - {tool['name']}: {tool['description']}")

        result_add = await client.call_tool("add", {"a": 17, "b": 25})
        print(f"\nadd(17, 25) -> {result_add}")

        result_reverse = await client.call_tool("reverse", {"text": "kibo"})
        print(f'reverse("kibo") -> {result_reverse}')


if __name__ == "__main__":
    asyncio.run(main())
