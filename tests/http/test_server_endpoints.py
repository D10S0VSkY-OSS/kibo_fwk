"""Tests for KiboFwkRestApp endpoints using Starlette TestClient."""

from __future__ import annotations


from starlette.testclient import TestClient

from kibo_fwk.http.application import KiboFwkRestApp
from kibo_fwk.http.domain import HttpServerParams
from kibo_fwk.shared.entities import HealthStatus


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _make_app(**kw) -> KiboFwkRestApp:
    """Create a minimal KiboFwkRestApp for testing."""
    return KiboFwkRestApp(HttpServerParams(**kw))


def _app_with_entrypoint(handler=None, **kw):
    app = _make_app(**kw)

    @app.entrypoint
    async def invoke(payload, context):
        if handler:
            return handler(payload, context)
        return {"echo": payload}

    return app


# ---------------------------------------------------------------------------
# GET /ping
# ---------------------------------------------------------------------------


def test_ping():
    app = _make_app()
    client = TestClient(app)
    r = client.get("/ping")
    assert r.status_code == 200
    assert r.json()["status"] == "Healthy"


# ---------------------------------------------------------------------------
# POST /invoke
# ---------------------------------------------------------------------------


def test_invoke_success():
    app = _app_with_entrypoint()
    client = TestClient(app)
    r = client.post("/invoke", json={"input": {"msg": "hello"}})
    assert r.status_code == 200
    body = r.json()
    assert body["output"]["echo"]["msg"] == "hello"


def test_invoke_no_entrypoint():
    app = _make_app()
    client = TestClient(app)
    r = client.post("/invoke", json={"input": "test"})
    assert r.status_code == 500
    assert "No entrypoint" in r.json()["detail"]


def test_invoke_invalid_json():
    app = _app_with_entrypoint()
    client = TestClient(app)
    r = client.post(
        "/invoke",
        content=b"not json",
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 400
    assert "Invalid JSON" in r.json()["detail"]


def test_invoke_handler_exception():
    def _failing_handler(payload, context):
        raise RuntimeError("boom")

    app = _app_with_entrypoint(handler=_failing_handler)
    client = TestClient(app)
    r = client.post("/invoke", json={"input": "test"})
    assert r.status_code == 500
    assert "boom" in r.json()["detail"]


# ---------------------------------------------------------------------------
# POST /batch
# ---------------------------------------------------------------------------


def test_batch_success():
    app = _app_with_entrypoint()
    client = TestClient(app)
    r = client.post("/batch", json={"inputs": [{"a": 1}, {"b": 2}]})
    assert r.status_code == 200
    body = r.json()
    assert len(body["output"]) == 2
    assert body["output"][0]["echo"]["a"] == 1


def test_batch_no_entrypoint():
    app = _make_app()
    client = TestClient(app)
    r = client.post("/batch", json={"inputs": ["x"]})
    assert r.status_code == 500


def test_batch_invalid_json():
    app = _app_with_entrypoint()
    client = TestClient(app)
    r = client.post(
        "/batch",
        content=b"not json",
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# POST /stream
# ---------------------------------------------------------------------------


def test_stream_non_generator():
    """When entrypoint returns a plain dict, /stream wraps it in SSE."""
    app = _app_with_entrypoint()
    client = TestClient(app)
    r = client.post("/stream", json={"input": "hi"})
    assert r.status_code == 200
    assert "text/event-stream" in r.headers.get("content-type", "")


def test_stream_no_entrypoint():
    app = _make_app()
    client = TestClient(app)
    r = client.post("/stream", json={"input": "hi"})
    assert r.status_code == 500


# ---------------------------------------------------------------------------
# Schema endpoints
# ---------------------------------------------------------------------------


def test_input_schema_empty():
    app = _make_app()
    client = TestClient(app)
    r = client.get("/input_schema")
    assert r.status_code == 200
    assert r.json() == {}


def test_output_schema_empty():
    app = _make_app()
    client = TestClient(app)
    r = client.get("/output_schema")
    assert r.status_code == 200
    assert r.json() == {}


def test_config_schema_empty():
    app = _make_app()
    client = TestClient(app)
    r = client.get("/config_schema")
    assert r.status_code == 200
    assert r.json() == {}


# ---------------------------------------------------------------------------
# GET /tasks, DELETE /tasks/{id}
# ---------------------------------------------------------------------------


def test_list_tasks_empty():
    app = _make_app()
    client = TestClient(app)
    r = client.get("/tasks")
    assert r.status_code == 200
    assert r.json()["tasks"] == []


def test_cancel_nonexistent_task():
    app = _make_app()
    client = TestClient(app)
    r = client.delete("/tasks/nonexistent-id")
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# POST /upload/{name} — no handler
# ---------------------------------------------------------------------------


def test_upload_no_handler():
    app = _make_app()
    client = TestClient(app)
    r = client.post("/upload/images")
    assert r.status_code == 404
    assert "No upload handler" in r.json()["detail"]


# ---------------------------------------------------------------------------
# API key middleware integration
# ---------------------------------------------------------------------------


def test_api_key_required():
    app = _app_with_entrypoint(api_keys={"sk-1": "user1"})
    client = TestClient(app)
    # Without key
    r = client.post("/invoke", json={"input": "hi"})
    assert r.status_code == 401

    # With key
    r = client.post("/invoke", json={"input": "hi"}, headers={"x-api-key": "sk-1"})
    assert r.status_code == 200


# ---------------------------------------------------------------------------
# Custom ping handler
# ---------------------------------------------------------------------------


def test_custom_ping():
    app = _make_app()

    @app.ping
    def my_ping():
        return HealthStatus.BUSY

    client = TestClient(app)
    r = client.get("/ping")
    assert r.status_code == 200
    assert r.json()["status"] == "Busy"
