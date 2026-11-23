from __future__ import annotations

import logging

from kibo_fwk.shared.logger import configure_kibo_logging, get_kibo_logger


def test_configure_kibo_logging_installs_handler_and_level(capsys, monkeypatch) -> None:
    # configure to WARNING and emit a warning (default is human-friendly)
    logger = configure_kibo_logging(level="WARNING", propagate=False)
    assert logger.level == logging.WARNING
    logger.warning("warned")
    result = capsys.readouterr()
    out = result.err or result.out
    assert "warned" in out


def test_get_kibo_logger_level_override() -> None:
    lg = get_kibo_logger("x.y", level="ERROR")
    assert lg.level == logging.ERROR
