"""KiboFwkAgentA2A - Agent-to-Agent protocol server wrapper.

Wraps the official a2a-sdk to simplify A2A server setup.
Install with: uv add "kibo_fwk[a2a]"

Example:
    from kibo_fwk.a2a import A2AServerParams
    from kibo_fwk.a2a.server import KiboFwkAgentA2A, AgentExecutor, AgentSkill

    app = KiboFwkAgentA2A(A2AServerParams(
        name="My Agent",
        description="A simple A2A agent",
        skills=[
            AgentSkill(
                id="greet",
                name="Greet",
                description="Greets the user",
                tags=["greeting"],
                input_modes=["text/plain"],
                output_modes=["text/plain"],
            )
        ],
    ))

    @app.executor
    class MyAgent(AgentExecutor):
        async def execute(self, context, event_queue):
            from kibo_fwk.a2a import new_text_message
            msg = context.get_user_input()
            await event_queue.enqueue_event(new_text_message(f"Hello: {msg}"))

        async def cancel(self, context, event_queue):
            raise NotImplementedError

    app.run()
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Dict, Optional, Type, TypeVar, Union

try:
    # --- Re-export all public symbols from a2a-sdk server subpackages ---
    # This ensures kibo_fwk.a2a.server is never more limited than the SDK itself.
    from a2a.server.agent_execution import *  # noqa: F401, F403
    from a2a.server.routes import *  # noqa: F401, F403
    from a2a.server.request_handlers import *  # noqa: F401, F403
    from a2a.server.tasks import *  # noqa: F401, F403
    from a2a.server.events import *  # noqa: F401, F403
    from a2a.server.context import *  # noqa: F401, F403
    from a2a.types import *  # noqa: F401, F403

    # Explicit imports used internally by KiboFwkAgentA2A
    from a2a.server.agent_execution import AgentExecutor
    from a2a.server.request_handlers import DefaultRequestHandler
    from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
    from a2a.server.tasks import (
        BasePushNotificationSender,
        InMemoryPushNotificationConfigStore,
        InMemoryTaskStore,
    )
    from a2a.types import (
        AgentCapabilities,
        AgentCard,
        AgentInterface,
        SecurityRequirement,
        StringList,
    )
except ModuleNotFoundError as exc:
    raise ImportError(
        "A2A support requires optional dependencies. "
        "Install with: uv sync --extra a2a "
        "(or pip install 'kibo_fwk[a2a]')."
    ) from exc

from starlette.applications import Starlette
from starlette.middleware import Middleware

from kibo_fwk.a2a.config import A2AServerConfig
from kibo_fwk.a2a.schema import A2AServerParams
from kibo_fwk.settings.compat import getenv_compat
from kibo_fwk.shared.logger import create_logger
from kibo_fwk.shared.banner import print_banner, resolve_import_string
from kibo_fwk.shared.middleware import ApiKeyMiddleware
from kibo_fwk.shared.tls import CertManager, MTLSConfig

# KiboFwkAgentA2A is always exported; SDK symbols are available by name
# but not included in __all__ (use explicit imports for SDK types).
__all__ = [
    "KiboFwkAgentA2A",
]

_T = TypeVar("_T", bound=Type[AgentExecutor])


class KiboFwkAgentA2A:
    """A2A protocol server wrapper.

    Simplifies the boilerplate of creating AgentCard, TaskStore,
    RequestHandler, and the Starlette routes (A2A 1.0, JSON-RPC).

    All constructor parameters are grouped into :class:`A2AServerParams`.

    Example::

        app = KiboFwkAgentA2A(A2AServerParams(
            name="My Agent",
            description="Answers questions",
            api_keys={"sk-key": "web-app"},
        ))

    Security:
        The ``security`` and ``security_schemes`` fields are declared
        on the ``AgentCard`` so clients can discover which auth mechanisms
        are required. Server-side enforcement must be done via Starlette
        middleware (e.g. ``ApiKeyMiddleware``) passed in ``middleware``.
    """

    def __init__(self, params: A2AServerParams):
        self._name = params.name
        self._description = params.description
        self._version = params.version
        self._skills = params.skills
        self._url = params.url
        self._capabilities = params.capabilities or AgentCapabilities()
        self._streaming = params.streaming
        self._push_notifications = params.push_notifications
        self._push_httpx: Any = None  # kept alive for the push sender
        self._default_input_modes = params.default_input_modes
        self._default_output_modes = params.default_output_modes
        self._security = params.security
        self._security_schemes = params.security_schemes
        self._middleware = list(params.middleware or [])
        if params.api_keys:
            self._middleware.insert(0, Middleware(ApiKeyMiddleware, api_keys=params.api_keys))
        self._executor_cls: Optional[Type[AgentExecutor]] = None
        self._asgi_app: Optional[Any] = None
        self._app_lock = asyncio.Lock()
        self._run_url: str = ""
        self._run_task_store: Any = None
        self.logger = create_logger("kibo_fwk.a2a")

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        """ASGI interface — allows uvicorn to use the instance directly.

        Workers (fork/spawn/reload) resolve the import string to this
        instance.  The internal Starlette app is built lazily on the
        first request if it wasn't already built by :meth:`run`.

        Uses double-checked locking to avoid a race condition when
        multiple concurrent requests arrive before the app is built.
        """
        if self._asgi_app is None:
            async with self._app_lock:
                if self._asgi_app is None:
                    url = (
                        self._run_url
                        or getenv_compat("KIBO_A2A_RUN_URL")
                        or None
                        or A2AServerConfig().run_url
                    )
                    self._asgi_app = self._build_app(
                        url,
                        task_store=self._run_task_store,
                    )
        await self._asgi_app(scope, receive, send)

    def executor(self, cls: _T) -> _T:
        """Register an AgentExecutor subclass.

        The decorator preserves the original class type so IDE
        autocompletion and type-checking work transparently.

        .. important::

            The class **must not require mandatory constructor arguments**.
            The framework instantiates it internally via ``cls()`` (no args).
            If you need to inject dependencies, use class attributes,
            module-level state, or override ``__init__`` with defaults only.

        Usage::

            @app.executor
            class MyAgent(AgentExecutor):
                async def execute(self, context, event_queue): ...
                async def cancel(self, context, event_queue): ...
        """
        if not (isinstance(cls, type) and issubclass(cls, AgentExecutor)):
            raise ValueError("@executor requires a subclass of AgentExecutor")
        self._executor_cls = cls
        return cls

    def _build_app(self, url: str, *, task_store: Any = None) -> Any:
        """Build the ASGI application (AgentCard + handler + Starlette app).

        Args:
            url: The public URL to advertise in the AgentCard.
            task_store: Optional shared ``TaskStore`` instance.  When
                ``None``, an ``InMemoryTaskStore`` is created (suitable
                for single-process deployments only).

        Returns:
            A Starlette ASGI application ready to be served.
        """
        # 1. Guard clause
        if self._executor_cls is None:
            raise RuntimeError(
                "No executor registered. Use @app.executor on an AgentExecutor subclass."
            )

        # 2. Default task store
        task_store = task_store or InMemoryTaskStore()

        # 2b. Capabilities — fold in the streaming / push_notifications flags so
        # the AgentCard advertises them (clients discover them there).
        capabilities = AgentCapabilities()
        capabilities.CopyFrom(self._capabilities)
        if self._streaming:
            capabilities.streaming = True
        if self._push_notifications:
            capabilities.push_notifications = True

        # 3. Base card kwargs
        card_kwargs: Dict[str, Any] = {
            "name": self._name,
            "description": self._description,
            "supported_interfaces": [
                AgentInterface(url=url, protocol_binding="JSONRPC", protocol_version="1.0")
            ],
            "version": self._version,
            "skills": self._skills,
            "capabilities": capabilities,
            "default_input_modes": self._default_input_modes,
            "default_output_modes": self._default_output_modes,
        }

        # 4. Optional fields — filter out None values
        optionals = {
            "security_requirements": [
                SecurityRequirement(
                    schemes={name: StringList(list=scopes) for name, scopes in entry.items()}
                )
                for entry in self._security or []
            ],
            "security_schemes": self._security_schemes,
        }
        card_kwargs.update({k: v for k, v in optionals.items() if v})

        agent_card = AgentCard(**card_kwargs)

        handler_kwargs: Dict[str, Any] = {
            "agent_executor": self._executor_cls(),
            "task_store": task_store,
            "agent_card": agent_card,
        }
        # Push notifications: wire an in-memory config store + sender so clients
        # can register a webhook for long-running tasks.
        if self._push_notifications:
            import httpx  # core dep

            store = InMemoryPushNotificationConfigStore()
            self._push_httpx = httpx.AsyncClient()
            handler_kwargs["push_config_store"] = store
            handler_kwargs["push_sender"] = BasePushNotificationSender(self._push_httpx, store)

        request_handler = DefaultRequestHandler(**handler_kwargs)

        # 5. Public card and JSON-RPC at the root
        return Starlette(
            routes=[
                *create_agent_card_routes(agent_card),
                *create_jsonrpc_routes(request_handler, "/"),
            ],
            middleware=self._middleware,
        )

    def run(
        self,
        host: str = "",
        port: int = 0,
        reload: bool = False,
        mtls: Union[bool, MTLSConfig, CertManager] = False,
        server: str = "",
        *,
        task_store: Any = None,
        config: Optional[A2AServerConfig] = None,
        show_banner: bool = True,
        **kwargs,
    ):
        """Start the A2A server with the chosen ASGI server.

        Args:
            host: Host to bind (default: 0.0.0.0).
            port: Port to listen on (default: 8000).
            reload: Enable auto-reload on code changes (default: False).
            mtls: Enable mutual TLS. Pass ``True`` for auto-generated
                certificates, or an ``MTLSConfig`` for custom paths.
            server: ASGI server to use: ``"uvicorn"`` (default) or
                ``"hypercorn"``.  The chosen server must be installed.
            task_store: Optional shared ``TaskStore`` (e.g. Redis-backed).
                When ``None``, an in-memory store is created.  **Note:**
                ``InMemoryTaskStore`` is single-process only — tasks are
                not shared across workers.  For multi-worker deployments,
                provide a shared implementation.
            config: Settings object (reads env / .env automatically).
        """
        # Lazy imports: run_asgi depends on the chosen ASGI server (uvicorn/hypercorn),
        # which are optional extras. _resolve_mtls imports cryptography only when mTLS
        # is actually used. Both are deferred to avoid hard dependencies at import time.
        from kibo_fwk.shared.asgi import run_asgi
        from kibo_fwk.shared.tls import _resolve_mtls

        cfg = config or A2AServerConfig()
        host = host or cfg.host
        port = port or cfg.port
        reload = reload or cfg.reload
        server = server or cfg.server

        if self._executor_cls is None:
            raise RuntimeError(
                "No executor registered. Use @app.executor on an AgentExecutor subclass."
            )

        cert_manager = _resolve_mtls(mtls)
        ssl_kwargs = None
        mtls_banner = ""
        if cert_manager is not None:
            ssl_kwargs = cert_manager.server_ssl_kwargs()
            mtls_banner = str(cert_manager.certs_dir)

        scheme = "https" if cert_manager is not None else "http"
        url = self._url or f"{scheme}://localhost:{port}"

        # Store config so __call__ can lazily rebuild in reload/spawn workers.
        # Publish the URL via env so forked/re-imported workers inherit it.
        self._run_url = url
        os.environ["KIBO_A2A_RUN_URL"] = url
        self._run_task_store = task_store
        self._asgi_app = self._build_app(url, task_store=task_store)

        if show_banner:
            print_banner("A2A Agent", host, port, mtls_info=mtls_banner)

        self.logger.info("Server ready at %s", url)
        self.logger.info("Agent Card: %s/.well-known/agent-card.json", url)
        skill_names = ", ".join(s.name for s in self._skills) if self._skills else "(none)"
        self.logger.info("Skills: %s", skill_names)

        workers = kwargs.pop("workers", 1)
        if workers > 1 and task_store is None:
            self.logger.warning(
                "Running with workers=%d but no shared task_store provided. "
                "InMemoryTaskStore is single-process only — tasks will NOT be "
                "shared across workers. Consider providing a Redis-backed "
                "TaskStore for multi-worker deployments.",
                workers,
            )
        needs_import_string = reload or workers > 1

        # The instance itself implements __call__ (ASGI protocol),
        # so workers can import it directly — no ._built_app indirection.
        app_target: Any = self
        if needs_import_string:
            import_string = resolve_import_string(self)
            if import_string is None:
                raise RuntimeError(
                    "Cannot resolve import string for the app. "
                    "When using workers > 1 or reload=True, the app variable "
                    "must be defined at module level. "
                    "Example: uvicorn examples.a2a_server_example:app --workers 2"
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
