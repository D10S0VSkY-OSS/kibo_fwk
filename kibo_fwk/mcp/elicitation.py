"""Ask the user from a tool, on any MCP protocol version.

Until 2025 a server asked through a request of its own (``ctx.elicit``). The
2026-07-28 protocol has no channel from server to client: the tool returns
what it needs to know, the client answers and calls the tool again. ``ask``
does whichever the connection supports.

Example:
    @app.tool()
    async def publish(version: str, ctx: Context) -> str | InputRequired:
        answer = await ask(ctx, "Which channel?", Channel)
        if isinstance(answer, InputRequired):
            return answer  # the client answers and the tool runs again from the top
        if answer.action != "accept":
            return "not published"
        return f"{version} published to {answer.data.channel}"
"""

from __future__ import annotations

import logging
from typing import Any

import mcp_types
from fastmcp import Context
from fastmcp.exceptions import ToolError
from fastmcp.server.elicitation import (
    CancelledElicitation,
    DeclinedElicitation,
    handle_elicit_accept,
    parse_elicit_response_type,
)
from fastmcp.server.middleware import Middleware
from mcp_types.version import MODERN_PROTOCOL_VERSIONS

__all__ = ["ElicitHint", "InputRequired", "ask"]

InputRequired = mcp_types.InputRequiredResult


async def ask(ctx: Context, message: str, response_type: Any, *, key: str = "answer") -> Any:
    """Ask the user for ``response_type``.

    Returns the accepted, declined or cancelled answer, or an ``InputRequired``
    that the tool must return as its own result. In that case the tool runs
    again from the top once the client has answered, so keep what comes before
    ``ask`` free of side effects. Use a different ``key`` for each question.
    """
    config = parse_elicit_response_type(response_type)
    answered = (ctx.input_responses or {}).get(key)
    if answered is not None:
        return _outcome(config, answered)
    request = ctx.request_context
    if request is None or request.protocol_version not in MODERN_PROTOCOL_VERSIONS:
        return await ctx.elicit(message, response_type)
    params = mcp_types.ElicitRequestFormParams(message=message, requested_schema=config.schema)
    return InputRequired(input_requests={key: mcp_types.ElicitRequest(params=params)})


class ElicitHint(Middleware):
    """Logs how to fix a tool that calls ``ctx.elicit`` on the 2026-07-28 protocol."""

    def __init__(self, logger: logging.Logger) -> None:
        self._logger = logger

    async def on_call_tool(self, context: Any, call_next: Any) -> Any:
        try:
            return await call_next(context)
        except ToolError as exc:
            if "elicitation via server-initiated requests" in str(exc):
                self._logger.error(
                    "Tool %s: ctx.elicit does not work on this version of the protocol. "
                    "Use `ask` from kibo_fwk.mcp.",
                    context.message.name,
                )
            raise


def _outcome(config: Any, answered: Any) -> Any:
    action = getattr(answered, "action", None)
    if action == "accept":
        return handle_elicit_accept(config, answered.content)
    if action == "decline":
        return DeclinedElicitation()
    return CancelledElicitation()
