"""Example: KiboFwkMcpClient consuming the mcp_server_example.py server.

First start the server:
    OPENAI_API_KEY=sk-... uv run python examples/mcp_server_example.py

Then run this client:
    uv run python examples/mcp_client_example.py
"""

import asyncio

from kibo_fwk import KiboFwkMcpClient


async def main():
    # api_key goes in X-API-Key by default. To call a Kibo ecosystem MCP server
    # (e.g. mcp_server_the Kibo chat platform), send it in X-Kibo-Api-Key instead:
    #   KiboFwkMcpClient(url, api_key="sk-...", api_key_header="X-Kibo-Api-Key")
    async with KiboFwkMcpClient("http://localhost:8000/mcp", api_key="sk-mcp-abc") as client:
        tools = await client.list_tools()
        print(f"Available tools: {tools}")

        result = await client.call_tool("ask", {"question": "What is the capital of France?"})
        print(f"Result: {result}")


if __name__ == "__main__":
    asyncio.run(main())
