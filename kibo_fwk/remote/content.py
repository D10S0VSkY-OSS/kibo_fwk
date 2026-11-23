"""Collapse LangChain / OpenAI multimodal content into plain text.

LangChain's ``BaseMessage.content`` -- and the equivalent chunk payloads
we receive from remote Kibo agents -- can carry any of:

- ``str``
- ``list`` of ``str`` or ``dict`` blocks (e.g. Anthropic's
  ``[{"type": "text", "text": "..."}, ...]``)
- ``dict`` with a ``type`` discriminator and a ``text`` / ``content`` /
  ``value`` payload
- ``None``

Two call sites need a plain ``str``:

- outbound packing for the remote agent (Chat Completions rejects
  multimodal ``content``) -- uses a space separator and trims surrounding
  whitespace so individual blocks read as one sentence;
- inbound accumulation of streaming chunks from the remote -- uses an
  empty separator and preserves whitespace so token fragments like
  ``"Hello"`` + ``" world"`` concatenate to ``"Hello world"`` and not to
  ``"Helloworld"``.

This module exposes both behaviours through a single ``flatten_content_to_text``
function parameterised on ``separator`` and ``strip``.
"""

from __future__ import annotations

from typing import Any


def flatten_content_to_text(content: Any, *, separator: str = " ", strip: bool = True) -> str:
    """Collapse ``content`` into a plain string.

    Args:
        content: ``str``, ``list``, ``dict`` or ``None`` (any other type is
            stringified via ``str(...)``).
        separator: inserted between the flattened parts of a list.
            Use ``" "`` for outbound messages; ``""`` for streaming token
            accumulation.
        strip: strip leading/trailing whitespace from the final string.
            Disable when preserving streaming token boundaries.

    The dict path honours Anthropic's ``{"type": "text", "text": ...}``
    convention first and then falls back to ``text`` / ``content`` /
    ``value`` keys for payloads that do not follow it.
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            flatten_content_to_text(item, separator=separator, strip=False) for item in content
        ]
        joined = separator.join(p for p in parts if p)
        return joined.strip() if strip else joined
    if isinstance(content, dict):
        if content.get("type") == "text":
            return flatten_content_to_text(content.get("text"), separator=separator, strip=strip)
        for key in ("text", "content", "value"):
            candidate = flatten_content_to_text(content.get(key), separator=separator, strip=strip)
            if candidate:
                return candidate
        return ""
    return str(content)


__all__ = ["flatten_content_to_text"]
