"""Example: @async_task — fire-and-forget background tasks with tracking.

Demonstrates how to launch long-running work in the background while
returning an immediate response to the caller.  The task is tracked by
the built-in TaskStore and can be listed or cancelled via the REST API.

Run:
    uv run python examples/async_task_example.py

Start a task (returns immediately with a task_id):
    curl -X POST http://127.0.0.1:8080/invoke \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-demo" \
        -d '{"input": {"seconds": 10}}'

List running tasks:
    curl http://127.0.0.1:8080/tasks -H "X-API-Key: sk-demo"

Cancel a task:
    curl -X DELETE http://127.0.0.1:8080/tasks/<task_id> \
        -H "X-API-Key: sk-demo"
"""

import asyncio
import logging
import os

from kibo_fwk import HttpServerParams, KiboFwkRestApp

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("async_task_example")

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-demo": "demo-client"}))


@app.async_task
async def long_running_job(seconds: int, *, context, task_id: str) -> str:
    """Simulate a heavy computation that runs for *seconds* seconds.

    ``context`` and ``task_id`` are injected automatically by @async_task.
    """
    logger.info("Task %s started — will run for %ds", task_id, seconds)
    for i in range(1, seconds + 1):
        await asyncio.sleep(1)
        logger.info("Task %s progress %d/%d", task_id, i, seconds)
    logger.info("Task %s finished", task_id)
    return f"Done after {seconds}s"


@app.entrypoint
async def invoke(payload, context):
    seconds = payload.get("seconds", 5)
    # Fire-and-forget: launch the task in the background.
    # @async_task registers it in the TaskStore automatically, so it
    # becomes visible via GET /tasks and cancellable via DELETE /tasks/{id}.
    asyncio.create_task(long_running_job(seconds, context=context))
    return {"status": "accepted", "seconds": seconds}


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    app.run(host=host, port=port)
