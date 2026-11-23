"""Logging for kibo_fwk — human-friendly by default, JSON opt-in.

Default format::

    INFO: Server ready at http://0.0.0.0:8080

Opt into structured JSON with ``KIBO_LOGGING_JSON=1`` (for production)::

    {"package":"kibo_fwk","level":"INFO","message":"Server ready",...}

Environment variables:

* ``KIBO_LOG_LEVEL``          — override log level (DEBUG, INFO, WARNING, …)
* ``KIBO_LOGGING_JSON=1``     — switch to structured JSON format
* ``KIBO_LOGGING_STANDARD=1`` — disable kibo_fwk handlers, propagate to root
* ``KIBO_LOGGING_HUMAN=1``    — (no-op, human is already the default)
"""

import json
import logging
import traceback as tb_module
from datetime import datetime, timezone
from typing import Any, Dict

from kibo_fwk.shared.entities import LLMUsage
from kibo_fwk.settings.compat import getenv_compat

_HUMAN_FORMAT = "%(levelname)s: %(message)s"

# Atributos estándar de LogRecord que ignoramos al extraer campos extra
_LOG_RECORD_BUILTINS = {
    "args",
    "asctime",
    "created",
    "exc_info",
    "exc_text",
    "filename",
    "funcName",
    "levelname",
    "levelno",
    "lineno",
    "module",
    "msecs",
    "message",
    "msg",
    "name",
    "pathname",
    "process",
    "processName",
    "relativeCreated",
    "stack_info",
    "thread",
    "threadName",
    "taskName",
    "color_message",
}

# ---------------------------------------------------------------------------
# Formatters
# ---------------------------------------------------------------------------


class _JsonFormatter(logging.Formatter):
    """Structured JSON log formatter."""

    def format(self, record: logging.LogRecord) -> str:
        # 1) Timestamp using event time (record.created) with millisecond precision
        timestamp = datetime.fromtimestamp(record.created, timezone.utc)

        entry: Dict[str, Any] = {
            "package": "kibo_fwk",
            "timestamp": timestamp.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "message": record.getMessage(),
            "logger": record.name,
            "module": record.module,
            "filename": record.filename,
            "func": record.funcName,
            "lineno": record.lineno,
            "pathname": record.pathname,
        }

        # 2) Dynamic extraction of extra fields
        for key, value in record.__dict__.items():
            if key not in _LOG_RECORD_BUILTINS and not str(key).startswith("_"):
                if key == "llm_usage" and isinstance(value, LLMUsage):
                    entry[key] = value.to_dict()
                else:
                    entry[key] = value

        # 3) Enhanced exception handling
        if record.exc_info and record.exc_info[0] is not None:
            exc_type, exc_value, exc_traceback = record.exc_info
            entry["error_type"] = exc_type.__name__
            entry["error_message"] = str(exc_value)
            entry["stack_trace"] = "".join(
                tb_module.format_exception(exc_type, exc_value, exc_traceback)
            )

        # 4) default=str to handle non-serializable extras gracefully
        return json.dumps(entry, ensure_ascii=False, default=str)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_ASGI_LOGGERS = (
    "kibo_fwk",
    "uvicorn",
    "uvicorn.error",
    "uvicorn.access",
    "hypercorn.error",
    "hypercorn.access",
    "asyncio",
    "httpx",
    "starlette",
)


def _coerce_level(level: "str | int | None") -> "int | None":
    if level is None:
        return None
    if isinstance(level, int):
        return level
    try:
        return getattr(logging, str(level).upper())
    except Exception:
        return None


def _get_level_from_env() -> "int | None":
    value = getenv_compat("KIBO_LOG_LEVEL").strip()
    return _coerce_level(value) if value else None


def _want_json() -> bool:
    """Return True when the user explicitly asks for JSON logs."""
    return getenv_compat("KIBO_LOGGING_JSON").strip() in ("1", "true", "yes")


def _want_standard() -> bool:
    """Return True when the user wants vanilla stdlib logging (no framework handlers)."""
    return getenv_compat("KIBO_LOGGING_STANDARD").strip() in ("1", "true", "yes")


def _choose_formatter() -> logging.Formatter:
    """Select formatter: JSON if opted in, otherwise human-friendly."""
    if _want_json():
        return _JsonFormatter()
    return logging.Formatter(_HUMAN_FORMAT)


def _ensure_root_human_handler(level: int) -> None:
    """Install a human-friendly handler on the root logger if none exists.

    This makes sure that propagated logs (from kibo_fwk child loggers)
    actually appear on stderr, and that ASGI access loggers use the same level.

    Levels are only set when they are currently ``NOTSET`` so that
    embedders who have already configured their own levels are not
    surprised by kibo_fwk overriding them.
    """
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=level, format=_HUMAN_FORMAT)
    if root.level == logging.NOTSET:
        root.setLevel(level)
    for name in _ASGI_LOGGERS:
        asgi_logger = logging.getLogger(name)
        if asgi_logger.level == logging.NOTSET:
            asgi_logger.setLevel(level)


# ---------------------------------------------------------------------------
# Main factory
# ---------------------------------------------------------------------------


def create_logger(name: str, debug: bool = False) -> logging.Logger:
    """Create a kibo_fwk logger.

    Default behaviour (no env vars):
    - Human-friendly format on stderr.
    - Propagate=True so root handler formats the output.

    With ``KIBO_LOGGING_JSON=1``:
    - Attach a JSON StreamHandler directly to the logger (no propagation).

    With ``KIBO_LOGGING_STANDARD=1``:
    - No handlers; propagate=True — let external basicConfig/dictConfig rule.

    Level precedence: ``KIBO_LOG_LEVEL`` > *debug* flag > INFO.
    """
    logger = logging.getLogger(name)

    standard = _want_standard()
    use_json = _want_json()

    env_level = _get_level_from_env()
    effective_level = (
        env_level if env_level is not None else (logging.DEBUG if debug else logging.INFO)
    )

    if standard:
        # Pure propagation — external app controls everything
        logger.propagate = True
    elif use_json:
        # Structured JSON — attach formatter directly
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(_JsonFormatter())
            logger.addHandler(handler)
            logger.propagate = False
    else:
        # Human-friendly (default) — propagate to root with simple format
        _ensure_root_human_handler(effective_level)
        logger.propagate = True

    if env_level is not None:
        logger.setLevel(env_level)
    elif logger.level == logging.NOTSET:
        logger.setLevel(effective_level)

    return logger


# ---------------------------------------------------------------------------
# Public configuration helpers
# ---------------------------------------------------------------------------


def configure_kibo_logging(
    level: "str | int | None" = None, propagate: bool = False
) -> logging.Logger:
    """Configure root kibo_fwk logger for library embedding.

    Installs the appropriate formatter (JSON if ``KIBO_LOGGING_JSON=1``,
    otherwise human-friendly) and sets the level.
    """
    effective_level = _coerce_level(level) or _get_level_from_env() or logging.INFO
    root = logging.getLogger("kibo_fwk")
    if not any(isinstance(h, logging.StreamHandler) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(_choose_formatter())
        root.addHandler(handler)
    root.setLevel(effective_level)
    root.propagate = bool(propagate)
    return root


def get_kibo_logger(name_suffix: str = "", level: "str | int | None" = None) -> logging.Logger:
    """Get a kibo_fwk child logger with optional level override."""
    base = "kibo_fwk" if not name_suffix else f"kibo_fwk.{name_suffix.strip('.')}"
    logger = logging.getLogger(base)
    if not logger.handlers and not logging.getLogger().handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_choose_formatter())
        logger.addHandler(handler)
        logger.propagate = False
    eff = _coerce_level(level) or _get_level_from_env()
    if eff is not None:
        logger.setLevel(eff)
    return logger


def use_standard_logging(propagate: bool = True) -> logging.Logger:
    """Switch kibo_fwk to standard logging behaviour (no handlers, propagate).

    External apps can then manage handlers/formatters via logging.basicConfig()
    or logging.config.dictConfig().
    """
    root = logging.getLogger("kibo_fwk")
    for h in list(root.handlers):
        root.removeHandler(h)
    root.propagate = bool(propagate)
    if root.level == logging.NOTSET:
        lvl = _get_level_from_env() or logging.INFO
        root.setLevel(lvl)
    return root


# ---------------------------------------------------------------------------
# Human-friendly logging helpers (kept for backward compatibility)
# ---------------------------------------------------------------------------


def configure_human_logging(level: "str | int | None" = None) -> logging.Logger:
    """Install a human-friendly logging format and align ASGI access logs.

    Since human-friendly is now the default, this is only needed to
    *force* the human format or override the level programmatically.
    """
    desired = _coerce_level(level) or _get_level_from_env() or logging.INFO
    _ensure_root_human_handler(desired)
    use_standard_logging(propagate=True)
    return logging.getLogger("kibo_fwk")


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
