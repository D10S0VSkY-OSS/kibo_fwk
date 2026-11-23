"""LongMemory — persistent semantic memory backed by Mem0.

Thin accelerator over the ``mem0ai`` library.  Stores user knowledge
across sessions with vector-based semantic search.

Requires the ``mem0ai`` optional dependency::

    uv add "kibo_fwk[memory]"
    # or: uv sync --extra memory

Example::

    from kibo_fwk.memory import LongMemory

    memory = LongMemory()

    # Store a conversation
    await memory.add(
        [{"role": "user", "content": "I love basketball"}],
        user_id="alex",
    )

    # Semantic search
    results = await memory.search("hobbies", user_id="alex")

All public methods are async (offloaded to a thread pool) so they
never block the event loop.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from kibo_fwk.shared.logger import create_logger

logger = create_logger("kibo_fwk.memory")

try:
    from mem0 import Memory as _Mem0Memory

    _MEM0_AVAILABLE = True
except ModuleNotFoundError:
    _MEM0_AVAILABLE = False


def _check_available() -> None:
    """Raise ImportError with a helpful message if mem0 is missing."""
    if not _MEM0_AVAILABLE:
        raise ImportError(
            "Long-term memory requires the 'mem0ai' package. "
            'Install with: uv add "kibo_fwk[memory]" '
            "(or: uv sync --extra memory)."
        )


class LongMemory:
    """Persistent semantic memory backed by Mem0.

    Wraps ``mem0.Memory`` and exposes async methods so the event loop
    is never blocked.  All heavy I/O (embedding generation, vector
    store writes) runs in a thread pool via ``asyncio.to_thread``.

    Args:
        config: Optional Mem0 configuration dict.  If ``None``, Mem0
            uses its defaults (OpenAI gpt-4.1-nano, text-embedding-3-small,
            Qdrant on-disk at ``/tmp/qdrant``).
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        _check_available()
        self._mem = _Mem0Memory.from_config(config) if config else _Mem0Memory()

    # ------------------------------------------------------------------
    # Public async API
    # ------------------------------------------------------------------

    async def add(
        self,
        messages: List[Dict[str, Any]],
        *,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        run_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Store memories extracted from messages.

        Args:
            messages: Chat messages in OpenAI format.
            user_id: Scope memories to this user.
            agent_id: Scope memories to this agent.
            run_id: Scope memories to this run/session.
            metadata: Extra metadata to attach.

        Returns:
            Mem0 result dict with extracted memory IDs.
        """
        kwargs = {
            k: v
            for k, v in {
                "user_id": user_id,
                "agent_id": agent_id,
                "run_id": run_id,
                "metadata": metadata,
            }.items()
            if v is not None
        }
        return await asyncio.to_thread(self._mem.add, messages, **kwargs)

    async def search(
        self,
        query: str,
        *,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """Semantic search across stored memories.

        Args:
            query: Natural language search query.
            user_id: Filter by user.
            agent_id: Filter by agent.
            limit: Max results to return.

        Returns:
            List of memory dicts with ``id``, ``memory``, ``score``, etc.
        """
        kwargs = {
            "limit": limit,
            **{
                k: v
                for k, v in {
                    "user_id": user_id,
                    "agent_id": agent_id,
                }.items()
                if v is not None
            },
        }
        result = await asyncio.to_thread(self._mem.search, query, **kwargs)
        return result.get("results", result) if isinstance(result, dict) else result

    async def get_all(
        self,
        *,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieve all memories for a user/agent.

        Returns:
            List of memory dicts.
        """
        kwargs = {
            k: v
            for k, v in {
                "user_id": user_id,
                "agent_id": agent_id,
            }.items()
            if v is not None
        }
        result = await asyncio.to_thread(self._mem.get_all, **kwargs)
        return result.get("results", result) if isinstance(result, dict) else result

    async def delete(self, memory_id: str) -> Dict[str, Any]:
        """Delete a specific memory by ID.

        Returns:
            Mem0 confirmation dict.
        """
        return await asyncio.to_thread(self._mem.delete, memory_id)

    async def delete_all(
        self,
        *,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Delete all memories for a user/agent.

        Returns:
            Mem0 confirmation dict.
        """
        kwargs = {
            k: v
            for k, v in {
                "user_id": user_id,
                "agent_id": agent_id,
            }.items()
            if v is not None
        }
        return await asyncio.to_thread(self._mem.delete_all, **kwargs)

    async def history(self, memory_id: str) -> List[Dict[str, Any]]:
        """Get the change history of a specific memory.

        Returns:
            List of history entries.
        """
        return await asyncio.to_thread(self._mem.history, memory_id)
