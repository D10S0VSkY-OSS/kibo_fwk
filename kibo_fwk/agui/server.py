"""KiboFwkAgui - AG-UI (Agent-User Interaction) protocol server wrapper.

Exposes a Kibo agent over the open `AG-UI protocol <https://ag-ui.com>`_ so
that any AG-UI-compatible frontend — notably **CopilotKit** — can stream from
it. Wraps the official ``ag-ui-protocol`` SDK to remove boilerplate.

Install with: ``uv add "kibo_fwk[agui]"``

Example::

    from kibo_fwk.agui import AguiServerParams, RunAgentInput
    from kibo_fwk.agui.server import KiboFwkAgui

    app = KiboFwkAgui(AguiServerParams(name="My Agent"))

    @app.agent
    async def run(run_input: RunAgentInput, context):
        # Yield plain text deltas (auto-translated to TEXT_MESSAGE_* events)…
        for token in ("Hello", " ", "world"):
            yield token
        # …or yield AG-UI events directly for full control (passthrough).

    app.run()

The handler is an **async generator** ``(run_input, context)`` — ``context``
is optional. Each yielded value is either a plain text delta (``str`` / dict)
or an ``ag_ui.core`` event object. The server frames the run with
``RUN_STARTED`` / ``RUN_FINISHED`` and reports failures as ``RUN_ERROR``.
"""

from __future__ import annotations

import asyncio
import inspect
from typing import Any, AsyncIterator, Callable, Optional, Union

try:
    from ag_ui.core import (
        RunAgentInput,
        RunErrorEvent,
        RunFinishedEvent,
        RunStartedEvent,
        TextMessageContentEvent,
        TextMessageEndEvent,
        TextMessageStartEvent,
    )
    from ag_ui.encoder import EventEncoder
except ModuleNotFoundError as exc:
    raise ImportError(
        "AG-UI support requires optional dependencies. "
        'Install with: uv add "kibo_fwk[agui]" '
        "(or pip install 'kibo_fwk[agui]')."
    ) from exc

from fastapi import FastAPI, Request
from starlette.responses import Response, StreamingResponse

from kibo_fwk.agui.config import AguiServerConfig
from kibo_fwk.agui.schema import AguiServerParams
from kibo_fwk.agui.translator import extract_text, is_passthrough
from kibo_fwk.schemas.streaming import SSE_HEADERS
from kibo_fwk.shared.banner import print_banner, resolve_import_string
from kibo_fwk.shared.logger import create_logger
from kibo_fwk.shared.middleware import ApiKeyMiddleware, Middleware
from kibo_fwk.shared.tls import CertManager, MTLSConfig

# Import RequestContext lazily-friendly (it is a core, always-present entity).
from kibo_fwk.shared.entities import RequestContext

__all__ = ["KiboFwkAgui", "add_agui_route", "mount_agui"]

AgentHandler = Callable[..., AsyncIterator[Any]]


def add_agui_route(parent_app: Any, agui: "KiboFwkAgui", *, path: str = "/copilotkit") -> None:
    """Register the AG-UI endpoint as a **native route** on a FastAPI app.

    The idiomatic way to add AG-UI to an existing FastAPI service: the endpoint
    becomes a first-class route of *parent_app* (shares its ``/docs``,
    middleware and lifespan) at exactly *path* — no sub-application nesting.
    A CopilotKit frontend points its ``CopilotRuntime`` + ``HttpAgent`` (Node)
    at ``<host><path>``.

    Auth/middleware are the parent app's responsibility here (the agui's own
    ``api_keys`` apply only to the standalone app / :func:`mount_agui`).

    Example::

        from fastapi import FastAPI
        from kibo_fwk.agui import KiboFwkAgui, AguiServerParams, add_agui_route

        api = FastAPI()
        agui = KiboFwkAgui(AguiServerParams(name="My Agent"))

        @agui.agent
        async def run(run_input, context):
            yield "Hello from an embedded AG-UI route"

        add_agui_route(api, agui, path="/copilotkit")
    """
    parent_app.add_api_route(path, agui._make_endpoint(), methods=["POST"])


def mount_agui(parent_app: Any, agui: "KiboFwkAgui", *, path: str = "/copilotkit") -> None:
    """Mount the :class:`KiboFwkAgui` app as an **isolated sub-application**.

    Use this when you want the agui app's own middleware (e.g. ``api_keys``) and
    a separate ASGI lifecycle, or when the parent is plain Starlette. For a
    FastAPI service, prefer :func:`add_agui_route` (native route, shared docs).

    Note: mounting nests the app under *path*; the endpoint resolves at
    ``<path>/`` (Starlette mount semantics).
    """
    parent_app.mount(path, app=agui.to_asgi())


class KiboFwkAgui:
    """AG-UI protocol server wrapper.

    Builds a single-route **FastAPI** application that accepts a
    ``RunAgentInput`` payload and streams back AG-UI events over SSE — the same
    ASGI engine as :class:`~kibo_fwk.http.application.server.KiboFwkRestApp`,
    so the protocol is abstracted from the user. All constructor parameters are
    grouped into :class:`AguiServerParams`.
    """

    def __init__(self, params: Optional[AguiServerParams] = None):
        p = params or AguiServerParams()
        self._name = p.name
        self._description = p.description
        self._path = p.path or "/"
        self._middleware = list(p.middleware or [])
        if p.api_keys:
            self._middleware.insert(0, Middleware(ApiKeyMiddleware, api_keys=p.api_keys))
        self._handler: Optional[AgentHandler] = None
        self._asgi_app: Optional[Any] = None
        self._app_lock = asyncio.Lock()
        self.logger = create_logger("kibo_fwk.agui")

    # -- ASGI interface ------------------------------------------------------

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        """ASGI interface — lets uvicorn use the instance directly.

        The internal FastAPI app is built lazily on the first request
        (double-checked locking) if it wasn't built by :meth:`run`.
        """
        if self._asgi_app is None:
            async with self._app_lock:
                if self._asgi_app is None:
                    self._asgi_app = self._build_app()
        await self._asgi_app(scope, receive, send)

    # -- registration --------------------------------------------------------

    def agent(self, fn: AgentHandler) -> AgentHandler:
        """Register the async-generator handler that drives a run.

        Usage::

            @app.agent
            async def run(run_input, context):
                yield "Hello"
        """
        if not inspect.isasyncgenfunction(fn):
            raise ValueError(
                "@agent requires an async generator function (use `async def` with `yield`)."
            )
        self._handler = fn
        return fn

    # -- request handling ----------------------------------------------------

    def _build_context(self, request: Request, run_input: RunAgentInput) -> RequestContext:
        """Build a :class:`RequestContext` from the request and run input."""
        state = request.scope.get("state", {})
        return RequestContext(
            request_id=run_input.run_id or "",
            session_id=run_input.thread_id,
            client_id=state.get("client_id"),
            headers=dict(request.headers),
            request=request,
            user_email=state.get("user_email"),
            oauth_claims=state.get("oauth_claims"),
        )

    def _invoke_handler(
        self, run_input: RunAgentInput, context: RequestContext
    ) -> AsyncIterator[Any]:
        """Call the registered handler, passing context only when accepted."""
        handler = self._handler
        assert handler is not None  # guarded by caller
        takes_context = len(inspect.signature(handler).parameters) >= 2
        return handler(run_input, context) if takes_context else handler(run_input)

    def _make_endpoint(self) -> Callable[..., Any]:
        """Return the FastAPI route handler (typed body → streamed SSE).

        Shared by the standalone app (:meth:`_build_app`) and by
        :func:`add_agui_route` so an existing FastAPI service can register the
        AG-UI endpoint as a first-class route.
        """
        if self._handler is None:
            raise RuntimeError(
                "No agent registered. Use @app.agent on an async generator function."
            )

        async def agui_endpoint(input_data: RunAgentInput, request: Request) -> Response:
            return await self._run(input_data, request)

        return agui_endpoint

    async def _run(self, run_input: RunAgentInput, request: Request) -> Response:
        """Stream AG-UI events over SSE for a validated RunAgentInput.

        ``run_input`` is parsed and validated by FastAPI from the request body
        (a malformed body yields a 422 automatically).
        """
        encoder = EventEncoder(accept=request.headers.get("accept"))
        context = self._build_context(request, run_input)
        gen = self._invoke_handler(run_input, context)

        async def _stream() -> AsyncIterator[bytes]:
            message_id = f"{run_input.run_id or 'run'}-msg"
            text_open = False
            yield encoder.encode(
                RunStartedEvent(thread_id=run_input.thread_id, run_id=run_input.run_id)
            ).encode("utf-8")
            try:
                async for chunk in gen:
                    if is_passthrough(chunk):
                        if text_open:
                            yield encoder.encode(TextMessageEndEvent(message_id=message_id)).encode(
                                "utf-8"
                            )
                            text_open = False
                        yield encoder.encode(chunk).encode("utf-8")
                        continue
                    text = extract_text(chunk)
                    if not text:
                        continue
                    if not text_open:
                        yield encoder.encode(
                            TextMessageStartEvent(message_id=message_id, role="assistant")
                        ).encode("utf-8")
                        text_open = True
                    yield encoder.encode(
                        TextMessageContentEvent(message_id=message_id, delta=text)
                    ).encode("utf-8")
                if text_open:
                    yield encoder.encode(TextMessageEndEvent(message_id=message_id)).encode("utf-8")
                yield encoder.encode(
                    RunFinishedEvent(thread_id=run_input.thread_id, run_id=run_input.run_id)
                ).encode("utf-8")
            except Exception as exc:  # noqa: BLE001 — surfaced as RUN_ERROR
                if text_open:
                    yield encoder.encode(TextMessageEndEvent(message_id=message_id)).encode("utf-8")
                self.logger.exception("AG-UI run failed")
                yield encoder.encode(RunErrorEvent(message=str(exc))).encode("utf-8")

        return StreamingResponse(
            _stream(), media_type=encoder.get_content_type(), headers=SSE_HEADERS
        )

    # -- build ---------------------------------------------------------------

    def _build_app(self) -> FastAPI:
        """Build the single-route FastAPI application.

        The endpoint declares ``RunAgentInput`` as a typed body so FastAPI
        validates it (422 on malformed input) and documents it under ``/docs``.
        """
        if self._handler is None:
            raise RuntimeError(
                "No agent registered. Use @app.agent on an async generator function."
            )
        app = FastAPI(
            title=self._name,
            description=self._description or "AG-UI protocol endpoint",
            middleware=self._middleware or None,
        )
        app.add_api_route(self._path, self._make_endpoint(), methods=["POST"])
        return app

    def to_asgi(self) -> FastAPI:
        """Return the FastAPI ASGI app (built on first call)."""
        if self._asgi_app is None:
            self._asgi_app = self._build_app()
        return self._asgi_app

    # -- run -----------------------------------------------------------------

    def run(
        self,
        host: str = "",
        port: int = 0,
        reload: bool = False,
        mtls: Union[bool, MTLSConfig, CertManager] = False,
        server: str = "",
        *,
        config: Optional[AguiServerConfig] = None,
        show_banner: bool = True,
        **kwargs: Any,
    ) -> None:
        """Start the AG-UI server with the chosen ASGI server.

        Args:
            host: Host to bind (default from config / ``127.0.0.1``).
            port: Port to listen on (default from config / ``8000``).
            reload: Enable auto-reload on code changes.
            mtls: Enable mutual TLS (``True`` for auto-generated certs, or an
                ``MTLSConfig`` for custom paths).
            server: ``"uvicorn"`` (default) or ``"hypercorn"``.
            config: Settings object (reads env / .env automatically).
        """
        # Lazy imports: run_asgi depends on the chosen ASGI server (optional
        # extra); _resolve_mtls imports cryptography only when mTLS is used.
        from kibo_fwk.shared.asgi import run_asgi
        from kibo_fwk.shared.tls import _resolve_mtls

        if self._handler is None:
            raise RuntimeError(
                "No agent registered. Use @app.agent on an async generator function."
            )

        cfg = config or AguiServerConfig()
        host = host or cfg.host
        port = port or cfg.port
        reload = reload or cfg.reload
        server = server or cfg.server

        cert_manager = _resolve_mtls(mtls)
        ssl_kwargs = None
        mtls_banner = ""
        if cert_manager is not None:
            ssl_kwargs = cert_manager.server_ssl_kwargs()
            mtls_banner = str(cert_manager.certs_dir)

        self._asgi_app = self._build_app()

        if show_banner:
            print_banner("AG-UI Agent", host, port, mtls_info=mtls_banner)

        scheme = "https" if cert_manager is not None else "http"
        self.logger.info("Server ready at %s://%s:%d%s", scheme, host, port, self._path)

        workers = kwargs.pop("workers", 1)
        needs_import_string = reload or workers > 1
        app_target: Any = self
        if needs_import_string:
            import_string = resolve_import_string(self)
            if import_string is None:
                raise RuntimeError(
                    "Cannot resolve import string for the app. When using "
                    "workers > 1 or reload=True, the app variable must be "
                    "defined at module level. "
                    "Example: uvicorn examples.agui_server_example:app --workers 2"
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
            debug=False,
            **kwargs,
        )
