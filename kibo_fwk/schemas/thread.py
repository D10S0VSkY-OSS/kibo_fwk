"""Thread identity and trace metadata helpers."""

from __future__ import annotations

import uuid


def build_thread_id(*, provided_thread_id: str | None = None) -> str:
    """Return *provided_thread_id* when set, otherwise a fresh opaque UUID."""
    return provided_thread_id if provided_thread_id else str(uuid.uuid4())


def build_trace_metadata(
    *,
    session_id: str,
    user_id: str,
    user_name: str = "",
    kibo_model_id: str = "",
    parent_thread_id: str | None = None,
    custom_bot_id: str = "",
) -> dict[str, str]:
    """Build a flat metadata dict for Langfuse trace attribution."""
    meta: dict[str, str] = {
        "session_id": session_id,
        "user_id": user_id,
        "user_name": user_name,
        "kibo_model_id": kibo_model_id,
    }
    if parent_thread_id:
        meta["parent_thread_id"] = parent_thread_id
    if custom_bot_id:
        meta["custom_bot_id"] = custom_bot_id
    return meta


__all__ = ["build_thread_id", "build_trace_metadata"]
