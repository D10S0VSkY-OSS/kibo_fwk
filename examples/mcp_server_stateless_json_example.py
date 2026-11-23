"""Example: KiboFwkMcp in **stateless + JSON response** mode.

This is the simplest streamable-http shape — equivalent to how
``mcp_server_the Kibo chat platform`` runs:

* No ``mcp-session-id`` header is emitted; each POST is independent.
* The MCP response is a plain JSON-RPC body (``Content-Type: application/json``)
  instead of a chunked ``text/event-stream``.
* No long-lived ``GET /mcp`` subscription channel.

Trade-off: gives up server-push progress / notifications, gains horizontal
scaling without sticky sessions and trivial cacheability / loggability.

Run::

    uv run python examples/mcp_server_stateless_json_example.py

Then::

    curl -i -X POST http://127.0.0.1:8000/mcp \\
      -H 'Content-Type: application/json' \\
      -H 'Accept: application/json, text/event-stream' \\
      -d '{"jsonrpc":"2.0","method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"curl","version":"1"}},"id":1}'

The response is a single JSON body — no ``event: message\\ndata: ...`` framing.
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse

from kibo_fwk import KiboFwkMcp
from kibo_fwk.mcp.config import McpServerConfig

# Force stateless + JSON response. In a real deployment these usually come
# from env (``KIBO_MCP_STATELESS_HTTP=true`` / ``KIBO_MCP_JSON_RESPONSE=true``).
config = McpServerConfig(stateless_http=True, json_response=True)

app = KiboFwkMcp(name="stateless-json-example")


@app.tool()
def add(a: int, b: int) -> int:
    """Return the sum of two integers."""
    return a + b


@app.tool()
def reverse(text: str) -> str:
    """Reverse a string."""
    return text[::-1]


@app.custom_route("/health", methods=["GET"])
async def health(_request: Request) -> JSONResponse:
    """Liveness probe — bypasses the optional X-API-Key gate."""
    return JSONResponse({"status": "ok", "mode": "stateless+json"})


if __name__ == "__main__":
    try:
        app.run(config=config)
    except KeyboardInterrupt:
        pass
