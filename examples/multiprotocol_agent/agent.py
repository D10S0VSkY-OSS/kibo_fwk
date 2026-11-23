"""Shared agent logic, reused by both the AG-UI and A2A endpoints.

``agent_stream`` discovers the tools exposed by the registered MCP servers and
streams a reply. With ``OPENAI_API_KEY`` set it streams a real GPT-4o-mini
answer; without it, it runs in a key-free **demo mode** so the example is
runnable out of the box.

A production agent would *bind* the discovered MCP tools to the LLM for
function-calling (and call them via ``repo.call(...)``); that loop is left as a
clearly-marked extension point to keep the example focused.
"""

from __future__ import annotations

import os
from typing import Any, AsyncIterator

from examples.multiprotocol_agent.mcp_repository import McpRepositoryPort
from langchain_openai import ChatOpenAI


def _get_llm() -> Any | None:
    """Return a ChatOpenAI instance, or None when no API key is configured."""
    if not os.getenv("OPENAI_API_KEY"):
        return None
    # lazy: optional dep (kibo_fwk[examples]) + avoids import cost in demo mode

    return ChatOpenAI(model="gpt-4o-mini")


async def agent_stream(user_text: str, repo: McpRepositoryPort) -> AsyncIterator[str]:
    """Stream the agent's reply as plain-text deltas."""
    tools = await repo.list_all_tools() if repo.all() else []
    tool_note = (
        "Available MCP tools: " + ", ".join(f"{t['server']}.{t['name']}" for t in tools)
        if tools
        else "No MCP servers registered."
    )

    llm = _get_llm()
    if llm is None:
        # Demo mode (no OPENAI_API_KEY): echo + show discovered MCP tools.
        yield f"[demo] You said: {user_text!r}. {tool_note}"
        return

    if not tools:
        # No MCP servers — just stream the LLM answer.
        async for chunk in llm.astream([("user", user_text)]):
            if isinstance(chunk.content, str) and chunk.content:
                yield chunk.content
        return

    # Real MCP tool-calling: bind the discovered tools and let the LLM call them
    # (executed via repo.call), feeding results back until it answers.
    async for delta in _answer_with_tools(user_text, repo, llm, tools):
        yield delta


def _to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert MCP tool dicts to the OpenAI function schema for ``bind_tools``."""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description") or "",
                "parameters": t.get("inputSchema") or {"type": "object", "properties": {}},
            },
        }
        for t in tools
    ]


def _mcp_result_text(result: Any) -> str:
    """Extract text from a fastmcp CallToolResult."""
    data = getattr(result, "data", None)
    if isinstance(data, str):
        return data
    content = getattr(result, "content", None)
    if isinstance(content, list):
        texts = [getattr(c, "text", "") for c in content]
        joined = " ".join(t for t in texts if t)
        if joined:
            return joined
    return str(result)


async def _stream_tool_loop(
    user_text: str,
    llm: Any,
    tool_specs: list[dict[str, Any]],
    dispatch: Any,
    *,
    system: str,
) -> AsyncIterator[str]:
    """Generic streaming function-calling loop.

    The LLM (bound to *tool_specs*) decides each turn whether to **answer
    directly** (text is streamed) or **call a tool** (``dispatch(name, args)``
    is awaited and the result fed back). This is how the agent "knows" which
    path to take — the model routes, not hard-coded rules.
    """
    # lazy: optional dep (kibo_fwk[examples])
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

    bound = llm.bind_tools(tool_specs)
    messages: list[Any] = [SystemMessage(system), HumanMessage(user_text)]

    for _ in range(4):  # cap tool-call rounds
        gathered: Any = None
        async for chunk in bound.astream(messages):
            if isinstance(chunk.content, str) and chunk.content:
                yield chunk.content  # stream text deltas
            gathered = chunk if gathered is None else gathered + chunk
        if gathered is None:
            return
        messages.append(gathered)
        tool_calls = getattr(gathered, "tool_calls", None) or []
        if not tool_calls:
            return  # the streamed text above was the final answer
        for call in tool_calls:
            try:
                text = await dispatch(call["name"], call.get("args") or {})
            except Exception as exc:  # noqa: BLE001 — surface tool errors to the LLM
                text = f"tool error: {exc}"
            messages.append(ToolMessage(content=text, tool_call_id=call["id"]))


async def _answer_with_tools(
    user_text: str, repo: McpRepositoryPort, llm: Any, tools: list[dict[str, Any]]
) -> AsyncIterator[str]:
    """LLM ↔ MCP loop: the model calls MCP tools (via ``repo.call``) or answers."""
    name_to_server = {t["name"]: t["server"] for t in tools}

    async def dispatch(name: str, args: dict[str, Any]) -> str:
        result = await repo.call(name_to_server.get(name, ""), name, args)
        return _mcp_result_text(result)

    system = (
        "You are a helpful agent with MCP tools. Use them only when they help "
        "(e.g. questions about a software repo/docs → pass owner/name as "
        "repoName); otherwise just answer directly."
    )
    async for delta in _stream_tool_loop(
        user_text, llm, _to_openai_tools(tools), dispatch, system=system
    ):
        yield delta


def _consult_tool(description: str) -> dict[str, Any]:
    """Build the ``consult_knowledge_agent`` tool spec with *description*."""
    return {
        "type": "function",
        "function": {
            "name": "consult_knowledge_agent",
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {"question": {"type": "string"}},
                "required": ["question"],
            },
        },
    }


# Fallback used only when Agent B's AgentCard cannot be fetched (B not up yet).
_DEFAULT_CONSULT_DESC = (
    "Ask the knowledge agent about a software repository or its docs (DeepWiki). "
    "Use ONLY for repo/library/code questions; do NOT use for chit-chat."
)

# Cache the tool derived from B's AgentCard (per peer URL) once B is reachable.
_consult_tool_cache: dict[str, dict[str, Any]] = {}


def _describe_from_card(card: Any) -> str:
    """Build the consult-tool description from a peer's AgentCard skills."""
    parts: list[str] = []
    card_desc = getattr(card, "description", None)
    if card_desc:
        parts.append(str(card_desc))
    for skill in getattr(card, "skills", None) or []:
        name = getattr(skill, "name", "") or ""
        desc = getattr(skill, "description", "") or ""
        if name or desc:
            parts.append(f"{name}: {desc}".strip(": "))
    capability = " ".join(parts) or _DEFAULT_CONSULT_DESC
    return (
        f"Consult the knowledge agent over A2A. Its advertised capabilities: "
        f"{capability} Call it ONLY when the user's request matches those "
        f"capabilities; otherwise answer directly. Pass the full question."
    )


async def _get_consult_tool(peer_url: str, api_key: str) -> dict[str, Any]:
    """Return the consult tool, deriving its description from B's AgentCard.

    Reads the peer's AgentCard (the A2A discovery contract) so the routing
    schema lives in B's card, not hard-coded here. Falls back to a default if B
    is not reachable yet; caches once a real card is read.
    """
    cached = _consult_tool_cache.get(peer_url)
    if cached is not None:
        return cached
    try:
        # lazy: optional dep (kibo_fwk[a2a])
        from kibo_fwk.a2a import KiboFwkA2AClient

        async with KiboFwkA2AClient(peer_url, api_key=api_key) as peer:
            card = peer.agent_card
        if card is not None:
            tool = _consult_tool(_describe_from_card(card))
            _consult_tool_cache[peer_url] = tool
            return tool
    except Exception:  # noqa: BLE001 — B may not be up yet; use the fallback
        pass
    return _consult_tool(_DEFAULT_CONSULT_DESC)


async def stream_via_peer(user_text: str, *, peer_url: str, api_key: str) -> AsyncIterator[str]:
    """Agent A's brain: answer directly, or **hand off** to Agent B for repo Qs.

    A's LLM decides (via the ``consult_knowledge_agent`` tool, described from B's
    AgentCard). For chit-chat it answers directly (streamed). For a repo question
    it announces the delegation and then **streams Agent B's answer verbatim**
    (A2A ``send_stream`` → AG-UI) — no second A round, so the user sees B's tokens
    live. Without an LLM (demo mode) it just answers directly.
    """
    llm = _get_llm()
    if llm is None:
        yield (
            f"[demo] Agent A here — I answer directly. Ask about a GitHub repo "
            f"and I'll consult Agent B (DeepWiki). You said: {user_text!r}"
        )
        return

    # lazy: optional dep (kibo_fwk[examples])
    from langchain_core.messages import HumanMessage, SystemMessage

    tool = await _get_consult_tool(peer_url, api_key)
    bound = llm.bind_tools([tool])
    system = (
        "You are Agent A, a helpful conversational assistant. Answer normal "
        "questions yourself. Use consult_knowledge_agent only when the request "
        "matches the knowledge agent's advertised capabilities."
    )
    messages = [SystemMessage(system), HumanMessage(user_text)]

    gathered: Any = None
    async for chunk in bound.astream(messages):
        if isinstance(chunk.content, str) and chunk.content:
            yield chunk.content  # A's own text (chit-chat / pre-handoff note)
        gathered = chunk if gathered is None else gathered + chunk

    tool_calls = (getattr(gathered, "tool_calls", None) or []) if gathered else []
    if not tool_calls:
        return  # A answered directly — done

    # Hand off: tell the user, then stream Agent B's answer straight through.
    question = (tool_calls[0].get("args") or {}).get("question") or user_text
    yield "\n\n_🔎 Consulting the knowledge agent (Agent B)…_\n\n"
    async for delta in stream_peer(question, peer_url=peer_url, api_key=api_key):
        yield delta


# ---------------------------------------------------------------------------
# Peer delegation (A2A) — lets two agents ask each other, loop-free.
# ---------------------------------------------------------------------------

PEER_PREFIX = "ask peer:"


def peer_request(question: str) -> str | None:
    """Return the stripped question if it asks to delegate to the peer, else None.

    A message like ``"ask peer: who are you?"`` means "forward this to the other
    agent over A2A". Anything else is answered locally via this agent's MCP, so
    A↔B calls terminate after one hop (no infinite loop).
    """
    stripped = question.strip()
    if stripped.lower().startswith(PEER_PREFIX):
        return stripped[len(PEER_PREFIX) :].strip()
    return None


def extract_text(payload: Any) -> str:
    """Pull human-readable text out of an A2A response (tolerant to shape)."""
    found: list[str] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            if isinstance(obj.get("text"), str):
                found.append(obj["text"])
            for value in obj.values():
                walk(value)
        elif isinstance(obj, list):
            for value in obj:
                walk(value)

    walk(payload)
    return " ".join(found) if found else str(payload)


def _stream_event_delta(event: Any) -> str:
    """Extract the text delta from an A2A streaming event.

    ``send_stream`` yields ``(Task, TaskStatusUpdateEvent)`` tuples; the
    incremental text lives in the update's ``status.message.parts[*].text``.
    """
    update = event[1] if isinstance(event, (tuple, list)) and len(event) > 1 else event
    status = getattr(update, "status", None)
    message = getattr(status, "message", None) if status is not None else None
    if message is None:
        return ""
    parts = getattr(message, "parts", None) or []
    return "".join(getattr(getattr(p, "root", p), "text", "") or "" for p in parts)


async def ask_peer(question: str, *, peer_url: str, api_key: str) -> str:
    """Ask the peer over A2A **streaming** (message/stream) and return the answer.

    Uses ``send_stream`` so the A2A streaming mode is exercised; the incremental
    deltas (TaskStatusUpdate messages) are aggregated into the full reply.
    """
    # lazy: optional dep (kibo_fwk[a2a])
    from kibo_fwk.a2a import KiboFwkA2AClient

    async with KiboFwkA2AClient(peer_url, api_key=api_key) as peer:
        chunks: list[str] = []
        async for event in await peer.send_stream(question):
            delta = _stream_event_delta(event)
            if delta:
                chunks.append(delta)
    return "".join(chunks) if chunks else "(no response)"


async def stream_llm(user_text: str) -> AsyncIterator[str]:
    """Stream a direct LLM answer (no tools) — used when Agent A answers itself."""
    llm = _get_llm()
    if llm is None:
        yield f"[demo] (Agent A) responde directamente sobre: {user_text!r}"
        return
    async for chunk in llm.astream([("user", user_text)]):
        if isinstance(chunk.content, str) and chunk.content:
            yield chunk.content


async def stream_peer(question: str, *, peer_url: str, api_key: str) -> AsyncIterator[str]:
    """Stream the peer's answer over A2A, yielding each delta as it arrives.

    Unlike :func:`ask_peer` (which aggregates), this relays the peer's
    ``message/stream`` deltas straight through — used by Agent A to forward
    Agent B's tokens to the front end live.
    """
    # lazy: optional dep (kibo_fwk[a2a])
    from kibo_fwk.a2a import KiboFwkA2AClient

    async with KiboFwkA2AClient(peer_url, api_key=api_key) as peer:
        async for event in await peer.send_stream(question):
            delta = _stream_event_delta(event)
            if delta:
                yield delta


async def respond(
    question: str,
    repo: McpRepositoryPort,
    *,
    peer_url: str | None = None,
    api_key: str | None = None,
) -> str:
    """Answer a question as a single string (used by the A2A executors).

    If ``peer_url`` is given and the message starts with ``ask peer:``, the
    request is delegated to that peer over A2A; otherwise it is answered with
    this agent's MCP. A2A is request/response, so this returns the full text.
    """
    if peer_url:
        forwarded = peer_request(question)
        if forwarded is not None:
            answer = await ask_peer(forwarded, peer_url=peer_url, api_key=api_key or "")
            return f"[asked peer] {answer}"
    return "".join([delta async for delta in agent_stream(question, repo)])
