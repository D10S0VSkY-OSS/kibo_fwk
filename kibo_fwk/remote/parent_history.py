"""Parent thread message filtering for transmission to a sub-agent."""

from __future__ import annotations

import logging
from typing import Any

from kibo_fwk.remote.content import flatten_content_to_text

logger = logging.getLogger(__name__)


def _collapse_parent_history(
    state_messages: list[Any] | None,
    query: str,
) -> list[dict[str, Any]]:
    """See :func:`_collapse_parent_history_impl`. Wraps the impl in a defensive
    ``try/except`` so a malformed message can never make the proxy tool worse
    than the pre-history-propagation behaviour.
    """
    try:
        return _collapse_parent_history_impl(state_messages, query)
    except Exception as exc:  # noqa: BLE001 -- defensive net by design
        logger.warning(
            "[collapse_parent_history] falling back to query-only after exception: %s",
            exc,
        )
        return [{"role": "user", "content": query}]


def _collapse_parent_history_impl(
    state_messages: list[Any] | None,
    query: str,
) -> list[dict[str, Any]]:
    """Filter and serialise the parent's thread for transmission to a sub-agent.

    Drops:
      * SystemMessage   -- child has its own system prompt
      * ToolMessage     -- parent's tool results are noise to the child
      * AIMessage with empty content and only tool_calls -- parent's
        delegation intent, irrelevant to the child

    Keeps (serialised as ``{"role": <user|assistant>, "content": <text>}``):
      * HumanMessage
      * AIMessage with non-empty text content (tool_calls stripped)

    Falls back to ``[{"role": "user", "content": query}]`` when the filtered
    result has no user entry.
    """
    if not state_messages:
        return [{"role": "user", "content": query}]

    filtered: list[dict[str, Any]] = []
    for msg in state_messages:
        msg_type = getattr(msg, "type", None)
        if msg_type == "system":
            continue
        if msg_type == "tool":
            continue
        if msg_type in ("ai", "AIMessage", "AIMessageChunk"):
            content = getattr(msg, "content", "")
            if isinstance(content, list):
                text = flatten_content_to_text(content, separator="", strip=False)
            else:
                text = content if isinstance(content, str) else ""
            tool_calls = getattr(msg, "tool_calls", None) or []
            if not text.strip() and tool_calls:
                continue
            if text.strip():
                filtered.append({"role": "assistant", "content": text})
            continue
        if msg_type in ("human", "HumanMessage"):
            content = getattr(msg, "content", "")
            if isinstance(content, list):
                text = flatten_content_to_text(content, separator="", strip=False)
            else:
                text = content if isinstance(content, str) else ""
            filtered.append({"role": "user", "content": text})
            continue

    if not any(m["role"] == "user" for m in filtered):
        return [{"role": "user", "content": query}]

    collapsed: list[dict[str, Any]] = []
    for entry in filtered:
        if collapsed and entry["role"] == "assistant" and collapsed[-1]["role"] == "assistant":
            collapsed[-1]["content"] += "\n\n" + entry["content"]
        else:
            collapsed.append(entry)

    for entry in reversed(collapsed):
        if entry["role"] == "user":
            entry["content"] = query
            break

    if collapsed and collapsed[-1]["role"] == "assistant":
        collapsed.append({"role": "user", "content": query})

    return collapsed
