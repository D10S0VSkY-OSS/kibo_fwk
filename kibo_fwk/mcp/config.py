"""Configuration for the MCP server and client.

All settings can be provided via:

1. **Constructor kwarg** — ``McpServerConfig(host="0.0.0.0", port=9000)``.
2. **Environment variable** — either prefix is accepted, with ``KIBO_MCP_*``
   taking precedence over ``FASTMCP_*`` when both are set. Example:
   ``KIBO_MCP_PORT=9000`` or, for compatibility with upstream tooling,
   ``FASTMCP_PORT=9000``.
3. **.env file** — loaded automatically from the working directory.
4. **Default** value defined in each class.

Priority: constructor > ``KIBO_MCP_*`` > ``FASTMCP_*`` > .env > default.

The transport defaults to ``streamable-http`` on ``/mcp`` — the modern MCP
transport. Legacy SSE on ``/sse`` is still selectable via
``KIBO_MCP_TRANSPORT=sse``.
"""

from __future__ import annotations

from pydantic import AliasChoices, Field

from kibo_fwk.settings.compat import env_choices
from pydantic_settings import BaseSettings, SettingsConfigDict


def _both(kibo: str, fastmcp: str) -> AliasChoices:
    """Order is precedence: KIBO_MCP_* checked first, then FASTMCP_*."""
    return env_choices(kibo, fastmcp)


class McpServerConfig(BaseSettings):
    """Runtime configuration for ``KiboFwkMcp.run()``.

    Reads ``KIBO_MCP_*`` first and falls back to ``FASTMCP_*`` for every
    field — so a service that already wires ``FASTMCP_HOST`` keeps working
    without touching its deployment, while ``KIBO_MCP_HOST`` takes priority
    when both are defined.

    Mirrors the public surface of ``fastmcp.settings.Settings`` (3.2.0) for
    HTTP-server-relevant knobs; Docket task-queue vars and the
    ``server_dependencies`` install hint are intentionally omitted.
    """

    model_config = SettingsConfigDict(
        env_prefix="KIBO_MCP_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        populate_by_name=True,
    )

    transport: str = Field(
        default="streamable-http",
        validation_alias=_both("KIBO_MCP_TRANSPORT", "FASTMCP_TRANSPORT"),
    )
    host: str = Field(default="0.0.0.0", validation_alias=_both("KIBO_MCP_HOST", "FASTMCP_HOST"))
    port: int = Field(default=8000, validation_alias=_both("KIBO_MCP_PORT", "FASTMCP_PORT"))

    sse_path: str = Field(
        default="/sse",
        validation_alias=_both("KIBO_MCP_SSE_PATH", "FASTMCP_SSE_PATH"),
    )
    streamable_http_path: str = Field(
        default="/mcp",
        validation_alias=_both("KIBO_MCP_STREAMABLE_HTTP_PATH", "FASTMCP_STREAMABLE_HTTP_PATH"),
    )
    message_path: str = Field(
        default="/messages/",
        validation_alias=_both("KIBO_MCP_MESSAGE_PATH", "FASTMCP_MESSAGE_PATH"),
    )

    json_response: bool = Field(
        default=False,
        validation_alias=_both("KIBO_MCP_JSON_RESPONSE", "FASTMCP_JSON_RESPONSE"),
    )
    stateless_http: bool = Field(
        default=False,
        validation_alias=_both("KIBO_MCP_STATELESS_HTTP", "FASTMCP_STATELESS_HTTP"),
    )

    debug: bool = Field(default=False, validation_alias=_both("KIBO_MCP_DEBUG", "FASTMCP_DEBUG"))
    log_enabled: bool = Field(
        default=True,
        validation_alias=_both("KIBO_MCP_LOG_ENABLED", "FASTMCP_LOG_ENABLED"),
    )
    log_level: str = Field(
        default="INFO",
        validation_alias=_both("KIBO_MCP_LOG_LEVEL", "FASTMCP_LOG_LEVEL"),
    )
    enable_rich_logging: bool = Field(
        default=True,
        validation_alias=_both("KIBO_MCP_ENABLE_RICH_LOGGING", "FASTMCP_ENABLE_RICH_LOGGING"),
    )
    enable_rich_tracebacks: bool = Field(
        default=True,
        validation_alias=_both("KIBO_MCP_ENABLE_RICH_TRACEBACKS", "FASTMCP_ENABLE_RICH_TRACEBACKS"),
    )
    deprecation_warnings: bool = Field(
        default=True,
        validation_alias=_both("KIBO_MCP_DEPRECATION_WARNINGS", "FASTMCP_DEPRECATION_WARNINGS"),
    )

    mask_error_details: bool = Field(
        default=False,
        validation_alias=_both("KIBO_MCP_MASK_ERROR_DETAILS", "FASTMCP_MASK_ERROR_DETAILS"),
    )
    strict_input_validation: bool = Field(
        default=False,
        validation_alias=_both(
            "KIBO_MCP_STRICT_INPUT_VALIDATION", "FASTMCP_STRICT_INPUT_VALIDATION"
        ),
    )
    show_server_banner: bool = Field(
        default=True,
        validation_alias=_both("KIBO_MCP_SHOW_SERVER_BANNER", "FASTMCP_SHOW_SERVER_BANNER"),
    )
    check_for_updates: str = Field(
        default="stable",
        validation_alias=_both("KIBO_MCP_CHECK_FOR_UPDATES", "FASTMCP_CHECK_FOR_UPDATES"),
    )
    decorator_mode: str = Field(
        default="function",
        validation_alias=_both("KIBO_MCP_DECORATOR_MODE", "FASTMCP_DECORATOR_MODE"),
    )
    mounted_components_raise_on_load_error: bool = Field(
        default=False,
        validation_alias=_both(
            "KIBO_MCP_MOUNTED_COMPONENTS_RAISE_ON_LOAD_ERROR",
            "FASTMCP_MOUNTED_COMPONENTS_RAISE_ON_LOAD_ERROR",
        ),
    )

    client_init_timeout: float | None = Field(
        default=None,
        validation_alias=_both("KIBO_MCP_CLIENT_INIT_TIMEOUT", "FASTMCP_CLIENT_INIT_TIMEOUT"),
    )
    client_disconnect_timeout: float = Field(
        default=5.0,
        validation_alias=_both(
            "KIBO_MCP_CLIENT_DISCONNECT_TIMEOUT", "FASTMCP_CLIENT_DISCONNECT_TIMEOUT"
        ),
    )
    client_raise_first_exceptiongroup_error: bool = Field(
        default=True,
        validation_alias=_both(
            "KIBO_MCP_CLIENT_RAISE_FIRST_EXCEPTIONGROUP_ERROR",
            "FASTMCP_CLIENT_RAISE_FIRST_EXCEPTIONGROUP_ERROR",
        ),
    )
    client_log_level: str | None = Field(
        default=None,
        validation_alias=_both("KIBO_MCP_CLIENT_LOG_LEVEL", "FASTMCP_CLIENT_LOG_LEVEL"),
    )

    env_file: str = Field(
        default=".env",
        validation_alias=_both("KIBO_MCP_ENV_FILE", "FASTMCP_ENV_FILE"),
    )

    # Kibo-only: not present in fastmcp.settings.Settings.
    reload: bool = Field(default=False, validation_alias=env_choices("KIBO_MCP_RELOAD"))

    def effective_path(self) -> str:
        """Return the HTTP path implied by ``transport`` (``/mcp`` or ``/sse``)."""
        if self.transport == "sse":
            return self.sse_path
        if self.transport in ("http", "streamable-http"):
            return self.streamable_http_path
        return ""


class McpClientConfig(BaseSettings):
    """Configuration for ``KiboFwkMcpClient``.

    Reads ``KIBO_MCP_CLIENT_*`` first and falls back to ``FASTMCP_CLIENT_*``.
    Default URL points to the ``streamable-http`` endpoint (``/mcp``).
    """

    model_config = SettingsConfigDict(
        env_prefix="KIBO_MCP_CLIENT_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        populate_by_name=True,
    )

    url: str = Field(
        default="http://localhost:8000/mcp",
        validation_alias=_both("KIBO_MCP_CLIENT_URL", "FASTMCP_CLIENT_URL"),
    )
    api_key: str = Field(
        default="",
        validation_alias=_both("KIBO_MCP_CLIENT_API_KEY", "FASTMCP_CLIENT_API_KEY"),
    )
