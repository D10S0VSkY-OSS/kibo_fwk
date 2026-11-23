from __future__ import annotations

import asyncio
import pytest

from kibo_fwk.http.infrastructure import DefaultTaskStore


@pytest.mark.asyncio
async def test_default_task_store_basic_flow() -> None:
    store = DefaultTaskStore()
    task_id = store.add("job-1", client_id="client-xyz")
    assert isinstance(task_id, str) and task_id

    # By default, not cancelled
    assert store.is_cancelled(task_id) is False

    # Cancel and observe state
    store.cancel(task_id, client_id="client-xyz")
    assert store.is_cancelled(task_id) is True

    # Complete should not raise
    store.complete(task_id)

    # Clean up any background tasks if present
    await asyncio.sleep(0)
