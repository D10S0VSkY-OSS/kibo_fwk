"""A2A 1.0 JSON-RPC routes over an application's own tasks.

``KiboFwkAgentA2A`` runs one agent with the SDK's task store. Here the
application keeps identity, permissions and tasks: it implements
``A2AGateway``, authenticates every request, and mounts ``a2a_routes`` on any
Starlette or FastAPI app. The path may hold parameters (``/a2a/{agent}``).
A gateway that also implements ``stream_message`` and ``subscribe_to_task``
(``A2AStreamingGateway``) serves ``SendStreamingMessage`` and
``SubscribeToTask``; without them streaming is refused. Push notifications
and A2A 0.3 are always refused.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

try:
    from a2a.server.context import ServerCallContext
    from a2a.server.events import Event
    from a2a.server.request_handlers import RequestHandler
    from a2a.server.routes import create_jsonrpc_routes
    from a2a.server.routes.common import ServerCallContextBuilder
    from a2a.types import (
        AgentCard,
        CancelTaskRequest,
        GetExtendedAgentCardRequest,
        GetTaskRequest,
        ListTasksRequest,
        ListTasksResponse,
        SendMessageRequest,
        SubscribeToTaskRequest,
        Task,
    )
    from a2a.utils.constants import VERSION_HEADER
    from a2a.utils.errors import (
        A2AError,
        InternalError,
        PushNotificationNotSupportedError,
        TaskNotFoundError,
        UnsupportedOperationError,
    )
except ModuleNotFoundError as exc:
    raise ImportError(
        "A2A support requires optional dependencies. "
        "Install with: uv sync --extra a2a "
        "(or pip install 'kibo_fwk[a2a]')."
    ) from exc

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from kibo_fwk.shared.logger import create_logger

__all__ = ["A2ACall", "A2AGateway", "A2AStreamingGateway", "Authenticate", "a2a_routes"]

_SCOPE_KEY = "kibo_fwk.a2a.call"
_logger = create_logger("kibo_fwk.a2a.gateway")


@dataclass(frozen=True, slots=True)
class A2ACall:
    """Who calls, as ``authenticate`` returned it, and the path's parameters."""

    caller: Any
    path_params: Mapping[str, Any] = field(default_factory=dict)


class A2AGateway(Protocol):
    """The application's side. Check the caller's permission in every method.

    ``get_task`` and ``cancel_task`` return None for a task that does not
    exist and for one the caller may not see: both answer the same.
    """

    async def send_message(self, call: A2ACall, request: SendMessageRequest) -> Task: ...

    async def get_task(self, call: A2ACall, request: GetTaskRequest) -> Task | None: ...

    async def list_tasks(self, call: A2ACall, request: ListTasksRequest) -> ListTasksResponse: ...

    async def cancel_task(self, call: A2ACall, request: CancelTaskRequest) -> Task | None: ...

    async def extended_card(self, call: A2ACall) -> AgentCard: ...


class A2AStreamingGateway(A2AGateway, Protocol):
    """A gateway that streams: ``Task``, status and artifact update events.

    ``subscribe_to_task`` raises ``TaskNotFoundError`` before its first event
    for a task that does not exist or that the caller may not see.
    """

    def stream_message(
        self, call: A2ACall, request: SendMessageRequest
    ) -> AsyncIterator[Event]: ...

    def subscribe_to_task(
        self, call: A2ACall, request: SubscribeToTaskRequest
    ) -> AsyncIterator[Event]: ...


# The caller, or None to answer 401.
Authenticate = Callable[[Request], Awaitable[Any | None]]


class _ContextBuilder(ServerCallContextBuilder):
    def build(self, request: Request) -> ServerCallContext:
        # A KeyError here means the route was not guarded: fail closed.
        call = request.scope[_SCOPE_KEY]
        # The SDK checks the version here; the rest, token included, stays out.
        version = request.headers.get(VERSION_HEADER)
        headers = {VERSION_HEADER: version} if version else {}
        return ServerCallContext(state={_SCOPE_KEY: call, "headers": headers})


async def _answer(work: Awaitable[Any]) -> Any:
    """The SDK sends the text of an unexpected error to the caller; hide it."""
    try:
        return await work
    except A2AError:
        raise
    except Exception:
        _logger.exception("A2A gateway failed")
        raise InternalError(message="Internal error") from None


async def _streamed(events: AsyncIterator[Event]) -> AsyncIterator[Event]:
    """Like ``_answer`` for a stream: the SDK would send the error's text."""
    try:
        async for event in events:
            yield event
    except A2AError:
        raise
    except Exception:
        _logger.exception("A2A gateway stream failed")
        raise InternalError(message="Internal error") from None


class _Handler(RequestHandler):
    def __init__(self, gateway: A2AGateway) -> None:
        self._gateway = gateway

    async def on_message_send(self, params: Any, context: ServerCallContext) -> Any:
        return await _answer(self._gateway.send_message(context.state[_SCOPE_KEY], params))

    async def on_get_task(self, params: Any, context: ServerCallContext) -> Any:
        task = await _answer(self._gateway.get_task(context.state[_SCOPE_KEY], params))
        if task is None:
            raise TaskNotFoundError()
        return task

    async def on_list_tasks(self, params: Any, context: ServerCallContext) -> Any:
        return await _answer(self._gateway.list_tasks(context.state[_SCOPE_KEY], params))

    async def on_cancel_task(self, params: Any, context: ServerCallContext) -> Any:
        task = await _answer(self._gateway.cancel_task(context.state[_SCOPE_KEY], params))
        if task is None:
            raise TaskNotFoundError()
        return task

    async def on_get_extended_agent_card(
        self, params: GetExtendedAgentCardRequest, context: ServerCallContext
    ) -> AgentCard:
        return await _answer(self._gateway.extended_card(context.state[_SCOPE_KEY]))

    async def on_message_send_stream(self, params: Any, context: ServerCallContext) -> Any:
        async for event in self._stream("stream_message", params, context):
            yield event

    async def on_subscribe_to_task(self, params: Any, context: ServerCallContext) -> Any:
        async for event in self._stream("subscribe_to_task", params, context):
            yield event

    def _stream(self, method: str, params: Any, context: ServerCallContext) -> AsyncIterator[Event]:
        start = getattr(self._gateway, method, None)
        if start is None:
            raise UnsupportedOperationError()
        return _streamed(start(context.state[_SCOPE_KEY], params))

    async def on_create_task_push_notification_config(self, params: Any, context: Any) -> Any:
        raise PushNotificationNotSupportedError()

    async def on_get_task_push_notification_config(self, params: Any, context: Any) -> Any:
        raise PushNotificationNotSupportedError()

    async def on_list_task_push_notification_configs(self, params: Any, context: Any) -> Any:
        raise PushNotificationNotSupportedError()

    async def on_delete_task_push_notification_config(self, params: Any, context: Any) -> None:
        raise PushNotificationNotSupportedError()


def _guarded(
    endpoint: Callable[[Request], Awaitable[Response]], authenticate: Authenticate
) -> Callable[[Request], Awaitable[Response]]:
    async def guarded(request: Request) -> Response:
        caller = await authenticate(request)
        if caller is None:
            return JSONResponse(
                {"error": "unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        request.scope[_SCOPE_KEY] = A2ACall(caller, dict(request.path_params))
        return await endpoint(request)

    return guarded


def a2a_routes(gateway: A2AGateway, *, path: str, authenticate: Authenticate) -> list[Route]:
    """JSON-RPC routes for ``gateway``; every request passes ``authenticate``.

    The public card is the application's: serve it with the SDK's
    ``create_agent_card_routes`` or a route of its own.
    """
    if not callable(authenticate):
        raise TypeError("a2a_routes needs an authenticate callable")
    routes = create_jsonrpc_routes(_Handler(gateway), path, context_builder=_ContextBuilder())
    return [
        Route(route.path, _guarded(route.endpoint, authenticate), methods=["POST"])
        for route in routes
    ]
