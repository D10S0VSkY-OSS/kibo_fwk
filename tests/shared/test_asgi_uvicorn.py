from __future__ import annotations

import sys

from kibo_fwk.shared.asgi import _run_uvicorn


def test_uvicorn_simple_run_called(monkeypatch) -> None:
    called = {}

    class Dummy:
        @staticmethod
        def run(app, **cfg):
            called["app"] = app
            called["cfg"] = cfg

    monkeypatch.setitem(sys.modules, "uvicorn", Dummy)
    _run_uvicorn(
        app=lambda scope, receive, send: None,
        host="127.0.0.1",
        port=8080,
        reload=True,
        workers=2,
        ssl_kwargs={"ssl_certfile": "/c", "ssl_keyfile": "/k"},
        debug=True,
    )
    assert called["cfg"]["host"] == "127.0.0.1"
    assert called["cfg"]["port"] == 8080
    assert called["cfg"]["reload"] is True
    assert called["cfg"]["workers"] == 2
    assert called["cfg"]["ssl_certfile"] == "/c"
    assert called["cfg"]["ssl_keyfile"] == "/k"
    assert called["cfg"]["access_log"] is True
