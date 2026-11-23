from __future__ import annotations

import types

from kibo_fwk.http.infrastructure import DefaultTaskStore, DefaultContextFactory


def test_task_store_add_complete_cancel_and_list() -> None:
    store = DefaultTaskStore()
    tid = store.add("job", client_id="c1")
    # list shows running job
    listing = store.list_for_client("c1")
    assert listing and listing[0]["task_id"] == tid
    # link asyncio task mock and cancel by owner
    mock_task = types.SimpleNamespace(done=lambda: False, cancel=lambda: None)
    store.set_asyncio_task(tid, mock_task)
    assert store.cancel(tid, client_id="c1") is True
    assert store.is_cancelled(tid) is True
    # complete on non-existing is harmless false
    assert store.complete(tid) is False


def test_completed_task_is_not_cancelled() -> None:
    """is_cancelled must be False for tasks that finished normally."""
    store = DefaultTaskStore()
    tid = store.add("job", client_id="c1")
    assert store.complete(tid) is True
    assert store.is_cancelled(tid) is False


def test_task_store_cancel_wrong_owner_raises() -> None:
    store = DefaultTaskStore()
    tid = store.add("job", client_id="c1")
    try:
        store.cancel(tid, client_id="c2")
        assert False, "Expected PermissionError"
    except PermissionError:
        pass


def test_context_factory_builds_from_request_like() -> None:
    class RequestLike:
        def __init__(self):
            self.headers = {"x-request-id": "rid-1", "x-session-id": "sid-1"}
            self.state = types.SimpleNamespace(client_id="cid-1")

    ctx = DefaultContextFactory().build(RequestLike())
    assert ctx.request_id == "rid-1"
    assert ctx.session_id == "sid-1"
    assert ctx.client_id == "cid-1"
    assert "x-request-id" in ctx.headers
