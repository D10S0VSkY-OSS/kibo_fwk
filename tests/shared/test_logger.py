from __future__ import annotations

import logging

from kibo_fwk.shared.logger import (
    create_logger,
    use_standard_logging,
)


def test_create_logger_respects_env_level(monkeypatch, capsys) -> None:
    monkeypatch.setenv("KIBO_LOG_LEVEL", "ERROR")
    monkeypatch.delenv("KIBO_LOGGING_JSON", raising=False)
    monkeypatch.delenv("KIBO_LOGGING_STANDARD", raising=False)
    # Ensure no external handlers
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    logger = create_logger("kibo_fwk.test")
    assert logger.level == logging.ERROR
    logger.error("boom")
    result = capsys.readouterr()
    captured = result.err or result.out
    # Default is human-friendly format
    assert "boom" in captured


def test_create_logger_json_format(monkeypatch, capsys) -> None:
    monkeypatch.setenv("KIBO_LOGGING_JSON", "1")
    monkeypatch.setenv("KIBO_LOG_LEVEL", "ERROR")
    monkeypatch.delenv("KIBO_LOGGING_STANDARD", raising=False)
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    logger = create_logger("kibo_fwk.test_json")
    logger.error("boom")
    result = capsys.readouterr()
    captured = result.err or result.out
    # JSON format should contain package field
    assert "kibo_fwk" in captured
    assert "boom" in captured


def test_use_standard_logging_propagates(monkeypatch) -> None:
    # Switch to standard logging and configure basicConfig externally
    use_standard_logging(propagate=True)
    logging.basicConfig(level=logging.WARNING)
    logger = create_logger("kibo_fwk.test2")
    # Should propagate to root; level may remain INFO unless env/override provided
    assert logger.propagate is True
