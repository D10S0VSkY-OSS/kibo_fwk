"""ShortMemory — in-memory conversation buffer scoped by session.

Pure Python, no external dependencies.  Ideal for keeping recent
conversation context within a single session.  Data is ephemeral
and lost when the process restarts.

Example::

    from kibo_fwk.memory import ShortMemory

    memory = ShortMemory(max_messages=50)

    memory.add("session-1", {"role": "user", "content": "Hi"})
    memory.add("session-1", {"role": "assistant", "content": "Hello!"})

    recent = memory.get("session-1", limit=10)
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any, Dict, List, Optional

from kibo_fwk.memory.config import ShortMemoryConfig


class ShortMemory:
    """In-memory conversation buffer with per-session message queues.

    Args:
        max_messages: Maximum messages to keep per session (oldest
            are evicted when exceeded).  ``0`` means unlimited.
        ttl_seconds: Optional time-to-live in seconds.  Sessions
            with no activity beyond this threshold are automatically
            pruned on the next access.  ``None`` disables TTL.
        config: Optional :class:`ShortMemoryConfig` — when provided, its
            values are used as defaults (explicit kwargs still win).
    """

    def __init__(
        self,
        max_messages: Optional[int] = None,
        ttl_seconds: Optional[float] = None,
        *,
        config: Optional[ShortMemoryConfig] = None,
    ) -> None:
        if config is not None:
            max_messages = max_messages if max_messages is not None else config.max_messages
            ttl_seconds = ttl_seconds if ttl_seconds is not None else config.ttl_seconds
        self._max = max_messages if max_messages is not None else 100
        self._ttl = ttl_seconds
        self._sessions: Dict[str, deque] = {}
        self._timestamps: Dict[str, float] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add(self, session_id: str, message: Dict[str, Any]) -> None:
        """Append a message to the session buffer.

        Args:
            session_id: Unique session identifier (maps well to
                ``context.session_id`` or ``context.request_id``).
            message: Chat message dict, e.g.
                ``{"role": "user", "content": "..."}``
        """
        with self._lock:
            self._prune_expired()
            buf = self._sessions.get(session_id)
            if buf is None:
                buf = deque(maxlen=self._max or None)
                self._sessions[session_id] = buf
            buf.append(message)
            self._timestamps[session_id] = time.monotonic()

    def get(self, session_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Retrieve messages for a session.

        Args:
            session_id: The session to look up.
            limit: If given, return only the last *limit* messages.
                Must be a positive integer.  ``None`` returns all.

        Returns:
            List of message dicts (oldest first).  Empty list if
            the session doesn't exist or has expired.

        Raises:
            ValueError: If *limit* is negative.
        """
        if limit is not None and limit < 0:
            raise ValueError(f"limit must be non-negative, got {limit}")
        with self._lock:
            self._prune_expired()
            buf = self._sessions.get(session_id)
            if buf is None:
                return []
            messages = list(buf)
            if limit is not None and limit > 0:
                messages = messages[-limit:]
            elif limit == 0:
                return []
            return messages

    def clear(self, session_id: str) -> bool:
        """Clear all messages for a session.

        Returns:
            ``True`` if the session existed, ``False`` otherwise.
        """
        with self._lock:
            existed = self._sessions.pop(session_id, None) is not None
            self._timestamps.pop(session_id, None)
            return existed

    def clear_all(self) -> int:
        """Clear all sessions.  Returns the number of sessions removed."""
        with self._lock:
            count = len(self._sessions)
            self._sessions.clear()
            self._timestamps.clear()
            return count

    def sessions(self) -> List[str]:
        """List active session IDs."""
        with self._lock:
            self._prune_expired()
            return list(self._sessions.keys())

    def size(self, session_id: str) -> int:
        """Number of messages in a session buffer."""
        with self._lock:
            self._prune_expired()
            buf = self._sessions.get(session_id)
            return len(buf) if buf else 0

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _prune_expired(self) -> None:
        """Remove sessions that have exceeded TTL (caller holds lock)."""
        if self._ttl is None:
            return
        now = time.monotonic()
        expired = [sid for sid, ts in self._timestamps.items() if (now - ts) > self._ttl]
        for sid in expired:
            self._sessions.pop(sid, None)
            self._timestamps.pop(sid, None)
