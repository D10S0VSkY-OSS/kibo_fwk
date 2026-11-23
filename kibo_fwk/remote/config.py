"""Remote sub-agent configuration: TypedDict shape, normalizer, name limits."""

from __future__ import annotations

import functools
import hashlib
import logging
import re
from typing import Any
from urllib.parse import urlparse

from typing_extensions import TypedDict

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------
# Tool name normalisation (merged from name_limits.py)
# ------------------------------------------------------------------

PROVIDER_TOOL_NAME_MAX_LEN = 64

_INVALID_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_MULTI_UNDERSCORE_RE = re.compile(r"_+")
_HASH_LEN = 8
_PREFIX_LEN = PROVIDER_TOOL_NAME_MAX_LEN - _HASH_LEN - 1  # ``-1`` for the underscore separator


@functools.lru_cache(maxsize=512)
def normalize_tool_name(raw: str, *, source: str, fallback: str = "tool") -> str:
    """Return *raw* normalised to satisfy the provider regex and length cap.

    OpenAI / Anthropic / Google reject any tool function name that violates
    either of these constraints:

    - Contains characters outside ``[a-zA-Z0-9_-]`` (regex constraint)
    - Exceeds 64 characters (length constraint)

    Algorithm:
    1. Replace invalid chars with ``_``.
    2. Collapse consecutive ``_`` runs into a single ``_``.
    3. If still >64 chars, truncate to 55 chars + ``_<md5(raw):8>``.

    ``source`` is a free-form label used in the log line (eg.
    ``"remote_subagent"`` or ``"mcp:<server>"``).
    ``fallback`` is returned only when *raw* collapses to the empty string
    after sanitisation.
    """
    cleaned = _INVALID_RE.sub("_", raw).strip("_.-") or fallback
    collapsed = _MULTI_UNDERSCORE_RE.sub("_", cleaned)

    if len(collapsed) > PROVIDER_TOOL_NAME_MAX_LEN:
        digest = hashlib.md5(raw.encode("utf-8")).hexdigest()[:_HASH_LEN]
        result = f"{collapsed[:_PREFIX_LEN]}_{digest}"
        reason = "truncate_hash"
    else:
        result = collapsed
        if collapsed != cleaned:
            reason = "collapse"
        elif cleaned != raw:
            reason = "regex"
        else:
            reason = None

    if reason is not None:
        logger.warning(
            "[TOOL-NAME-NORMALIZED] source=%s reason=%s %r (len=%d) -> %r (len=%d)",
            source,
            reason,
            raw,
            len(raw),
            result,
            len(result),
        )
    return result


# ------------------------------------------------------------------
# Remote sub-agent config TypedDict + normalizer
# ------------------------------------------------------------------


class RemoteSubagentConfig(TypedDict, total=False):
    """Normalized configuration for a remote sub-agent proxied as a tool."""

    name: str
    description: str
    url: str
    system_prompt: str
    model: str | None
    tool_name: str
    tool_description: str
    collectionid: str | None
    display_name: str | None  # user-facing label rendered by the chatbot card
    invoke_url: str | None  # legacy rag_qdrant buffered JSON endpoint (run_agent_json)


@functools.lru_cache(maxsize=64)
def _agent_host_from_url(url: str) -> str:
    """Best-effort ``host[:port]`` extraction for the chatbot card header."""
    try:
        return urlparse(url).netloc or url
    except Exception:
        return url


def _slugify_tool_name(raw: str, fallback: str) -> str:
    """Return a tool name that satisfies the provider regex AND length cap."""
    return normalize_tool_name(raw, source="remote_subagent", fallback=fallback)


def normalize_remote_subagent_configs(
    raw_configs: list[dict[str, Any]] | None,
) -> list[RemoteSubagentConfig]:
    """Normalize the list of remote sub-agent configs received from the router/factory."""
    if not raw_configs:
        return []

    out: list[RemoteSubagentConfig] = []
    for idx, item in enumerate(raw_configs, start=1):
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        if not isinstance(url, str) or not url.strip():
            continue
        name = item.get("name") or f"remote_agent_{idx}"
        raw_tool_name = item.get("tool_name") or f"call_{name}"
        tool_name = _slugify_tool_name(str(raw_tool_name), fallback=f"remote_agent_{idx}")
        out.append(
            {
                "name": str(name),
                "description": str(
                    item.get("description") or f"Delegate requests to remote agent {name}."
                ),
                "url": url.strip(),
                "system_prompt": str(
                    item.get("prompt")
                    or item.get("system_prompt")
                    or (
                        f"You are subagent {name}. Call tool `{tool_name}` once with user intent and return only the delegated answer."
                    )
                ),
                "model": item.get("model"),
                "tool_name": tool_name,
                "tool_description": str(
                    item.get("tool_description") or f"Delegate request to remote agent '{name}'."
                ),
                "collectionid": (
                    str(item.get("collectionid")) if item.get("collectionid") is not None else None
                ),
                "display_name": item.get("display_name") or item.get("displayName"),
            }
        )
    return out


__all__ = [
    "PROVIDER_TOOL_NAME_MAX_LEN",
    "RemoteSubagentConfig",
    "normalize_remote_subagent_configs",
    "normalize_tool_name",
]
