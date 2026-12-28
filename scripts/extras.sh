#!/usr/bin/env bash
# Importa cada extra instalado solo, como lo recibe quien hace `uv add "kibo-fwk[extra]"`.
# Con todos los extras a la vez no se ve si a uno le falta una dependencia.
set -euo pipefail
cd "$(dirname "$0")/.."

check() {
  uv run --isolated --locked --no-dev --extra "$1" python -W ignore -c "$2"
  echo "extra $1: ok"
}

check uvicorn "import uvicorn, kibo_fwk.shared.asgi; from kibo_fwk import KiboFwkRestApp; KiboFwkRestApp()"
check hypercorn "import kibo_fwk.shared.hypercorn_log"
check a2a "import kibo_fwk.a2a.client, kibo_fwk.a2a.gateway; from kibo_fwk.a2a import KiboFwkAgentA2A"
check mcp "from kibo_fwk import KiboFwkMcp, KiboFwkMcpClient; KiboFwkMcp(name='x')"
check mcp-events "from kibo_fwk import KiboFwkMcp; KiboFwkMcp(name='x').events"
check mcp-sdk "from kibo_fwk.mcp.gated import GatedFastMCP; GatedFastMCP('x', gates={})"
check agui "from kibo_fwk.agui.server import KiboFwkAgui; KiboFwkAgui()"
check langfuse "import kibo_fwk.observability, kibo_fwk.prompts"
check instructor "from kibo_fwk.instructor import *"
check cache "from kibo_fwk.cache import create_cache; create_cache()"
check memory "import kibo_fwk.memory.long"
