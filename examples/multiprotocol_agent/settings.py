"""Typed settings for the multi-protocol agent (secrets via env / .env).

All values come from ``DEMO_AGENT_*`` environment variables (or a ``.env``
file). Secrets use ``SecretStr`` so they are not printed in logs/reprs.
"""

from __future__ import annotations

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DEMO_AGENT_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # API key that protects BOTH the AG-UI and the A2A endpoints.
    # Same default as examples/agui_server_example.py and the CopilotKit UI
    # (examples/copilotkit_ui) so they interoperate out of the box.
    frontend_api_key: str = "sk-agui-xyz"

    # MCP server to register at startup. Defaults to the public, no-auth
    # DeepWiki MCP (https://mcp.deepwiki.com/mcp — tools: read_wiki_structure,
    # read_wiki_contents, ask_wiki_question) so the example works out of the box.
    # Override DEMO_AGENT_MCP_URL / pick the auth the server expects.
    mcp_name: str = "deepwiki"
    mcp_url: str = "https://mcp.deepwiki.com/mcp"
    mcp_api_key: SecretStr = SecretStr("")  # → X-API-Key header
    mcp_bearer_token: SecretStr = SecretStr("")  # → Authorization: Bearer
    mcp_use_oauth: bool = False  # → FastMCP OAuth PKCE (browser)
