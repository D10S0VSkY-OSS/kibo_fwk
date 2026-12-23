"""Skills, prompts, resources, events, progress, logs and elicitation over real HTTP.

Every test talks to a uvicorn server on localhost through ``KiboFwkMcpClient``
with an API key: the in-memory transport would pass what HTTP breaks.
"""

from __future__ import annotations

import asyncio
import socket
import threading
from collections.abc import Iterator
from typing import Any

import pytest

pytest.importorskip("fastmcp_events")

import uvicorn
from pydantic import BaseModel
from starlette.middleware import Middleware

from kibo_fwk import KiboFwkMcp, KiboFwkMcpClient
from kibo_fwk.mcp import Context, InputRequired, Skill, ask
from kibo_fwk.shared.middleware import ApiKeyMiddleware

API_KEYS = {"sk-test": "tests"}
ACCEPTED = next(iter(API_KEYS))
REFUSED = ACCEPTED[::-1]


class Channel(BaseModel):
    channel: str


class ReleasePublished(BaseModel):
    """A version was published."""

    version: str
    channel: str


def _release_desk(**events_options: Any) -> KiboFwkMcp:
    app = KiboFwkMcp(name="Release desk")
    app.enable_events(**events_options)
    app.add_skill(
        name="release-notes",
        description="Write release notes from the merged changes.",
        instructions="# Release notes\n\nGroup the changes by theme.\n",
        files={"template.md": "## Highlights\n"},
    )
    app.event("release.published")(ReleasePublished)

    @app.prompt()
    def announce(version: str) -> str:
        return f"Announce version {version}."

    @app.resource("release://checklist")
    def checklist() -> str:
        return "1. Tests pass"

    @app.tool()
    async def publish(version: str, ctx: Context) -> str | InputRequired:
        answer = await ask(ctx, f"Which channel gets {version}?", Channel)
        if isinstance(answer, InputRequired):
            return answer
        if answer.action != "accept":
            return f"{version} not published: {answer.action}"
        await ctx.info(f"{version}: push the tag")
        await ctx.report_progress(1, 1, "push the tag")
        await app.emit(ReleasePublished(version=version, channel=answer.data.channel))
        return f"{version} published to {answer.data.channel}"

    return app


def _serve(app: KiboFwkMcp, **http_options: Any) -> Iterator[str]:
    """Run ``app`` on a free localhost port, with the API key middleware of ``run()``."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    asgi = app.http_app(
        path="/mcp",
        middleware=[Middleware(ApiKeyMiddleware, api_keys=API_KEYS)],
        **http_options,
    )
    server = uvicorn.Server(uvicorn.Config(asgi, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("the test MCP server did not start")
        threading.Event().wait(0.02)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def url() -> Iterator[str]:
    yield from _serve(_release_desk())


@pytest.fixture
def stateless_url() -> Iterator[str]:
    # A stateless host keeps no stream open: no push, and a short poll interval.
    desk = _release_desk(push=False, poll_interval_ms=200)
    yield from _serve(desk, stateless_http=True, json_response=True)


class Recorder:
    """The three client handlers; answers the question with ``answer``."""

    def __init__(self, answer: str | None = "stable") -> None:
        self.answer = answer
        self.questions: list[str] = []
        self.logs: list[str] = []
        self.progress: list[tuple[float, float | None, str | None]] = []

    async def elicit(self, message: str, response_type: Any, params: Any, context: Any) -> Any:
        from fastmcp.client.elicitation import ElicitResult

        self.questions.append(message)
        if self.answer is None:
            return ElicitResult(action="decline")
        return response_type(channel=self.answer)

    async def log(self, message: Any) -> None:
        self.logs.append(message.data["msg"])

    async def on_progress(self, progress: float, total: float | None, message: str | None) -> None:
        self.progress.append((progress, total, message))

    def client(self, url: str, **kwargs: Any) -> KiboFwkMcpClient:
        return KiboFwkMcpClient(
            url,
            api_key=ACCEPTED,
            elicitation_handler=self.elicit,
            log_handler=self.log,
            progress_handler=self.on_progress,
            **kwargs,
        )


async def _first_event(client: KiboFwkMcpClient, **kwargs: Any) -> Any:
    async for event in client.subscribe_events("release.published", **kwargs):
        return event


async def test_a_client_reads_prompts_resources_and_skills(url: str) -> None:
    async with Recorder().client(url) as client:
        prompt = await client.get_prompt("announce", {"version": "1.4.0"})
        assert [p.name for p in await client.list_prompts()] == ["announce"]
        assert prompt.messages[0].content.text == "Announce version 1.4.0."
        assert "release://checklist" in {str(r.uri) for r in await client.list_resources()}
        assert (await client.read_resource("release://checklist"))[0].text == "1. Tests pass"
        listed = await client.list_skills()
        skill = await client.read_skill(listed[0].uri)
    assert skill.name == "release-notes"
    assert sorted(skill.files) == ["SKILL.md", "template.md"]


async def test_a_tool_asks_logs_reports_progress_and_emits_an_event(url: str) -> None:
    recorder = Recorder()
    async with recorder.client(url) as client:
        assert [event.name for event in await client.list_events()] == ["release.published"]
        listener = asyncio.create_task(_first_event(client))
        await asyncio.sleep(0.3)
        result = await client.call_tool("publish", {"version": "1.4.0"})
        event = await asyncio.wait_for(listener, timeout=15)
    assert result.data == "1.4.0 published to stable"
    assert recorder.questions == ["Which channel gets 1.4.0?"]
    assert recorder.logs == ["1.4.0: push the tag"]
    assert recorder.progress == [(1.0, 1.0, "push the tag")]
    assert event.data == {"version": "1.4.0", "channel": "stable"}


async def test_a_declined_question_stops_the_tool(url: str) -> None:
    recorder = Recorder(answer=None)
    async with recorder.client(url) as client:
        result = await client.call_tool("publish", {"version": "1.4.0"})
    assert result.data == "1.4.0 not published: decline"
    assert recorder.logs == []


async def test_the_question_also_works_on_the_handshake_protocol(url: str) -> None:
    recorder = Recorder()
    async with recorder.client(url, mode="legacy") as client:
        result = await client.call_tool("publish", {"version": "1.4.0"})
    assert result.data == "1.4.0 published to stable"
    assert recorder.questions == ["Which channel gets 1.4.0?"]


async def test_events_are_polled_from_a_stateless_server(stateless_url: str) -> None:
    async with Recorder().client(stateless_url) as client:
        listener = asyncio.create_task(_first_event(client, min_poll_interval=0.1))
        await asyncio.sleep(0.5)
        await client.call_tool("publish", {"version": "2.0.0"})
        event = await asyncio.wait_for(listener, timeout=15)
    assert event.data == {"version": "2.0.0", "channel": "stable"}


async def test_a_wrong_api_key_is_refused(url: str) -> None:
    import httpx2

    async with httpx2.AsyncClient() as http:
        refused = await http.post(url, headers={"X-API-Key": REFUSED}, json={})
    assert refused.status_code == 403
    with pytest.raises(Exception, match="error response"):
        async with KiboFwkMcpClient(url, api_key=REFUSED) as client:
            await client.list_tools()


async def test_skills_are_served_from_a_directory(tmp_path: Any) -> None:
    folder = tmp_path / "deploy"
    folder.mkdir()
    (folder / "SKILL.md").write_text(
        "---\nname: deploy\ndescription: Deploy a service.\n---\n# Deploy\n"
    )
    app = KiboFwkMcp(name="Skills")
    app.add_skills_directory(tmp_path)
    app.add_skill(Skill(name="review", description="Review a change.", instructions="# Review"))
    for served in _serve(app):
        async with KiboFwkMcpClient(served, api_key=ACCEPTED) as client:
            names = {skill.frontmatter.name for skill in await client.list_skills()}
    assert names == {"deploy", "review"}


def test_events_are_enabled_once() -> None:
    app = KiboFwkMcp(name="Events")
    extension = app.enable_events(push=False)
    assert app.events is extension
    with pytest.raises(RuntimeError, match="already enabled"):
        app.enable_events()


def test_events_without_the_package_say_how_to_install_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(__import__("sys").modules, "fastmcp_events", None)
    with pytest.raises(ImportError, match=r"kibo_fwk\[mcp-events\]"):
        KiboFwkMcp(name="No events").enable_events()
    with pytest.raises(ImportError, match=r"kibo_fwk\[mcp-events\]"):
        KiboFwkMcpClient("http://localhost/mcp").subscribe_events("release.published")
