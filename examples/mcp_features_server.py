"""Example: everything an MCP server offers besides tools.

Skills, prompts, resources, events, progress, logs and elicitation in one
server. Needs no model and no API key from a provider.

Run:
    uv run --extra mcp-events python examples/mcp_features_server.py

Then, in another terminal:
    uv run --extra mcp-events python examples/mcp_features_client.py
"""

import asyncio
import os

from pydantic import BaseModel

from kibo_fwk import KiboFwkMcp
from kibo_fwk.mcp import Context, InputRequired, ask

app = KiboFwkMcp(name="Release desk", api_keys={"sk-mcp-demo": "demo-client"})

# ── Skill: instructions an agent loads when it needs them ─────────────────────
app.add_skill(
    name="release-notes",
    description="Write release notes from the merged changes.",
    instructions="# Release notes\n\nGroup the changes by theme. Lead with what users notice.\n",
    files={"template.md": "## Highlights\n\n## Fixes\n"},
)


# ── Prompt and resource ───────────────────────────────────────────────────────
@app.prompt()
def announce(version: str, audience: str = "customers") -> str:
    """Draft the announcement of a release."""
    return f"Write a short announcement of version {version} for {audience}."


@app.resource("release://checklist")
def checklist() -> str:
    """The steps every release follows."""
    return "1. Tests pass\n2. Changelog written\n3. Tag pushed"


# ── Event: clients subscribe and hear about each release ──────────────────────
@app.event("release.published")
class ReleasePublished(BaseModel):
    """A version was published."""

    version: str
    channel: str


class Channel(BaseModel):
    channel: str


# ── Tool: reports progress, writes logs, asks the user and emits the event ────
@app.tool()
async def publish(version: str, ctx: Context) -> str | InputRequired:
    """Publish a version: asks for the channel, then runs the three steps."""
    answer = await ask(ctx, f"Which channel gets {version}?", Channel)
    if isinstance(answer, InputRequired):
        return answer  # the client answers and calls the tool again
    if answer.action != "accept":
        await ctx.warning(f"Release {version} was {answer.action}ed")
        return f"{version} not published"
    steps = ["run the tests", "write the changelog", "push the tag"]
    for done, step in enumerate(steps, start=1):
        await ctx.info(f"{version}: {step}")
        await asyncio.sleep(0.2)
        await ctx.report_progress(done, len(steps), step)
    channel = answer.data.channel
    await app.emit(ReleasePublished(version=version, channel=channel), event_id=version)
    return f"{version} published to {channel}"


if __name__ == "__main__":
    try:
        app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8790")))
    except KeyboardInterrupt:
        pass
