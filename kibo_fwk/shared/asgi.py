"""ASGI server runner — supports uvicorn and hypercorn.

Abstracts the server choice so ``run()`` methods in HTTP and A2A
servers can delegate here with a single ``server="uvicorn"`` or
``server="hypercorn"`` parameter.

Both servers are optional dependencies.  The runner imports the
chosen one at call time and raises a clear error if missing.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Filtered access logger for excluding noisy endpoints (e.g. /ping)
# ---------------------------------------------------------------------------


class _EndpointFilter(logging.Filter):
    """Suppress access log lines matching any of the excluded paths."""

    def __init__(self, exclude: list[str]) -> None:
        super().__init__()
        self._exclude = exclude

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        return not any(path in msg for path in self._exclude)


def _build_filtered_access_logger(exclude: list[str]) -> logging.Logger:
    """Return a logger that drops access log lines for excluded endpoints."""
    logger = logging.getLogger("hypercorn.access.filtered")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.addFilter(_EndpointFilter(exclude))
        logger.addHandler(handler)
    logger.propagate = False
    return logger


# ---------------------------------------------------------------------------
# SSL key mapping: uvicorn-style kwarg → hypercorn Config attribute
# ---------------------------------------------------------------------------

_SSL_UVICORN_TO_HYPERCORN: Dict[str, str] = {
    "ssl_certfile": "certfile",
    "ssl_keyfile": "keyfile",
    "ssl_ca_certs": "ca_certs",
    "ssl_cert_reqs": "verify_mode",
}


# ---------------------------------------------------------------------------
# Server runners
# ---------------------------------------------------------------------------


def _run_uvicorn(
    app: Any,
    *,
    host: str,
    port: int,
    reload: bool,
    workers: int,
    ssl_kwargs: Optional[Dict[str, Any]],
    debug: bool,
    **extra: Any,
) -> None:
    try:
        import uvicorn
    except ModuleNotFoundError:
        raise ImportError(
            "uvicorn is not installed. Install with: uv add uvicorn (or: pip install uvicorn)."
        )

    access_log_exclude: list[str] = extra.pop("access_log_exclude", [])

    config: Dict[str, Any] = {
        "host": host,
        "port": port,
        "ws": "wsproto",
        "access_log": True,
        "log_level": "debug" if debug else "info",
        "log_config": None,
    }

    if access_log_exclude:
        uv_access_logger = logging.getLogger("uvicorn.access")
        uv_access_logger.addFilter(_EndpointFilter(access_log_exclude))

    # Optional entries — added only when meaningful
    optionals: Dict[str, Any] = {
        "reload": True if reload else None,
        "workers": workers if workers > 1 else None,
    }
    config.update({k: v for k, v in optionals.items() if v is not None})

    if ssl_kwargs:
        config.update(ssl_kwargs)
    config.update(extra)
    uvicorn.run(app, **config)


def _run_hypercorn(
    app: Any,
    *,
    host: str,
    port: int,
    reload: bool,
    workers: int,
    ssl_kwargs: Optional[Dict[str, Any]],
    debug: bool,
    **extra: Any,
) -> None:
    try:
        from hypercorn.asyncio import serve
        from hypercorn.config import Config
    except ModuleNotFoundError:
        raise ImportError("hypercorn is not installed. Install with: uv add hypercorn.")

    access_log_exclude: list[str] = extra.pop("access_log_exclude", [])

    config = Config()
    config.bind = [f"{host}:{port}"]
    # shortcut: worker processes log every endpoint, the filter does not reach them.
    if access_log_exclude and not (reload or workers > 1):
        config.accesslog = _build_filtered_access_logger(access_log_exclude)
    else:
        config.accesslog = "-"
    config.loglevel = "debug" if debug else "info"

    # Translate uvicorn-style SSL kwargs → hypercorn Config via mapping table
    if ssl_kwargs:
        for uv_key, hc_attr in _SSL_UVICORN_TO_HYPERCORN.items():
            if uv_key in ssl_kwargs:
                setattr(config, hc_attr, ssl_kwargs[uv_key])

    # Apply any extra hypercorn-specific Config attributes
    for key, value in extra.items():
        if hasattr(config, key):
            setattr(config, key, value)

    if reload or workers > 1:
        _run_hypercorn_processes(config, app, reload=reload, workers=workers)
        return

    # Resolve import string ("module:var") to callable app if needed
    if isinstance(app, str) and ":" in app:
        from importlib import import_module

        module_name, var_name = app.split(":", 1)
        module = import_module(module_name)
        app = getattr(module, var_name)

    # hypercorn.asyncio.serve is a coroutine — run it safely
    try:
        asyncio.run(serve(app, config))  # type: ignore[arg-type]
    except RuntimeError as exc:
        if "running event loop" not in str(exc).lower():
            raise
        raise RuntimeError(
            "Cannot start Hypercorn: an event loop is already running. "
            "If using Jupyter/IPython, install nest_asyncio and call "
            "nest_asyncio.apply() before .run(). Otherwise, use the ASGI "
            "app directly with your existing async server."
        ) from exc


def _run_hypercorn_processes(config: Any, app: Any, *, reload: bool, workers: int) -> None:
    """Run Hypercorn's own process manager: ``serve()`` ignores reload and workers."""
    from hypercorn.run import run

    if not isinstance(app, str):
        raise ValueError("reload=True and workers > 1 need an import string ('module:app').")
    if reload and workers > 1:
        logger.warning("workers=%d is ignored while reload is on.", workers)
    config.application_path = app
    config.use_reloader = reload
    config.workers = 1 if reload else workers
    if exit_code := run(config):
        raise SystemExit(exit_code)


# ---------------------------------------------------------------------------
# Dispatch table: server name → runner function
# ---------------------------------------------------------------------------

_SERVER_RUNNERS: Dict[str, Callable[..., None]] = {
    "uvicorn": _run_uvicorn,
    "hypercorn": _run_hypercorn,
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_asgi(
    app: Any,
    *,
    host: str,
    port: int,
    server: str = "uvicorn",
    reload: bool = False,
    workers: int = 1,
    ssl_kwargs: Optional[Dict[str, Any]] = None,
    debug: bool = False,
    **extra: Any,
) -> None:
    """Run an ASGI application with the chosen server.

    Args:
        app: The ASGI app (or import string for reload/workers).
        host: Host to bind.
        port: Port to listen on.
        server: ``"uvicorn"`` (default) or ``"hypercorn"``.
        reload: Enable auto-reload on code changes.
        workers: Number of worker processes (one when ``reload`` is on).
        ssl_kwargs: SSL configuration in uvicorn format
            (``ssl_certfile``, ``ssl_keyfile``, ``ssl_ca_certs``,
            ``ssl_cert_reqs``).  Automatically translated for
            hypercorn.
        debug: Enable verbose logging.
        **extra: Additional kwargs passed to the server.

    Raises:
        ImportError: If the chosen server package is not installed.
        ValueError: If ``server`` is not one of the supported servers.
    """
    runner = _SERVER_RUNNERS.get(server)
    if runner is None:
        supported = ", ".join(sorted(_SERVER_RUNNERS))
        raise ValueError(f"Unknown ASGI server '{server}'. Supported: {supported}.")
    runner(
        app,
        host=host,
        port=port,
        reload=reload,
        workers=workers,
        ssl_kwargs=ssl_kwargs,
        debug=debug,
        **extra,
    )
