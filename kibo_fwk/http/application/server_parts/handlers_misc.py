from __future__ import annotations

import logging

from starlette.websockets import WebSocketDisconnect

from kibo_fwk.http.application.server_parts.response_builder import ResponseBuilder
from kibo_fwk.http.domain.enums import WebSocketCloseCode
from kibo_fwk.shared.entities import HealthStatus


def handle_input_schema(app, request):
    schema = app._registry.input_schema
    if schema is not None:
        return ResponseBuilder.json(schema.model_json_schema())
    return ResponseBuilder.json({})


def handle_output_schema(app, request):
    schema = app._registry.output_schema
    if schema is not None:
        return ResponseBuilder.json(schema.model_json_schema())
    return ResponseBuilder.json({})


def handle_config_schema(app, request):
    schema = app._registry.config_schema
    if schema is not None:
        return ResponseBuilder.json(schema.model_json_schema())
    return ResponseBuilder.json({})


async def handle_ping(app, request):
    try:
        status = await app.get_health_status()
        return ResponseBuilder.json({"status": status.value})
    except Exception:
        return ResponseBuilder.json({"status": HealthStatus.HEALTHY.value})


def handle_list_tasks(app, request):
    context = app._context_factory.build(request)
    tasks = app._tasks.list_for_client(context.client_id)
    return ResponseBuilder.json({"tasks": tasks})


def handle_cancel_task(app, request):
    context = app._context_factory.build(request)
    task_id = request.path_params["task_id"]
    try:
        app._tasks.cancel(task_id, client_id=context.client_id)
    except KeyError:
        return ResponseBuilder.error(404, {"detail": "Task not found", "task_id": task_id})
    except PermissionError:
        return ResponseBuilder.error(403, {"detail": "Only the task owner can cancel this task"})
    app._log(logging.INFO, "Task cancelled via API: %s" % task_id, context)
    return ResponseBuilder.json({"status": "cancelled", "task_id": task_id})


async def handle_websocket(app, websocket):
    context = app._context_factory.build(websocket)
    try:
        if not app._registry.websocket:
            await websocket.accept()
            await websocket.close(code=WebSocketCloseCode.POLICY_VIOLATION.value)
            return
        await app._registry.websocket(websocket, context)
    except WebSocketDisconnect:
        pass
    except Exception:
        app._log(logging.ERROR, "WebSocket handler failed", context, exc_info=True)
        try:
            await websocket.close(code=WebSocketCloseCode.INTERNAL_ERROR.value)
        except Exception:
            pass


_DEFAULT_PATHS = {
    "/invoke",
    "/stream",
    "/stream_log",
    "/batch",
    "/input_schema",
    "/output_schema",
    "/config_schema",
    "/ping",
    "/tasks",
    "/tasks/{task_id}",
    "/upload/{name}",
    "/ws",
}


def log_endpoints(app):
    parts = []

    # Built-in LangServe routes (only when default_routes is enabled)
    default_routes_enabled = getattr(getattr(app, "_asgi_app", None), "routes", None) and any(
        getattr(r, "path", None) == "/invoke" for r in app.routes
    )
    if default_routes_enabled:
        parts += [
            "POST /invoke",
            "POST /stream",
            "POST /stream_log",
            "POST /batch",
        ]

    parts.append("GET /ping")

    if default_routes_enabled:
        parts.append("GET /tasks")
        if app._registry.uploads:
            parts.append(f"POST /upload/{{name}} ({app._registry.upload_names})")
        if app._registry.websocket:
            parts.append("WS /ws")

    # Custom routes registered via @app.route / app.register_route
    for r in app.routes:
        path = getattr(r, "path", None)
        methods = getattr(r, "methods", None)
        if path and path not in _DEFAULT_PATHS and methods:
            for method in sorted(methods):
                parts.append(f"{method} {path}")

    app.logger.info("Endpoints: %s", ", ".join(parts))
