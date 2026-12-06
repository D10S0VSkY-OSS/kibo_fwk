from __future__ import annotations

import os

# Neutralize beartype 'claw' import hook when heavy extras (e.g. deepeval) are installed.
# This prevents import-time circular errors in environments with --extra all.
os.environ.setdefault("BEARTYPE_IS_CLAW_ENABLED", "0")


# Los tests de `shared/test_logger*` reconfiguran loggers globales (handlers,
# niveles, propagate). Sin restaurarlos, los avisos de otros módulos dejan de
# llegar a `caplog` y el resultado depende del orden de ejecución.
import logging

import pytest


def _logging_snapshot() -> dict[str, tuple[list[logging.Handler], int, bool, bool]]:
    names = [""] + [
        name
        for name in logging.Logger.manager.loggerDict
        if name == "kibo_fwk" or name.startswith("kibo_fwk.")
    ]
    return {
        name: (
            list(logging.getLogger(name).handlers),
            logging.getLogger(name).level,
            logging.getLogger(name).propagate,
            logging.getLogger(name).disabled,
        )
        for name in names
    }


def _restore_logging(
    snapshot: dict[str, tuple[list[logging.Handler], int, bool, bool]],
) -> None:
    for name, (handlers, level, propagate, disabled) in snapshot.items():
        logger = logging.getLogger(name)
        for handler in list(logger.handlers):
            if handler not in handlers:
                logger.removeHandler(handler)
        for handler in handlers:
            if handler not in logger.handlers:
                logger.addHandler(handler)
        logger.setLevel(level)
        logger.propagate = propagate
        logger.disabled = disabled
    for name in list(logging.Logger.manager.loggerDict):
        if name.startswith("kibo_fwk") and name not in snapshot:
            created = logging.getLogger(name)
            created.handlers.clear()
            created.propagate = True
            created.setLevel(logging.NOTSET)


@pytest.fixture(autouse=True)
def _isolated_logging_state():
    snapshot = _logging_snapshot()
    yield
    _restore_logging(snapshot)
