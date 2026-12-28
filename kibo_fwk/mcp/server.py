"""KiboFwkMcp - MCP server wrapper using FastMCP.

Wraps FastMCP (https://github.com/PrefectHQ/fastmcp) to simplify MCP server setup.
Install with: uv add "kibo_fwk[mcp]"

Example:
    from kibo_fwk import KiboFwkMcp

    app = KiboFwkMcp(name="My MCP Server")

    @app.tool()
    def search(query: str) -> str:
        \"\"\"Search for something.\"\"\"
        return f"Results for {query}"

    @app.resource("config://app")
    def get_config() -> str:
        return "config data"

    app.run()

Example with OAuth:
    from fastmcp.server.auth import OAuthProvider
    from kibo_fwk import KiboFwkMcp

    auth = OAuthProvider(...)
    app = KiboFwkMcp(name="Secured MCP", auth=auth)

Example with static bearer token:
    from fastmcp.server.auth import StaticTokenVerifier, RemoteAuthProvider
    from kibo_fwk import KiboFwkMcp

    verifier = StaticTokenVerifier("my-secret-token")
    auth = RemoteAuthProvider(
        issuer_url="https://auth.example.com",
        token_verifier=verifier,
    )
    app = KiboFwkMcp(name="Token MCP", auth=auth)
"""

from __future__ import annotations

from typing import Any, Optional, Union

try:
    import fastmcp
    from fastmcp import FastMCP
    from fastmcp.tools import Tool
except ModuleNotFoundError as exc:
    raise ImportError(
        'MCP support requires optional dependencies. Install with: uv add "kibo-fwk[mcp]".'
    ) from exc

from kibo_fwk.mcp.config import McpServerConfig
from kibo_fwk.mcp.elicitation import ElicitHint
from kibo_fwk.mcp.features import McpFeatures
from kibo_fwk.mcp.schema import McpServerParams
from kibo_fwk.shared.logger import create_logger
from kibo_fwk.shared.banner import print_banner
from kibo_fwk.shared.tls import CertManager, MTLSConfig
from starlette.middleware import Middleware
from kibo_fwk.shared.middleware import ApiKeyMiddleware

__all__ = ["KiboFwkMcp"]


class KiboFwkMcp(McpFeatures):
    """MCP server wrapper around FastMCP.

    Tools, resources and prompts delegate to FastMCP; skills and events are in ``McpFeatures``.

    Security:
        Pass an ``auth`` provider to enable authentication. FastMCP supports:
        - ``OAuthProvider`` - full OAuth 2.0 Authorization Server with PKCE
        - ``RemoteAuthProvider`` - token verification against external AS
        - ``StaticTokenVerifier`` - simple static token validation
        - ``JWTVerifier`` - JWT verification with JWKS
        - Pre-built providers: Auth0, Azure, Google, GitHub, etc.

        Per-tool authorization via ``@app.tool(auth=require_scopes("scope"))``.
    """

    def __init__(
        self,
        name: Union[str, McpServerParams] = "",
        auth: Optional[Any] = None,
        api_keys: Optional[dict] = None,
        transforms: Optional[list[Any]] = None,
        *,
        params: Optional[McpServerParams] = None,
        **kwargs,
    ):
        if isinstance(name, McpServerParams):
            if params is not None:
                raise TypeError("pass McpServerParams once: positionally or as params=")
            name, params = "", name
        p = params
        name = (p.name if p else None) or name
        auth = (p.auth if p else None) or auth
        api_keys = (p.api_keys if p else None) or api_keys
        transforms = (p.transforms if p else None) or transforms
        init_kwargs = {
            **kwargs,
            **{k: v for k, v in {"auth": auth, "transforms": transforms}.items() if v is not None},
        }
        self._mcp = FastMCP(name, **init_kwargs)
        self._api_keys = api_keys
        self.logger = create_logger("kibo_fwk.mcp")
        self._mcp.add_middleware(ElicitHint(self.logger))

    def tool(self, *args, **kwargs):
        """Register an MCP tool. Delegates to FastMCP.tool().

        Supports ``auth`` parameter for per-tool authorization:
            @app.tool(auth=require_scopes("read"))
            def my_tool(query: str) -> str: ...
        """
        return self._mcp.tool(*args, **kwargs)

    def resource(self, *args, **kwargs):
        """Register an MCP resource. Delegates to FastMCP.resource()."""
        return self._mcp.resource(*args, **kwargs)

    def prompt(self, *args, **kwargs):
        """Register an MCP prompt. Delegates to FastMCP.prompt()."""
        return self._mcp.prompt(*args, **kwargs)

    def custom_route(self, path: str, methods: list[str], **kwargs):
        """Register a plain HTTP route alongside the MCP transport.

        Useful for ``/health``, readiness probes, or any sidecar endpoint
        the platform expects (Kubernetes, ELBs). The handler must be an
        async callable accepting a ``starlette.requests.Request`` and
        returning a ``starlette.responses.Response``.

        Delegates to FastMCP's ``custom_route``. Routes are only exposed
        when the server runs in an HTTP transport (``streamable-http``,
        ``sse``, ``http``) — not in ``stdio`` mode.

        Example::

            from starlette.responses import JSONResponse

            @app.custom_route("/health", methods=["GET"])
            async def health(_request):
                return JSONResponse({"status": "ok"})
        """
        return self._mcp.custom_route(path, methods=methods, **kwargs)

    def http_app(self, path: str = "/", transport: str = "http", **kwargs):
        """Return the MCP server as a mountable ASGI (Starlette) app.

        Use this to mount the MCP server inside another ASGI app (e.g.
        ``KiboFwkRestApp.attach_mcp``). The returned app carries its own
        lifespan, which the **host app must run** (Starlette does not run the
        lifespan of mounted sub-apps automatically).
        """
        return self._mcp.http_app(path=path, transport=transport, **kwargs)

    def _log_tools(self) -> None:
        """Log registered MCP tools on startup."""
        # Private FastMCP attributes: if they move, say so instead of "(none)".
        provider = getattr(self._mcp, "_local_provider", None)
        components = getattr(provider, "_components", None)
        if components is None:
            names = "(unknown)"
        else:
            tools = {c.name for c in components.values() if isinstance(c, Tool)}
            names = ", ".join(sorted(tools)) or "(none)"
        self.logger.info("Tools: %s", names)

    def run(
        self,
        host: str = "",
        port: int = 0,
        transport: str = "",
        reload: Optional[bool] = None,
        mtls: Union[bool, MTLSConfig, CertManager] = False,
        *,
        config: Optional[McpServerConfig] = None,
        show_banner: bool = True,
        path: str = "",
        **kwargs,
    ):
        """Start the MCP server.

        Args:
            host: Host to bind (default: 0.0.0.0).
            port: Port to listen on (default: 8000).
            transport: MCP transport (default: ``streamable-http`` — modern
                MCP transport on ``/mcp``). Legacy options: ``sse`` (on ``/sse``),
                ``http``, ``stdio``.
            reload: Enable auto-reload on code changes (default: False).
            mtls: Enable mutual TLS. Pass ``True`` for auto-generated
                certificates, or an ``MTLSConfig`` for custom paths.
            config: Settings object (reads env / .env automatically; supports
                both ``KIBO_MCP_*`` and ``FASTMCP_*`` env-var prefixes,
                with ``KIBO_MCP_*`` winning).
            path: Override the mount path. If empty, the path implied by
                ``transport`` is used (``/mcp`` for streamable-http,
                ``/sse`` for sse) — itself overridable via
                ``KIBO_MCP_STREAMABLE_HTTP_PATH`` / ``KIBO_MCP_SSE_PATH``.
        """
        from kibo_fwk.shared.tls import _resolve_mtls

        cfg = config or McpServerConfig()
        host = host or cfg.host
        port = port or cfg.port
        transport = transport or cfg.transport
        reload = cfg.reload if reload is None else reload
        path = path or cfg.effective_path()

        self._sync_fastmcp_settings(cfg)

        cert_manager = _resolve_mtls(mtls)
        mtls_banner = ""
        if cert_manager is not None:
            # FastMCP 4 takes the uvicorn TLS options in ``uvicorn_config``.
            kwargs.setdefault("uvicorn_config", {}).update(cert_manager.server_ssl_kwargs())
            mtls_banner = str(cert_manager.certs_dir)

        if show_banner:
            print_banner(f"MCP Server ({transport})", host, port, mtls_info=mtls_banner)

        scheme = "https" if cert_manager is not None else "http"
        base_url = f"{scheme}://{host}:{port}{path}" if path else f"{scheme}://{host}:{port}"
        self.logger.info("Server ready at %s (transport=%s)", base_url, transport)
        self._log_tools()

        # ApiKeyMiddleware first (auth runs early), then the middleware from kwargs.
        middleware_list: list = []
        if self._api_keys:
            middleware_list.append(Middleware(ApiKeyMiddleware, api_keys=self._api_keys))
        user_middleware = kwargs.pop("middleware", None)
        if user_middleware is not None:
            if not isinstance(user_middleware, list):
                user_middleware = [user_middleware]
            middleware_list.extend(user_middleware)

        run_kwargs: dict = {**kwargs}
        if middleware_list:
            run_kwargs["middleware"] = middleware_list
        if reload:
            run_kwargs["reload"] = True
        if path and transport in ("sse", "http", "streamable-http"):
            run_kwargs.setdefault("path", path)

        from typing import Literal, cast

        allowed = {"stdio", "http", "sse", "streamable-http"}
        if transport not in allowed:
            raise ValueError(f"Unknown transport: {transport}")
        TTransport = Literal["stdio", "http", "sse", "streamable-http"]

        if transport == "stdio":
            run_kwargs.pop("path", None)
            self._mcp.run(transport=cast(TTransport, transport), show_banner=False, **run_kwargs)
            return

        self._mcp.run(
            transport=cast(TTransport, transport),
            host=host,
            port=port,
            show_banner=False,
            **run_kwargs,
        )

    @staticmethod
    def _sync_fastmcp_settings(cfg: McpServerConfig) -> None:
        """Propagate ``McpServerConfig`` values to ``fastmcp.settings`` globals.

        FastMCP reads its defaults from a process-global ``Settings`` instance.
        After we've resolved the effective config (taking ``KIBO_MCP_*`` over
        ``FASTMCP_*``), push the values back so subsystems that bypass our
        ``run()`` wrapper still see consistent behavior.
        """
        targets = (
            "sse_path",
            "streamable_http_path",
            "message_path",
            "json_response",
            "stateless_http",
            "debug",
            "log_level",
            "log_enabled",
            "enable_rich_logging",
            "enable_rich_tracebacks",
            "deprecation_warnings",
            "mask_error_details",
            "strict_input_validation",
            "show_server_banner",
            "check_for_updates",
            "decorator_mode",
            "mounted_components_raise_on_load_error",
            "client_init_timeout",
            "client_disconnect_timeout",
            "client_raise_first_exceptiongroup_error",
            "client_log_level",
            "transport",
            "host",
            "port",
        )
        settings_obj = getattr(fastmcp, "settings", None)
        if settings_obj is None:
            return
        for attr in targets:
            if hasattr(settings_obj, attr):
                try:
                    setattr(settings_obj, attr, getattr(cfg, attr))
                except (AttributeError, TypeError, ValueError):
                    pass
