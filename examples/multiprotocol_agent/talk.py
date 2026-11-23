"""Driver: send a message to Agent B, which relays it to Agent A over A2A.

Run (with Agent A on :8000 and Agent B on :8001 already up):
    uv run python -m examples.multiprotocol_agent.talk "hola, ¿quién eres?"
"""

from __future__ import annotations

import asyncio
import sys

from kibo_fwk.a2a import KiboFwkA2AClient

AGENT_B_URL = "http://localhost:8001"
API_KEY = "sk-agui-xyz"


async def main() -> None:
    question = " ".join(sys.argv[1:]) or "hola, ¿quién eres?"
    async with KiboFwkA2AClient(AGENT_B_URL, api_key=API_KEY) as agent_b:
        reply = await agent_b.send(question)
    print(reply)


if __name__ == "__main__":
    asyncio.run(main())
