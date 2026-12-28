"""What the client reads when a handler fails or runs out of time."""

from __future__ import annotations

import asyncio

from starlette.testclient import TestClient

from kibo_fwk import KiboFwkRestApp, ServerLimits


def test_a_timeout_is_a_504_that_says_so() -> None:
    app = KiboFwkRestApp(limits=ServerLimits(invoke_timeout_s=1))

    @app.entrypoint
    async def invoke(payload, context):
        await asyncio.sleep(5)

    response = TestClient(app).post("/invoke", json={"input": {}})
    assert response.status_code == 504
    assert response.json() == {"detail": "The handler did not finish in time"}


def test_an_error_without_message_gives_its_type() -> None:
    app = KiboFwkRestApp()

    @app.entrypoint
    async def invoke(payload, context):
        raise ValueError

    response = TestClient(app).post("/invoke", json={"input": {}})
    assert (response.status_code, response.json()) == (500, {"detail": "ValueError"})
