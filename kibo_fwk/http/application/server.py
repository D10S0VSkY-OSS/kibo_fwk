from __future__ import annotations

"""KiboFwkRestApp - HTTP entrypoint server for AI agents (LangServe-compatible).

Responsibilities are segregated via dependency injection:

* **Task tracking** → :class:`~kibo_fwk.http.ports.TaskStorePort`
  (default: :class:`~kibo_fwk.http.adapters.DefaultTaskStore`)
* **Context building** → :class:`~kibo_fwk.http.ports.ContextFactoryPort`
  (default: :class:`~kibo_fwk.http.adapters.DefaultContextFactory`)
* **Upload validation** → :class:`~kibo_fwk.http.ports.UploadPolicyPort`
  (default: :class:`~kibo_fwk.http.adapters.DefaultUploadPolicy`)
* **SSE streaming** → :mod:`kibo_fwk.http._streaming` (stateless functions)

Internally the server is decomposed into five collaborators (all defined in
``server_parts/collaborators.py``) composed in ``KiboFwkRestApp.__init__``:

* :class:`HandlerRegistry` — stores entrypoint, upload, ping, websocket,
  and stream-log handlers together with their Pydantic schemas.
* :class:`HealthManager` — health-status logic (forced > custom ping > auto).
* :class:`RequestParser` — body parsing and size-limit validation.
* :class:`InvokeDispatcher` — executes handlers (async/sync, context detection,
  timeout wrapping).
* :class:`UploadProcessor` — multipart form parsing with automatic temp-file
  cleanup via async context manager.

All ports are optional; sensible defaults are provided when omitted.
"""

import asyncio
import inspect
import contextlib
import logging
import warnings
from typing import Any, Callable, Dict, List, Optional, Type, Union

from fastapi import FastAPI
from pydantic import BaseModel
from starlette.routing import Route, WebSocketRoute
from starlette.types import Lifespan
from starlette.websockets import WebSocket

from kibo_fwk.http.application.server_parts.collaborators import (
    HandlerRegistry,
    HealthManager,
    InvokeDispatcher,
    RequestParser,
    UploadProcessor,
)
from kibo_fwk.http.application.server_parts.handlers_invoke import (
    handle_invoke as _handle_invoke_fn,
    handle_stream as _handle_stream_fn,
    handle_stream_log as _handle_stream_log_fn,
    handle_batch as _handle_batch_fn,
)
from kibo_fwk.http.application.server_parts.handlers_misc import (
    handle_cancel_task as _handle_cancel_task_fn,
    handle_config_schema as _handle_config_schema_fn,
    handle_input_schema as _handle_input_schema_fn,
    handle_list_tasks as _handle_list_tasks_fn,
    handle_output_schema as _handle_output_schema_fn,
    handle_ping as _handle_ping_fn,
    handle_websocket as _handle_websocket_fn,
    log_endpoints as _log_endpoints_fn,
)
from kibo_fwk.http.application.server_parts.handlers_upload import (
    handle_upload as _handle_upload_fn,
)
from kibo_fwk.http.application.server_parts.middleware import (
    build_middleware as _build_middleware_fn,
)
from kibo_fwk.http.application.server_parts.custom_route import (
    register_route as _register_route_fn,
)
from kibo_fwk.http.domain.ports import (
    AppPorts,
    ContextFactoryPort,
    LoggerPort,
    TaskStorePort,
    UploadPolicyPort,
)
from kibo_fwk.http.domain.schema import HttpServerParams
from kibo_fwk.http.infrastructure.adapters import (
    build_default_ports,
)
from kibo_fwk.http.infrastructure.config import ServerLimits
from kibo_fwk.shared.banner import detect_host, print_banner, resolve_import_string
from kibo_fwk.shared.entities import (
    HealthStatus,
    LLMUsage,
    RequestContext,
)
from kibo_fwk.shared.tls import CertManager, MTLSConfig


# -----------------------------------------------------------------------
# Main application
# -----------------------------------------------------------------------


class KiboFwkRestApp:
    """HTTP server for AI agents with LangServe-compatible endpoints.

    Endpoints:
        POST /invoke             - Single invocation (input/output envelope)
        POST /stream             - SSE streaming (typed events: data/metadata/end)
        POST /stream_log         - SSE streaming with intermediate log steps
        POST /batch              - Batch invocation
        POST /upload/{name}      - Multipart file upload (images, audio, etc.)
        GET  /input_schema       - JSON Schema of expected input
        GET  /output_schema      - JSON Schema of expected output
        GET  /config_schema      - JSON Schema of config (RunnableConfig)
        GET  /ping               - Health check
        GET  /tasks              - List active tasks
        DELETE /tasks/{id}       - Cancel a task
        WS   /ws                 - WebSocket

    Custom endpoints can be added with ``@app.route``::

        @app.route("/predict", input_schema=PredictRequest, output_schema=PredictResponse)
        async def predict(payload: PredictRequest, context) -> PredictResponse:
            return PredictResponse(result="ok")

        @app.route("/stream/tokens", input_schema=StreamRequest)
        async def stream_tokens(payload: StreamRequest, context):
            async def generate():
                for token in ["Hello", " World"]:
                    yield {"token": token}
            return generate()

    Example::

        app = KiboFwkRestApp(
            HttpServerParams(api_keys={"sk-my-key": "web-app"}),
            limits=ServerLimits(max_upload_file_mb=32),
        )

        @app.entrypoint
        async def invoke(payload, context):
            return {"response": "Hello"}

        app.run()
    """

    def __init__(
        self,
        params: Optional[HttpServerParams] = None,
        *,
        limits: Optional[ServerLimits] = None,
        lifespan: Optional[Lifespan] = None,
        # Prefer grouped components; legacy per-port args kept for compat.
        components: Optional[AppPorts] = None,
        task_store: Optional[TaskStorePort] = None,
        context_factory: Optional[ContextFactoryPort] = None,
        upload_policy: Optional[UploadPolicyPort] = None,
        logger: Optional[LoggerPort] = None,
    ):
        p = params or HttpServerParams()
        lim = limits or ServerLimits()

        self._limits: ServerLimits = lim

        # Build DI components (grouped container or legacy per-port args)
        if components is not None:
            self._components: AppPorts = components
        else:
            if any(x is not None for x in [task_store, context_factory, upload_policy, logger]):
                warnings.warn(
                    "Pass ports via components=AppPorts(...) instead of individual args. "
                    "Individual port args will be removed in a future version.",
                    DeprecationWarning,
                    stacklevel=2,
                )
            built = build_default_ports(lim, p.debug)
            self._components = AppPorts(
                task_store=task_store or built.task_store,
                context_factory=context_factory or built.context_factory,
                upload_policy=upload_policy or built.upload_policy,
                logger=logger or built.logger,
                error_handler=built.error_handler,
            )

        # Thin aliases (preserve existing attribute names)
        self._tasks: TaskStorePort = self._components.task_store
        self._context_factory: ContextFactoryPort = self._components.context_factory
        self.logger: LoggerPort = self._components.logger

        # Collaborators (from server_parts/collaborators.py) ───────────────
        self._registry = HandlerRegistry()
        self._health = HealthManager(self._tasks, self.logger)
        self._parser = RequestParser(lim, self.logger)
        self._dispatcher = InvokeDispatcher()
        self._uploader = UploadProcessor(self._components.upload_policy)

        # Middleware --------------------------------------------------------
        all_middleware = self._build_middleware(p)

        # ASGI app ---------------------------------------------------------
        self._asgi_app = FastAPI(
            lifespan=lifespan,
            middleware=all_middleware or None,
            title="Kibo Agent",
            docs_url="/docs" if p.debug else None,
            redoc_url=None,
            openapi_url="/openapi.json" if p.debug else None,
        )
        self.debug = p.debug

        # Routes -----------------------------------------------------------
        # Default routes use Starlette Route() because their handler signatures
        # are ASGI-style (self, request) — FastAPI would misinterpret params.
        # Custom user routes registered via @app.route() use add_api_route()
        # so they appear in /docs (OpenAPI).
        self._asgi_app.routes.append(Route("/ping", self._handle_ping, methods=["GET"]))
        if p.default_routes:
            for path, handler, methods in [
                ("/invoke", self._handle_invoke, ["POST"]),
                ("/stream", self._handle_stream, ["POST"]),
                ("/stream_log", self._handle_stream_log, ["POST"]),
                ("/batch", self._handle_batch, ["POST"]),
                ("/input_schema", self._handle_input_schema, ["GET"]),
                ("/output_schema", self._handle_output_schema, ["GET"]),
                ("/config_schema", self._handle_config_schema, ["GET"]),
                ("/tasks", self._handle_list_tasks, ["GET"]),
                ("/tasks/{task_id}", self._handle_cancel_task, ["DELETE"]),
                ("/upload/{name}", self._handle_upload, ["POST"]),
            ]:
                self._asgi_app.routes.append(Route(path, handler, methods=methods))
            self._asgi_app.routes.append(WebSocketRoute("/ws", self._handle_websocket))

        # Attached protocol sub-apps — tracked for the startup banner and (for
        # A2A) AgentCard url resolution at run() time.
        self._default_routes: bool = p.default_routes
        self._attached_agui: List[str] = []
        self._attached_a2a: List[str] = []
        self._card_urls: List[Any] = []
        self._serving = False
        self._attached_mcp: List[str] = []

    # -----------------------------------------------------------------------
    # Multi-protocol composition — expose AG-UI / A2A / MCP from this server
    # -----------------------------------------------------------------------

    def attach_agui(self, agui: Any, *, path: str = "/agui") -> "KiboFwkRestApp":
        """Expose an AG-UI agent as a native route on this server.

        The AG-UI endpoint shares this app's middleware (e.g. API-key auth),
        OpenAPI docs and lifespan. A CopilotKit frontend points at ``<host><path>``.
        """
        # lazy: AG-UI is an optional extra (kibo_fwk[agui]).
        from kibo_fwk.agui.server import add_agui_route

        add_agui_route(self._asgi_app, agui, path=path)
        self._attached_agui.append(path)
        return self

    def attach_a2a(self, a2a: Any, *, path: str = "/a2a") -> "KiboFwkRestApp":
        """Mount an A2A agent under *path* on this server.

        The agent card is served at ``<path>/.well-known/agent-card.json``; its
        advertised url is ``<base>/<path>/``, where the base is ``KIBO_A2A_RUN_URL``
        or the address of :meth:`run`. Shares this app's middleware.
        """
        if hasattr(a2a, "card_url"):  # any ASGI app can be mounted
            a2a.card_url.mount_path = "/" + path.strip("/")
            self._card_urls.append(a2a.card_url)
        self._asgi_app.mount(path, app=a2a)
        self._attached_a2a.append(path)
        return self

    def attach_mcp(self, mcp: Any, *, path: str = "/mcp") -> "KiboFwkRestApp":
        """Mount an MCP server under *path* on this server.

        Merges the MCP app's lifespan into this app (Starlette does not run a
        mounted sub-app's lifespan), so the MCP session manager starts correctly.
        Raises ``RuntimeError`` once the server has started: it is too late to merge.
        """
        if self._serving:
            raise RuntimeError(
                "attach_mcp() was called after the server started, so the MCP session "
                "manager would never start. Call it before run()."
            )
        mcp_app = mcp.http_app(path="/") if hasattr(mcp, "http_app") else mcp
        self._asgi_app.mount(path, app=mcp_app)
        self._attached_mcp.append(path)

        # Wrap the host lifespan so the MCP app's lifespan runs too.
        prev_lifespan = self._asgi_app.router.lifespan_context

        @contextlib.asynccontextmanager
        async def _merged(app: Any):
            async with mcp_app.router.lifespan_context(mcp_app):
                async with prev_lifespan(app):
                    yield

        self._asgi_app.router.lifespan_context = _merged
        return self

    def _mode_label(self) -> str:
        """Banner label reflecting the protocols this server exposes."""
        parts: List[str] = []
        if self._default_routes:
            parts.append("REST")
        if self._attached_agui:
            parts.append("AG-UI")
        if self._attached_a2a:
            parts.append("A2A")
        if self._attached_mcp:
            parts.append("MCP")
        return f"Agent ({', '.join(parts)})" if parts else "HTTP Agent"

    # -----------------------------------------------------------------------
    # ASGI interface (composition delegation)
    # -----------------------------------------------------------------------

    async def __call__(self, scope, receive, send):
        if scope["type"] != "lifespan":
            await self._asgi_app(scope, receive, send)
            return
        self._serving = True
        try:
            await self._asgi_app(scope, receive, send)
        finally:
            self._serving = False

    @property
    def routes(self):
        return self._asgi_app.routes

    @property
    def state(self):
        return self._asgi_app.state

    def add_route(self, path: str, route, methods=None, name=None, include_in_schema=True):
        self._asgi_app.routes.append(Route(path, route, methods=methods, name=name))

    # -----------------------------------------------------------------------
    # Middleware builder
    # -----------------------------------------------------------------------

    @staticmethod
    def _build_middleware(p: HttpServerParams) -> list:
        return _build_middleware_fn(p)

    # -----------------------------------------------------------------------
    # Decorators (delegate to HandlerRegistry)
    # -----------------------------------------------------------------------

    def entrypoint(
        self,
        func: Optional[Callable] = None,
        *,
        input_schema: Optional[Type[BaseModel]] = None,
        output_schema: Optional[Type[BaseModel]] = None,
        config_schema: Optional[Type[BaseModel]] = None,
    ) -> Callable:
        """Register a function as the main invocation handler.

        Can be used as a plain decorator or with schema arguments::

            @app.entrypoint
            async def invoke(payload, context): ...

            @app.entrypoint(input_schema=MyInput, output_schema=MyOutput)
            async def invoke(payload, context): ...
        """

        def decorator(fn: Callable) -> Callable:
            self._registry.main = fn
            self._registry.input_schema = input_schema
            self._registry.output_schema = output_schema
            self._registry.config_schema = config_schema
            return fn

        if func is not None:
            return decorator(func)
        return decorator

    def ping(self, func: Callable) -> Callable:
        """Register a custom health check handler for ``GET /ping``."""
        self._registry.ping = func
        return func

    def stream_log(self, func: Callable) -> Callable:
        """Register a handler for ``POST /stream_log`` (intermediate steps)."""
        self._registry.stream_log = func
        return func

    def websocket(self, func: Callable) -> Callable:
        """Register a WebSocket handler at ``/ws``."""
        self._registry.websocket = func
        return func

    def upload(self, name: str) -> Callable:
        """Register a multipart/form-data upload handler at ``POST /upload/{name}``."""

        def decorator(fn: Callable) -> Callable:
            self._registry.uploads[name] = fn
            return fn

        return decorator

    def async_task(self, func: Callable) -> Callable:
        """Track async tasks for health status (BUSY while running).

        The wrapped function receives a ``task_id`` keyword argument.
        """
        if not inspect.iscoroutinefunction(func):
            raise ValueError("@async_task requires an async function")

        async def wrapper(*args, context: RequestContext | None = None, **kwargs):
            client_id = context.client_id if context else None
            name = getattr(func, "__name__", "callable")
            task_id = self._tasks.add(name, client_id=client_id)
            asyncio_task = asyncio.current_task()
            self._tasks.set_asyncio_task(task_id, asyncio_task)
            try:
                return await func(*args, context=context, task_id=task_id, **kwargs)
            except asyncio.CancelledError:
                self._log(logging.INFO, "Task cancelled: %s" % task_id, context)
                raise
            finally:
                self._tasks.complete(task_id)

        wrapper.__name__ = getattr(func, "__name__", "wrapper")
        return wrapper

    # -----------------------------------------------------------------------
    # Generic custom route registration
    # -----------------------------------------------------------------------

    def register_route(
        self,
        handler: Callable,
        path: str,
        *,
        methods: Optional[list] = None,
        input_schema: Optional[Type[BaseModel]] = None,
        output_schema: Optional[Type[BaseModel]] = None,
    ) -> None:
        """Register a custom endpoint with optional Pydantic I/O validation.

        The handler receives ``(payload, context)`` and may return:

        * A plain ``dict`` or Pydantic model → JSON response
        * An async/sync generator → SSE stream (``event: data / end``)
        * A Starlette ``Response`` → returned as-is

        Example::

            async def my_handler(payload: MyRequest, context) -> MyResponse:
                return MyResponse(result="ok")

            app.register_route(my_handler, "/predict", input_schema=MyRequest)
        """
        _register_route_fn(
            self,
            handler,
            path,
            methods=methods,
            input_schema=input_schema,
            output_schema=output_schema,
        )

    def route(
        self,
        path: str,
        *,
        methods: Optional[list] = None,
        input_schema: Optional[Type[BaseModel]] = None,
        output_schema: Optional[Type[BaseModel]] = None,
    ) -> Callable:
        """Decorator that registers a custom endpoint.

        Supports JSON responses, SSE streaming (return an async generator),
        and raw Starlette responses::

            @app.route("/predict", input_schema=PredictRequest, output_schema=PredictResponse)
            async def predict(payload: PredictRequest, context) -> PredictResponse:
                return PredictResponse(result="ok")

            @app.route("/stream/tokens", input_schema=StreamRequest)
            async def stream_tokens(payload: StreamRequest, context):
                async def generate():
                    for token in ["Hello", " World"]:
                        yield {"token": token}
                return generate()
        """

        def decorator(fn: Callable) -> Callable:
            self.register_route(
                fn,
                path,
                methods=methods,
                input_schema=input_schema,
                output_schema=output_schema,
            )
            return fn

        return decorator

    # -----------------------------------------------------------------------
    # Backward-compat property
    # -----------------------------------------------------------------------

    @property
    def handlers(self) -> Dict[str, Callable]:
        """Registered handlers dict (backward-compat read-only view)."""
        h: Dict[str, Callable] = {}
        if self._registry.main is not None:
            h["main"] = self._registry.main
        return h

    # -----------------------------------------------------------------------
    # Health status (delegates to HealthManager)
    # -----------------------------------------------------------------------

    async def get_health_status(self) -> HealthStatus:
        """Get current health: forced > custom handler > automatic."""
        return await self._health.status(self._registry.ping)

    def force_health_status(self, status: HealthStatus):
        """Force health status to a fixed value."""
        self._health.force(status)

    def clear_forced_health_status(self):
        """Clear forced status, resume automatic detection."""
        self._health.clear()

    # -----------------------------------------------------------------------
    # Public task-tracking delegates (backward-compatible API)
    # -----------------------------------------------------------------------

    def add_task(self, name: str, client_id: Optional[str] = None) -> str:
        """Register a running task for health tracking."""
        return self._tasks.add(name, client_id=client_id)

    def complete_task(self, task_id: str) -> bool:
        """Mark a task as complete."""
        return self._tasks.complete(task_id)

    def cancel_task(self, task_id: str, client_id: Optional[str] = None) -> bool:
        """Cancel a running task (ownership check included)."""
        return self._tasks.cancel(task_id, client_id=client_id)

    def is_task_cancelled(self, task_id: str) -> bool:
        """Check if a task was explicitly cancelled."""
        return self._tasks.is_cancelled(task_id)

    # -----------------------------------------------------------------------
    # Server startup
    # -----------------------------------------------------------------------

    def run(
        self,
        port: int = 8080,
        host: Optional[str] = None,
        reload: bool = False,
        mtls: Union[bool, MTLSConfig, CertManager] = False,
        server: str = "uvicorn",
        show_banner: bool = True,
        **kwargs,
    ):
        """Start the server with the chosen ASGI server."""
        # Lazy imports: run_asgi depends on the chosen ASGI server (uvicorn/hypercorn),
        # which are optional extras. _resolve_mtls imports cryptography only when mTLS
        # is actually used. Both are deferred to avoid hard dependencies at import time.
        from kibo_fwk.shared.asgi import run_asgi
        from kibo_fwk.shared.tls import _resolve_mtls

        if host is None:
            host = detect_host()

        cert_manager = _resolve_mtls(mtls)
        ssl_kwargs = None
        mtls_banner = ""
        if cert_manager is not None:
            ssl_kwargs = cert_manager.server_ssl_kwargs()
            mtls_banner = str(cert_manager.certs_dir)

        if show_banner:
            print_banner(self._mode_label(), host, port, mtls_info=mtls_banner)

        scheme = "https" if cert_manager is not None else "http"
        base_url = f"{scheme}://{host}:{port}"
        for card_url in self._card_urls:
            card_url.listen_on(scheme, host, port, self.logger)
        self.logger.info("Server ready at %s", base_url)
        self._log_endpoints()

        workers = kwargs.pop("workers", 1)
        needs_import_string = reload or workers > 1

        app_target: Any = self
        if needs_import_string:
            import_string = resolve_import_string(self)
            if import_string is None:
                raise RuntimeError(
                    "Cannot resolve import string for the app. "
                    "When using workers > 1 or reload=True, the app variable "
                    "must be defined at module level."
                )
            app_target = import_string

        run_asgi(
            app_target,
            host=host,
            port=port,
            server=server,
            reload=reload,
            workers=workers,
            ssl_kwargs=ssl_kwargs,
            debug=self.debug,
            **kwargs,
        )

    # -----------------------------------------------------------------------
    # Startup info
    # -----------------------------------------------------------------------

    def _log_endpoints(self) -> None:
        _log_endpoints_fn(self)

    # -----------------------------------------------------------------------
    # Internal logging helper
    # -----------------------------------------------------------------------

    def _log(
        self,
        level: int,
        message: str,
        context: RequestContext | None = None,
        llm_usage: LLMUsage | None = None,
        **kwargs,
    ):
        """Log with request-context fields and optional LLM usage data."""
        extra: dict[str, Any] = {}
        if context:
            extra["request_id"] = context.request_id
            if context.session_id:
                extra["session_id"] = context.session_id
            if context.client_id:
                extra["client_id"] = context.client_id
        if llm_usage is not None:
            extra["llm_usage"] = llm_usage
        self.logger.log(level, message, extra=extra, **kwargs)

    # -----------------------------------------------------------------------
    # Route handlers
    # -----------------------------------------------------------------------

    async def _handle_invoke(self, request):
        """POST /invoke."""
        return await _handle_invoke_fn(self, request)

    async def _handle_stream(self, request):
        """POST /stream."""
        return await _handle_stream_fn(self, request)

    async def _handle_stream_log(self, request):
        """POST /stream_log."""
        return await _handle_stream_log_fn(self, request)

    async def _handle_batch(self, request):
        """POST /batch."""
        return await _handle_batch_fn(self, request)

    def _handle_input_schema(self, request):
        """GET /input_schema."""
        return _handle_input_schema_fn(self, request)

    def _handle_output_schema(self, request):
        """GET /output_schema."""
        return _handle_output_schema_fn(self, request)

    def _handle_config_schema(self, request):
        """GET /config_schema."""
        return _handle_config_schema_fn(self, request)

    async def _handle_ping(self, request):
        """GET /ping."""
        return await _handle_ping_fn(self, request)

    def _handle_list_tasks(self, request):
        """GET /tasks."""
        return _handle_list_tasks_fn(self, request)

    async def _handle_cancel_task(self, request):
        """DELETE /tasks/{task_id}."""
        return _handle_cancel_task_fn(self, request)

    async def _handle_upload(self, request):
        """POST /upload/{name}."""
        return await _handle_upload_fn(self, request)

    async def _handle_websocket(self, websocket: WebSocket):
        """WS /ws."""
        return await _handle_websocket_fn(self, websocket)
