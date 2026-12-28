"""Hypercorn: reload and workers go through its process manager."""

from __future__ import annotations

import logging
import pickle

import pytest

pytest.importorskip("hypercorn", reason="extra hypercorn no instalado")

from kibo_fwk.shared.asgi import run_asgi


@pytest.fixture
def started(monkeypatch) -> list:
    configs: list = []
    monkeypatch.setattr("hypercorn.run.run", lambda config: configs.append(config) or 0)
    return configs


def _run(app="mod:app", **kwargs) -> None:
    run_asgi(app, host="127.0.0.1", port=1234, server="hypercorn", **kwargs)


def test_workers(started) -> None:
    _run(workers=3)
    config = started[0]
    assert (config.application_path, config.workers, config.use_reloader) == ("mod:app", 3, False)


def test_reload_uses_one_worker_and_says_so(started, caplog) -> None:
    _run(workers=3, reload=True)
    assert (started[0].workers, started[0].use_reloader) == (1, True)
    assert "workers=3 is ignored" in caplog.text


def test_needs_an_import_string(started) -> None:
    with pytest.raises(ValueError, match="import string"):
        _run(app=object(), workers=2)


def test_a_failed_worker_fails_the_process(monkeypatch) -> None:
    monkeypatch.setattr("hypercorn.run.run", lambda config: 3)
    with pytest.raises(SystemExit) as failure:
        _run(workers=2)
    assert failure.value.code == 3


def test_workers_receive_the_filter_of_the_access_log(started) -> None:
    _run(workers=2, access_log_exclude=["/ping"])
    config = pickle.loads(pickle.dumps(started[0]))  # how a worker process gets it
    access_logger = config.log.access_logger
    record = logging.makeLogRecord({"msg": "GET /ping 200"})
    assert not access_logger.filter(record)
    assert access_logger.filter(logging.makeLogRecord({"msg": "POST /invoke 200"}))


def test_uvicorn_workers_receive_the_filter_too(monkeypatch) -> None:
    configs: list = []
    monkeypatch.setattr("uvicorn.run", lambda app, **config: configs.append(config))
    run_asgi("mod:app", host="127.0.0.1", port=1, workers=2, access_log_exclude=["/ping"])
    log_config = configs[0]["log_config"]
    assert log_config["filters"]["exclude"]["exclude"] == ["/ping"]
    assert log_config["loggers"]["uvicorn.access"]["filters"] == ["exclude"]
