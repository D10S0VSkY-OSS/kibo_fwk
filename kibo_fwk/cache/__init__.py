"""Cache module for kibo_fwk — local (memory) and Redis backends.

Thin accelerator over ``aiocache``.  Provides sensible defaults so you
can add caching to handlers in one line, while keeping full access to
the underlying library for advanced use.

Two backends:

- **Memory** (default): In-process LRU/TTL cache.  No external deps
  beyond ``aiocache``.  Good for development and single-process deploys.
- **Redis**: Shared cache across processes/instances.  Requires a
  running Redis server.

Both share the same async API: ``get``, ``set``, ``delete``, ``exists``,
``clear``.

Example::

    from kibo_fwk.cache import create_cache

    # Local (in-memory)
    cache = create_cache()

    # Redis
    cache = create_cache(backend="redis", url="redis://localhost:6379")

    await cache.set("key", {"data": "value"}, ttl=300)
    result = await cache.get("key")

Requires ``uv add "kibo_fwk[cache]"``.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional
from urllib.parse import urlparse

from kibo_fwk.cache.config import CacheConfig

try:
    from aiocache import Cache, cached as _aiocache_cached  # noqa: F401
    from aiocache.serializers import JsonSerializer

    _AIOCACHE_AVAILABLE = True
except ModuleNotFoundError:
    _AIOCACHE_AVAILABLE = False

__all__ = ["CacheConfig", "create_cache", "get_cache", "cached"]

_logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# URL component → aiocache kwarg mapping
# ---------------------------------------------------------------------------

_REDIS_URL_FIELDS: Dict[str, str] = {
    "hostname": "endpoint",
    "port": "port",
    "password": "password",
}


# ---------------------------------------------------------------------------
# Backend strategy factories
# ---------------------------------------------------------------------------


def _create_memory_cache(
    *,
    ttl: Optional[int],
    namespace: str,
    url: Optional[str],  # noqa: ARG001 — unused, accepted for uniform signature
    serializer: Any = None,
    **kwargs: Any,
) -> Any:
    """Factory for the in-process memory backend."""
    return Cache(
        Cache.MEMORY,
        ttl=ttl,
        namespace=namespace,
        serializer=serializer or JsonSerializer(),
        **kwargs,
    )


def _create_redis_cache(
    *,
    ttl: Optional[int],
    namespace: str,
    url: Optional[str],
    serializer: Any = None,
    **kwargs: Any,
) -> Any:
    """Factory for the Redis backend."""
    redis_url = url or "redis://localhost:6379"
    redis_kwargs = _parse_redis_url(redis_url)
    redis_kwargs.update(kwargs)
    return Cache(
        Cache.REDIS,
        ttl=ttl,
        namespace=namespace,
        serializer=serializer or JsonSerializer(),
        **redis_kwargs,
    )


# ---------------------------------------------------------------------------
# Dispatch table: backend name → factory
# ---------------------------------------------------------------------------

_BACKEND_FACTORIES: Dict[str, Callable[..., Any]] = {
    "memory": _create_memory_cache,
    "redis": _create_redis_cache,
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _check_available() -> None:
    if not _AIOCACHE_AVAILABLE:
        raise ImportError(
            "Cache support requires the 'aiocache' package. "
            'Install with: uv add "kibo_fwk[cache]" '
            "(or: uv sync --extra cache)."
        )


def create_cache(
    backend: str = "memory",
    *,
    config: Optional[CacheConfig] = None,
    url: Optional[str] = None,
    namespace: str = "kibo",
    ttl: Optional[int] = None,
    serializer: Any = None,
    **kwargs: Any,
) -> Any:
    """Create a cache instance with sensible defaults.

    Args:
        backend: ``"memory"`` (default) or ``"redis"``.
        config: Optional :class:`CacheConfig` — when provided, its values
            are used as defaults (explicit kwargs still win).
        url: Redis URL (only for ``"redis"`` backend).
            Default: ``"redis://localhost:6379"``.
        namespace: Key prefix to avoid collisions.  Default ``"kibo"``.
        ttl: Default TTL in seconds for all keys.  ``None`` = no expiry.
        serializer: Optional aiocache serializer instance. Default
            ``JsonSerializer()``.  Use ``NullSerializer()`` to store
            arbitrary Python objects in the memory backend without
            serialisation overhead.
        **kwargs: Extra arguments passed to ``aiocache.Cache``.

    Returns:
        An ``aiocache.Cache`` instance (memory or redis).

    Raises:
        ImportError: If ``aiocache`` is not installed.
        ValueError: If ``backend`` is not one of the supported backends.

    Examples::

        # All defaults from env / .env
        cache = create_cache(config=CacheConfig())

        # In-memory with 5-minute default TTL
        cache = create_cache(ttl=300)

        # Redis with custom namespace
        cache = create_cache(
            backend="redis",
            url="redis://my-redis:6379/0",
            namespace="myapp",
            ttl=600,
        )
    """
    _check_available()

    if config is not None:
        backend = backend if backend != "memory" else config.backend
        url = url or config.url
        namespace = namespace if namespace != "kibo" else config.namespace
        ttl = ttl if ttl is not None else config.ttl

    factory = _BACKEND_FACTORIES.get(backend)
    if factory is None:
        supported = ", ".join(sorted(_BACKEND_FACTORIES))
        raise ValueError(f"Unknown cache backend '{backend}'. Supported: {supported}.")
    return factory(ttl=ttl, namespace=namespace, url=url, serializer=serializer, **kwargs)


_default_cache: Any = None


def get_cache(
    backend: str = "memory",
    *,
    config: Optional[CacheConfig] = None,
    url: Optional[str] = None,
    namespace: str = "kibo",
    ttl: Optional[int] = None,
    **kwargs: Any,
) -> Any:
    """Return (and lazily create) the process-wide default cache instance."""
    global _default_cache
    if _default_cache is None:
        _default_cache = create_cache(
            backend=backend,
            config=config,
            url=url,
            namespace=namespace,
            ttl=ttl,
            **kwargs,
        )
    return _default_cache


def cached(
    ttl: Optional[int] = None,
    key_builder: Optional[Any] = None,
    namespace: str = "kibo",
    **kwargs: Any,
) -> Any:
    """Decorator to cache the result of an async function.

    Wraps ``aiocache.cached`` with framework defaults.

    Args:
        ttl: Cache TTL in seconds.
        key_builder: Custom callable to build cache key from function args.
            If ``None``, aiocache builds the key from function name + args.
        namespace: Key prefix.  Default ``"kibo"``.
        **kwargs: Extra arguments passed to ``aiocache.cached``.

    Example::

        from kibo_fwk.cache import cached

        @cached(ttl=120)
        async def get_answer(prompt: str) -> str:
            return await expensive_llm_call(prompt)
    """
    _check_available()
    return _aiocache_cached(
        ttl=ttl,
        key_builder=key_builder,
        namespace=namespace,
        **kwargs,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _parse_redis_url(url: str) -> Dict[str, Any]:
    """Parse a ``redis://`` URL into aiocache-compatible kwargs.

    Uses ``_REDIS_URL_FIELDS`` mapping to translate URL components
    into the keyword arguments expected by ``aiocache.Cache(Cache.REDIS, ...)``.
    """
    parsed = urlparse(url)
    kwargs: Dict[str, Any] = {
        cache_key: getattr(parsed, url_attr)
        for url_attr, cache_key in _REDIS_URL_FIELDS.items()
        if getattr(parsed, url_attr)
    }

    # DB index lives in the URL path (e.g. redis://host:6379/2)
    if parsed.path and parsed.path != "/":
        db_str = parsed.path.lstrip("/")
        try:
            kwargs["db"] = int(db_str)
        except ValueError:
            _logger.warning(
                "Invalid Redis db in URL path: %r (expected integer), using default",
                db_str,
            )
    return kwargs
