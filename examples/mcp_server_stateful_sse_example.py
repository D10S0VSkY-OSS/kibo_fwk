"""Example: KiboFwkMcp in **stateful + SSE chunked** mode (FastMCP defaults).

This is the richer streamable-http shape:

* Each ``POST /mcp`` initiate gets an ``mcp-session-id`` header; the client
  reuses it on subsequent calls (and may open a ``GET /mcp`` channel to
  receive server-push notifications / progress events).
* Responses use ``Content-Type: text/event-stream`` with chunked transfer
  encoding. The server can emit multiple events per request — useful for
  progress reporting on long-running tools.

Trade-off: full MCP capabilities (subscriptions, sampling, progress) but the
deployment needs sticky sessions (or a shared session store) to scale
horizontally; the client needs an SSE parser.

Run::

    uv run python examples/mcp_server_stateful_sse_example.py

Then initialize::

    curl -i -X POST http://127.0.0.1:8000/mcp \\
      -H 'Content-Type: application/json' \\
      -H 'Accept: application/json, text/event-stream' \\
      -d '{"jsonrpc":"2.0","method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"curl","version":"1"}},"id":1}'

The response is a ``text/event-stream`` chunked body and carries a
``mcp-session-id`` header you must echo on subsequent calls.
"""

from __future__ import annotations

import asyncio

from starlette.requests import Request
from starlette.responses import JSONResponse

from kibo_fwk import KiboFwkMcp
from kibo_fwk.mcp.config import McpServerConfig

# Explicit stateful + SSE chunked. These are FastMCP's defaults — declared
# here so the example is self-documenting; omit ``config=`` to get the same.
config = McpServerConfig(stateless_http=False, json_response=False)

app = KiboFwkMcp(name="stateful-sse-example")


@app.tool()
async def slow_count(n: int) -> str:
    """Count to ``n`` slowly — exercises progress streaming."""
    for i in range(1, n + 1):
        await asyncio.sleep(0.1)
        app.logger.info("tick %d/%d", i, n)
    return f"counted to {n}"


@app.tool()
def add(a: int, b: int) -> int:
    """Return the sum of two integers."""
    return a + b


@app.custom_route("/health", methods=["GET"])
async def health(_request: Request) -> JSONResponse:
    """Liveness probe — bypasses the optional X-API-Key gate."""
    return JSONResponse({"status": "ok", "mode": "stateful+sse"})


if __name__ == "__main__":
    try:
        app.run(config=config)
    except KeyboardInterrupt:
        pass
