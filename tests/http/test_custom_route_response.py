"""``@app.route`` answers with whatever the handler returns, models included."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel
from starlette.testclient import TestClient

from kibo_fwk import KiboFwkRestApp


class Report(BaseModel):
    day: date
    total: int


def test_route_returns_pydantic_models_alone_or_nested() -> None:
    app = KiboFwkRestApp()
    report = Report(day=date(2026, 1, 2), total=3)

    @app.route("/one", output_schema=Report)
    async def one(payload, context):
        return report

    @app.route("/many")
    async def many(payload, context):
        return {"reports": [report]}

    client = TestClient(app)
    expected = {"day": "2026-01-02", "total": 3}
    assert client.post("/one", json={}).json() == expected
    assert client.post("/many", json={}).json() == {"reports": [expected]}


def test_route_sends_nan_as_null() -> None:
    app = KiboFwkRestApp()

    @app.route("/score")
    async def score(payload, context):
        return {"score": float("nan"), "text": "añ"}

    response = TestClient(app).post("/score", json={})
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"score": None, "text": "añ"}
