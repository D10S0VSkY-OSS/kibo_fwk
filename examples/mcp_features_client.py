"""Example: a client that uses every feature of examples/mcp_features_server.py.

Run the server first, then pass its demo key (``sk-mcp-demo``) in the environment:
    KIBO_MCP_CLIENT_API_KEY=sk-mcp-demo uv run --extra mcp-events \
        python examples/mcp_features_client.py
"""

import asyncio

from kibo_fwk import KiboFwkMcpClient

URL = "http://127.0.0.1:8790/mcp"


async def choose_channel(message, response_type, params, context):
    """Answer the server's question; a real client would show a form to the user."""
    print(f"  question   {message}  ->  stable")
    return response_type(channel="stable")


async def show_log(message):
    print(f"  log        [{message.level}] {message.data['msg']}")


async def show_progress(progress, total, message):
    print(f"  progress   {progress:.0f}/{total:.0f}  {message}")


async def first_event(client: KiboFwkMcpClient, name: str):
    async for event in client.subscribe_events(name):
        return event


async def main() -> None:
    async with KiboFwkMcpClient(
        URL,  # the API key comes from KIBO_MCP_CLIENT_API_KEY
        elicitation_handler=choose_channel,
        log_handler=show_log,
        progress_handler=show_progress,
    ) as client:
        print("tools     ", [tool["name"] for tool in await client.list_tools()])

        prompt = await client.get_prompt("announce", {"version": "1.4.0"})
        print("prompt    ", prompt.messages[0].content.text)

        checklist = await client.read_resource("release://checklist")
        print("resource  ", checklist[0].text.replace("\n", " | "))

        listed = (await client.list_skills())[0]
        skill = await client.read_skill(listed.uri)
        print("skill     ", skill.name, "-", skill.description, sorted(skill.files))

        print("events    ", [event.name for event in await client.list_events()])
        listener = asyncio.create_task(first_event(client, "release.published"))
        await asyncio.sleep(0.5)  # let the subscription open before the event happens

        print("call       publish(version='1.4.0')")
        result = await client.call_tool("publish", {"version": "1.4.0"})
        print("result    ", result.data)

        event = await asyncio.wait_for(listener, timeout=15)
        print("event     ", event.name, event.data)


if __name__ == "__main__":
    asyncio.run(main())
