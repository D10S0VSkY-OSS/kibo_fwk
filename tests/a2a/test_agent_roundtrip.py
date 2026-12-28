"""KiboFwkAgentA2A and KiboFwkA2AClient together, on the real SDK."""

from __future__ import annotations

import httpx
import pytest

pytest.importorskip("a2a")

from a2a.client import ClientConfig
from a2a.helpers import get_stream_response_text

from kibo_fwk.a2a import A2AServerParams, new_text_message
from kibo_fwk.a2a.client import KiboFwkA2AClient
from kibo_fwk.a2a.server import AgentExecutor, KiboFwkAgentA2A


def _agent(**params) -> KiboFwkAgentA2A:
    agent = KiboFwkAgentA2A(
        A2AServerParams(
            name="Echo",
            description="d",
            security=[{"key": []}],
            **params,
        )
    )
    agent.card_url._params_url = "http://test/"

    @agent.executor
    class _Echo(AgentExecutor):
        async def execute(self, context, event_queue):
            await event_queue.enqueue_event(new_text_message(f"echo {context.get_user_input()}"))

        async def cancel(self, context, event_queue): ...

    return agent


def _http(agent, **kwargs) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=agent), base_url="http://test", **kwargs
    )


@pytest.mark.parametrize("streaming", [False, True])
async def test_the_client_sends_and_streams(streaming):
    agent = _agent(streaming=streaming)
    async with _http(agent) as http:
        config = ClientConfig(httpx_client=http, streaming=streaming)
        async with KiboFwkA2AClient("http://test", client_config=config) as client:
            assert client.agent_card.name == "Echo"
            assert "echo hi" in str(await client.send("hi"))
            events = [e async for e in await client.send_stream("hi")]
            assert get_stream_response_text(events[-1]) == "echo hi"


async def test_the_api_key_is_enforced():
    async with _http(_agent(api_keys={"k": "app"})) as http:
        body = {"jsonrpc": "2.0", "id": 1, "method": "GetTask", "params": {"id": "x"}}
        assert (await http.post("/", json=body)).status_code in (401, 403)
