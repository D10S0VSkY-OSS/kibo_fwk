from __future__ import annotations

import os
import sys
import types


def _install_a2a_stubs() -> None:
    if "a2a" in sys.modules:
        return
    a2a = types.ModuleType("a2a")
    server = types.ModuleType("a2a.server")
    agent_execution = types.ModuleType("a2a.server.agent_execution")
    apps = types.ModuleType("a2a.server.apps")
    request_handlers = types.ModuleType("a2a.server.request_handlers")
    tasks = types.ModuleType("a2a.server.tasks")
    events = types.ModuleType("a2a.server.events")
    context = types.ModuleType("a2a.server.context")
    types_mod = types.ModuleType("a2a.types")
    client_mod = types.ModuleType("a2a.client")

    class AgentExecutor:  # minimal placeholder
        async def execute(self, context, event_queue): ...

        async def cancel(self, context, event_queue): ...

    class A2AStarletteApplication:
        def __init__(self, *args, **kwargs): ...

        def build(self, **kwargs):  # return a simple callable app
            async def app(scope, receive, send):
                return None

            return app

    class DefaultRequestHandler:
        def __init__(self, *args, **kwargs): ...

    class InMemoryTaskStore: ...

    class InMemoryPushNotificationConfigStore: ...

    class BasePushNotificationSender:
        def __init__(self, *args, **kwargs): ...

    class AgentCapabilities: ...

    class AgentCard:
        def __init__(self, *args, **kwargs): ...

    # a2a.client stubs
    class ClientConfig:
        def __init__(self): ...

    class ClientFactory:
        @staticmethod
        async def connect(agent: str, client_config: ClientConfig):
            return types.SimpleNamespace(send_message=lambda message: _async_empty())

    def create_text_message_object(content: str):
        return {"content": content}

    async def _async_empty():
        if False:
            yield None

    # Wire attributes
    agent_execution.AgentExecutor = AgentExecutor
    apps.A2AStarletteApplication = A2AStarletteApplication
    request_handlers.DefaultRequestHandler = DefaultRequestHandler
    tasks.InMemoryTaskStore = InMemoryTaskStore
    tasks.InMemoryPushNotificationConfigStore = InMemoryPushNotificationConfigStore
    tasks.BasePushNotificationSender = BasePushNotificationSender
    types_mod.AgentCapabilities = AgentCapabilities
    types_mod.AgentCard = AgentCard

    client_mod.ClientConfig = ClientConfig
    client_mod.ClientFactory = ClientFactory
    client_mod.create_text_message_object = create_text_message_object

    # Register modules
    sys.modules["a2a"] = a2a
    sys.modules["a2a.server"] = server
    sys.modules["a2a.server.agent_execution"] = agent_execution
    sys.modules["a2a.server.apps"] = apps
    sys.modules["a2a.server.request_handlers"] = request_handlers
    sys.modules["a2a.server.tasks"] = tasks
    sys.modules["a2a.server.events"] = events
    sys.modules["a2a.server.context"] = context
    sys.modules["a2a.types"] = types_mod
    sys.modules["a2a.client"] = client_mod


_install_a2a_stubs()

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
