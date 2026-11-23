"""Example: client for ``mcp_server_stateful_sse_example.py``.

Connects with :class:`KiboFwkMcpClient`, lists tools and exercises
``add`` plus the slow ``slow_count`` tool that demonstrates progress
streaming. The client transparently reads the chunked
``text/event-stream`` body and the ``mcp-session-id`` header the server
emits on initialize.

Steps::

    # Terminal 1 — start the server
    uv run python examples/mcp_server_stateful_sse_example.py

    # Terminal 2 — run this client
    uv run python examples/mcp_client_stateful_sse_example.py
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

        result_add = await client.call_tool("add", {"a": 2, "b": 3})
        print(f"\nadd(2, 3) -> {result_add}")

        print("\nCalling slow_count(5) — the server streams ticks as it runs:")
        result_slow = await client.call_tool("slow_count", {"n": 5})
        print(f"slow_count(5) -> {result_slow}")


if __name__ == "__main__":
    asyncio.run(main())
