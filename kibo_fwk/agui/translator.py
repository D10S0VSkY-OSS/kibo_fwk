"""Generic chunk → AG-UI event translation.

The async-generator handler registered via ``@app.agent`` may yield:

* **AG-UI event objects** (``ag_ui.core`` ``BaseEvent`` subclasses) — passed
  through unchanged, giving the agent full control (tool calls, state deltas,
  generative UI, thinking, …).
* **Plain text** (``str``) or a **dict** carrying text under a common key
  (``delta`` / ``content`` / ``text`` / ``token``) — translated into a
  ``TextMessageContentEvent``.

This keeps the framework decoupled from any agent engine: text deltas get a
sensible default mapping while advanced flows retain full control. The
``TEXT_MESSAGE_START`` / ``TEXT_MESSAGE_END`` framing around translated text is
applied by the server (see :mod:`kibo_fwk.agui.server`), not here.
"""

from __future__ import annotations

from typing import Any

from ag_ui.core import BaseEvent, TextMessageContentEvent

# Keys commonly used by LLM/agent frameworks to carry a text delta in a dict.
_TEXT_KEYS = ("delta", "content", "text", "token")


def is_passthrough(chunk: Any) -> bool:
    """Return ``True`` when *chunk* is already an AG-UI event (emit as-is)."""
    return isinstance(chunk, BaseEvent)


def extract_text(chunk: Any) -> str:
    """Return the text payload of *chunk*, or ``""`` when there is none.

    Handles plain strings and dicts carrying text under a common key. Any
    other shape (including AG-UI events) yields ``""``.
    """
    if isinstance(chunk, str):
        return chunk
    if isinstance(chunk, dict):
        value = next((chunk[k] for k in _TEXT_KEYS if chunk.get(k)), None)
        return value if isinstance(value, str) else ""
    return ""


def translate_chunk(chunk: Any, *, message_id: str) -> list[BaseEvent]:
    """Translate a single handler chunk into AG-UI events (no start/end framing).

    * ``BaseEvent`` instances pass through unchanged.
    * Text-bearing ``str`` / ``dict`` chunks become one ``TextMessageContentEvent``.
    * Anything without text yields an empty list.
    """
    if is_passthrough(chunk):
        return [chunk]
    text = extract_text(chunk)
    if not text:
        return []
    return [TextMessageContentEvent(message_id=message_id, delta=text)]
