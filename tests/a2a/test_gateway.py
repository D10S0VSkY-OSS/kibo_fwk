"""A2AGateway routes against the real SDK and its official client."""

from __future__ import annotations

import httpx
import pytest

pytest.importorskip("a2a")

from a2a.client import ClientConfig, ClientFactory
from a2a.types import (
    AgentCard,
    AgentInterface,
    ListTasksResponse,
    Message,
    Part,
    Role,
    SendMessageRequest,
    Task,
    TaskState,
    TaskStatusUpdateEvent,
)
from a2a.utils.errors import TaskNotFoundError
from fastapi import FastAPI

from kibo_fwk.a2a.gateway import a2a_routes

SEND = {"message": {"messageId": "m1", "role": "ROLE_USER", "parts": [{"text": "hi"}]}}


class Gateway:
    def __init__(self) -> None:
        self.tasks: dict[tuple[str, str], Task] = {}
        self.calls = 0

    async def send_message(self, call, request):
        self.calls += 1
        if request.message.parts[0].text == "boom":
            raise RuntimeError("secret detail")
        task = Task(id="t1", context_id=call.path_params["agent"])
        task.status.state = TaskState.TASK_STATE_COMPLETED
        self.tasks[(call.caller, "t1")] = task
        return task

    async def get_task(self, call, request):
        self.calls += 1
        return self.tasks.get((call.caller, request.id))

    async def list_tasks(self, call, request):
        mine = [t for (owner, _), t in self.tasks.items() if owner == call.caller]
        return ListTasksResponse(tasks=mine)

    async def cancel_task(self, call, request):
        return self.tasks.get((call.caller, request.id))

    async def extended_card(self, call):
        return AgentCard(name=f"card for {call.caller}")


class StreamingGateway(Gateway):
    async def stream_message(self, call, request):
        task = Task(id="t1", context_id="c1")
        task.status.state = TaskState.TASK_STATE_WORKING
        yield task
        if request.message.parts[0].text == "boom":
            raise RuntimeError("secret detail")
        done = TaskStatusUpdateEvent(task_id="t1", context_id="c1")
        done.status.state = TaskState.TASK_STATE_COMPLETED
        yield done

    async def subscribe_to_task(self, call, request):
        raise TaskNotFoundError()
        yield


async def by_token(request):
    return {"Bearer a": "a", "Bearer b": "b"}.get(request.headers.get("authorization", ""))


@pytest.fixture
def gateway():
    return Gateway()


@pytest.fixture
def client(gateway):
    app = FastAPI()
    app.router.routes.extend(a2a_routes(gateway, path="/a2a/{agent}", authenticate=by_token))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def rpc(client, method, params, token="a", version="1.0"):
    headers = {"authorization": f"Bearer {token}"} if token else {}
    if version:
        headers["A2A-Version"] = version
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    return await client.post("/a2a/9", json=body, headers=headers)


@pytest.mark.parametrize("token", [None, "unknown"])
@pytest.mark.parametrize("method", ["SendMessage", "GetTask", "ListTasks", "CancelTask"])
async def test_no_valid_token_never_reaches_the_gateway(client, gateway, method, token):
    response = await rpc(client, method, SEND, token=token)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert gateway.calls == 0


def test_it_is_not_built_without_an_authenticator(gateway):
    with pytest.raises(TypeError):
        a2a_routes(gateway, path="/a2a", authenticate=None)


async def test_send_get_list_and_cancel(client):
    sent = (await rpc(client, "SendMessage", SEND)).json()["result"]["task"]
    assert sent["id"] == "t1" and sent["contextId"] == "9"
    assert (await rpc(client, "GetTask", {"id": "t1"})).json()["result"]["id"] == "t1"
    assert len((await rpc(client, "ListTasks", {})).json()["result"]["tasks"]) == 1
    assert (await rpc(client, "CancelTask", {"id": "t1"})).json()["result"]["id"] == "t1"


@pytest.mark.parametrize("method", ["GetTask", "CancelTask"])
async def test_a_foreign_task_answers_as_a_missing_one(client, method):
    await rpc(client, "SendMessage", SEND)
    foreign = (await rpc(client, method, {"id": "t1"}, token="b")).json()
    missing = (await rpc(client, method, {"id": "nope"}, token="b")).json()
    assert foreign["error"]["code"] == -32001
    assert foreign["error"]["message"] == missing["error"]["message"]
    assert (await rpc(client, "ListTasks", {}, token="b")).json()["result"]["tasks"] == []


async def test_an_unexpected_error_hides_its_text(client):
    body = {"message": {**SEND["message"], "parts": [{"text": "boom"}]}}
    response = await rpc(client, "SendMessage", body)
    assert response.json()["error"]["code"] == -32603
    assert "secret detail" not in response.text


@pytest.mark.parametrize("version", [None, "0.3", "2.0"])
async def test_other_versions_are_refused(client, gateway, version):
    response = await rpc(client, "SendMessage", SEND, version=version)
    assert response.json()["error"]["code"] == -32009
    assert gateway.calls == 0


async def test_streaming_and_push_are_refused(client):
    stream = await rpc(client, "SendStreamingMessage", SEND)
    assert "-32004" in stream.text
    push = {"taskId": "t1", "url": "http://127.0.0.1/"}
    response = await rpc(client, "CreateTaskPushNotificationConfig", push)
    assert response.json()["error"]["code"] == -32003


def _streaming_client():
    app = FastAPI()
    routes = a2a_routes(StreamingGateway(), path="/a2a/{agent}", authenticate=by_token)
    app.router.routes.extend(routes)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_a_streaming_gateway_streams_its_events():
    async with _streaming_client() as client:
        stream = await rpc(client, "SendStreamingMessage", SEND)
    datas = [line for line in stream.text.splitlines() if line.startswith("data:")]
    assert len(datas) == 2
    assert "TASK_STATE_WORKING" in datas[0] and "TASK_STATE_COMPLETED" in datas[1]


async def test_a_stream_hides_unexpected_errors_and_unknown_tasks():
    boom = {"message": {**SEND["message"], "parts": [{"text": "boom"}]}}
    async with _streaming_client() as client:
        failed = await rpc(client, "SendStreamingMessage", boom)
        missing = await rpc(client, "SubscribeToTask", {"id": "nope"})
        anonymous = await rpc(client, "SubscribeToTask", {"id": "t1"}, token=None)
    assert "secret detail" not in failed.text and "-32603" in failed.text
    assert "-32001" in missing.text
    assert anonymous.status_code == 401


async def test_the_extended_card_needs_a_token(client):
    assert (await rpc(client, "GetExtendedAgentCard", {}, token=None)).status_code == 401
    card = (await rpc(client, "GetExtendedAgentCard", {})).json()["result"]
    assert card["name"] == "card for a"


async def test_the_official_client_completes_a_task(client):
    client.headers["authorization"] = "Bearer a"
    card = AgentCard(
        name="x",
        supported_interfaces=[
            AgentInterface(
                url="http://test/a2a/9", protocol_binding="JSONRPC", protocol_version="1.0"
            )
        ],
    )
    official = ClientFactory(ClientConfig(httpx_client=client, streaming=False)).create(card)
    message = Message(message_id="m2", role=Role.ROLE_USER, parts=[Part(text="hi")])
    events = [e async for e in official.send_message(SendMessageRequest(message=message))]
    assert events[-1].task.status.state == TaskState.TASK_STATE_COMPLETED
