"""Langfuse observability helpers for kibo_fwk.

Thin accelerator layer over the Langfuse SDK.  All functions are
designed to be called from user handlers — the framework never
auto-instruments anything, so the user stays in full control.

Requires the ``langfuse`` optional dependency::

    uv add "kibo_fwk[langfuse]"
    # or: uv sync --extra langfuse

Usage inside a handler::

    from kibo_fwk.observability import build_langfuse_config

    @app.entrypoint
    async def invoke(payload, context):
        lf = build_langfuse_config(
            user_id=context.client_id,
            session_id=context.session_id,
        )
        result = await graph.ainvoke(
            {"messages": [...]},
            config={**lf},
        )
        return result

If Langfuse credentials are not set (``LANGFUSE_PUBLIC_KEY``,
``LANGFUSE_SECRET_KEY``), every helper silently returns an empty
config / no-op so the agent keeps working without observability.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Dict, List, Optional

from kibo_fwk.shared.logger import create_logger

logger = create_logger("kibo_fwk.observability")

try:
    from langfuse import Langfuse, propagate_attributes
    from langfuse.langchain import CallbackHandler as LangfuseCallbackHandler

    _LANGFUSE_AVAILABLE = True
except ModuleNotFoundError:
    _LANGFUSE_AVAILABLE = False

# ---------------------------------------------------------------------------
# Lazy OTel log suppression — only runs when Langfuse is actually used.
# "Failed to detach context" is cosmetic in async flows — no data is lost.
# ---------------------------------------------------------------------------

_otel_suppressed = False


def _suppress_otel_loggers() -> None:
    """Silence noisy OpenTelemetry logs (called once on first Langfuse use)."""
    global _otel_suppressed
    if _otel_suppressed:
        return
    logging.getLogger("opentelemetry.context").setLevel(logging.CRITICAL)
    logging.getLogger("opentelemetry.exporter.otlp.proto.http.trace_exporter").setLevel(
        logging.WARNING
    )
    _otel_suppressed = True


_langfuse_missing_warned = False


def _check_available() -> bool:
    """Return ``True`` if langfuse is installed, warn once if not."""
    global _langfuse_missing_warned
    if not _LANGFUSE_AVAILABLE and not _langfuse_missing_warned:
        logger.warning("Langfuse SDK not installed — observability helpers are no-ops")
        _langfuse_missing_warned = True
    return _LANGFUSE_AVAILABLE


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

from kibo_fwk.observability.config import ObservabilityConfig

__all__ = [
    "ObservabilityConfig",
    "get_langfuse_callback",
    "build_langfuse_config",
    "build_langfuse_runtime",
]


_langfuse_clients: dict[str, Any] = {}


def _ensure_langfuse_client(cfg: ObservabilityConfig) -> None:
    """Initialize a ``Langfuse`` client singleton so ``CallbackHandler`` can find it.

    Langfuse v4 requires an active ``Langfuse()`` instance registered in the
    ``LangfuseResourceManager`` before ``CallbackHandler(public_key=...)``
    can resolve it.  This function creates one per ``public_key`` and caches it.
    """
    key = cfg.public_key or "_default"
    if key in _langfuse_clients:
        return
    _langfuse_clients[key] = Langfuse(
        public_key=cfg.public_key,
        secret_key=cfg.secret_key.get_secret_value() if cfg.secret_key else None,
        base_url=cfg.host,
    )


def get_langfuse_callback(
    *,
    config: Optional[ObservabilityConfig] = None,
    **kwargs: Any,
) -> Any:
    """Create a Langfuse ``CallbackHandler`` or return ``None``.

    The handler is safe for the event loop: callbacks write attributes
    in memory and enqueue spans.  The actual HTTP export runs in a
    background daemon thread (``BatchSpanProcessor``, ~5 s / ~512 spans).

    Args:
        config: Optional config.  If ``config.enabled`` is ``False`` the
            callback is skipped (returns ``None``).
        **kwargs: Extra kwargs forwarded to ``CallbackHandler()``.
    """
    cfg = config or ObservabilityConfig()
    if not cfg.enabled:
        return None
    if not _check_available():
        return None
    _suppress_otel_loggers()
    try:
        _ensure_langfuse_client(cfg)
        cb_kwargs: dict[str, Any] = {**kwargs}
        if cfg.public_key:
            cb_kwargs["public_key"] = cfg.public_key
        from typing import Any as _Any, cast as _cast

        handler_cls = _cast(_Any, LangfuseCallbackHandler)
        return handler_cls(**cb_kwargs)
    except Exception:
        logger.warning("Langfuse callback creation failed — disabled", exc_info=True)
        return None


def build_langfuse_config(
    *,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    trace_name: Optional[str] = None,
    tags: Optional[List[str]] = None,
    metadata: Optional[Dict[str, Any]] = None,
    callback_kwargs: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a LangChain/LangGraph-compatible config dict with Langfuse.

    Returns an empty dict when Langfuse is unavailable or unconfigured,
    so you can always do ``config.update(build_langfuse_config(...))``
    without guards.

    Args:
        user_id: Langfuse user identifier (maps well to ``context.client_id``).
        session_id: Langfuse session identifier (maps to ``context.session_id``).
        trace_name: Optional trace name shown in the Langfuse UI.
        tags: Extra tags attached to the trace.
        metadata: Extra metadata dict attached to the trace.
        callback_kwargs: Extra kwargs forwarded to ``CallbackHandler()``.
    """
    callback = get_langfuse_callback(**(callback_kwargs or {}))
    if callback is None:
        return {}

    auto_tags = [
        f"{label}:{value}"
        for label, value in {"user": user_id, "session": session_id}.items()
        if value
    ]
    if tags:
        auto_tags.extend(tags)

    config: Dict[str, Any] = {
        "callbacks": [callback],
        "tags": auto_tags,
    }

    meta: Dict[str, Any] = {
        k: v
        for k, v in [
            ("user_id", user_id),
            ("session_id", session_id),
            ("trace_name", trace_name),
        ]
        if v
    }
    if metadata:
        meta.update(metadata)
    if meta:
        config["metadata"] = meta

    return config


def build_langfuse_runtime(
    *,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    trace_name: Optional[str] = None,
    tags: Optional[List[str]] = None,
    metadata: Optional[Dict[str, Any]] = None,
    callback_kwargs: Optional[Dict[str, Any]] = None,
) -> tuple[Dict[str, Any], Callable[[], None]]:
    """Build Langfuse config **and** a cleanup callable for trace attribution.

    Uses ``langfuse.propagate_attributes`` to set user/session on the
    current context so that *all* spans created during the request are
    properly attributed — even those outside the LangChain callback flow.

    Returns:
        ``(config_dict, close_fn)`` — call ``close_fn()`` in a
        ``finally`` block when the request is done.

    Example::

        lf_config, lf_close = build_langfuse_runtime(
            user_id=context.client_id,
            session_id=context.session_id,
        )
        try:
            result = await graph.ainvoke(payload, config={**lf_config})
        finally:
            lf_close()
    """

    def _noop() -> None:
        return None

    config = build_langfuse_config(
        user_id=user_id,
        session_id=session_id,
        trace_name=trace_name,
        tags=tags,
        metadata=metadata,
        callback_kwargs=callback_kwargs,
    )
    if not config:
        return {}, _noop

    try:
        ctx = propagate_attributes(user_id=user_id, session_id=session_id)
        ctx.__enter__()
    except Exception:
        logger.warning("Langfuse context propagation failed — disabled", exc_info=True)
        return config, _noop

    def _close() -> None:
        try:
            ctx.__exit__(None, None, None)
        except ValueError:
            # Cosmetic OTel context detach issue in async flows — harmless.
            pass

    return config, _close
