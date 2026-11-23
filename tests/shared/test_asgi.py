from __future__ import annotations

import sys
import types

from kibo_fwk.shared.asgi import _run_hypercorn


def test_hypercorn_import_string_resolution(monkeypatch) -> None:
    served = {}

    # Fake hypercorn modules
    class DummyConfig:
        def __init__(self):
            self.bind = []
            self.accesslog = None
            self.loglevel = "warning"
            self.use_reloader = False

    async def fake_serve(app, config):
        served["app"] = app
        served["config"] = config

    hypercorn_asyncio = types.ModuleType("hypercorn.asyncio")
    hypercorn_asyncio.serve = fake_serve
    hypercorn_config = types.ModuleType("hypercorn.config")
    hypercorn_config.Config = DummyConfig

    monkeypatch.setitem(sys.modules, "hypercorn.asyncio", hypercorn_asyncio)
    monkeypatch.setitem(sys.modules, "hypercorn.config", hypercorn_config)

    # Create a dummy module with an app callable
    mod = types.ModuleType("dummy_app_mod")

    async def app(scope, receive, send):
        return None

    mod.app = app
    monkeypatch.setitem(sys.modules, "dummy_app_mod", mod)

    # Call with import string; should resolve to callable and call fake_serve
    _run_hypercorn(
        "dummy_app_mod:app",
        host="127.0.0.1",
        port=1234,
        reload=False,
        workers=1,
        ssl_kwargs=None,
        debug=False,
    )
    assert served["app"] is app
    assert any("127.0.0.1:1234" in b for b in served["config"].bind)
