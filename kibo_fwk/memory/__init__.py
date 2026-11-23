"""Memory management for kibo_fwk — short-term and long-term.

Two memory types with different scopes and persistence:

- **ShortMemory**: In-memory conversation buffer per session.
  No external dependencies.  Ephemeral — lost on restart.
- **LongMemory**: Persistent semantic memory via Mem0.
  Stores user knowledge across sessions with vector search.
  Requires ``uv add "kibo_fwk[memory]"``.

Example::

    from kibo_fwk.memory import ShortMemory, LongMemory

    short = ShortMemory(max_messages=50)
    long = LongMemory()

    # Short: conversation buffer (session-scoped)
    short.add("session-1", {"role": "user", "content": "Hi"})

    # Long: persistent knowledge (user-scoped)
    await long.add(
        [{"role": "user", "content": "I love basketball"}],
        user_id="alex",
    )
"""

from kibo_fwk.memory.config import ShortMemoryConfig
from kibo_fwk.memory.ports import MemoryPort
from kibo_fwk.memory.short import ShortMemory

__all__ = ["ShortMemoryConfig", "ShortMemory", "LongMemory", "MemoryPort"]


def __getattr__(name: str):
    """Lazy-load LongMemory (requires mem0ai) on first access."""
    if name == "LongMemory":
        from kibo_fwk.memory.long import LongMemory

        globals()["LongMemory"] = LongMemory
        return LongMemory
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
