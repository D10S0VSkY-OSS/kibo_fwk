"""Built-in middleware for kibo_fwk.

Also re-exports starlette.middleware.Middleware for convenience:
    from kibo_fwk.shared.middleware import Middleware, ApiKeyMiddleware
"""

import hashlib
import json
import logging
import time
from typing import Dict, List, Optional, Set, Union

from starlette.middleware import Middleware
from starlette.types import ASGIApp, Receive, Scope, Send

from kibo_fwk.shared.logger import create_logger

__all__ = ["Middleware", "ApiKeyMiddleware", "OAuthMiddleware"]

API_KEY_HEADER = "x-api-key"
# Canonical Kibo ecosystem header.
KIBO_API_KEY_HEADER = "x-kibo-api-key"
# Headers accepted for API-key auth by default (first present one wins).
DEFAULT_API_KEY_HEADERS = (
    API_KEY_HEADER,
    KIBO_API_KEY_HEADER,
)
AUTH_HEADER = "authorization"


# ---------------------------------------------------------------------------
# Shared ASGI helpers
# ---------------------------------------------------------------------------


def _get_client_ip(scope: Scope) -> str | None:
    """Extract the client IP address from an ASGI scope (safe)."""
    try:
        client = scope.get("client")
        if isinstance(client, (list, tuple)) and len(client) >= 1:
            return client[0]
    except Exception:
        pass
    return None


def _get_request_meta(scope: Scope) -> tuple[str, str, str | None]:
    """Return ``(method, path, client_ip)`` from an ASGI scope."""
    return scope.get("method", ""), scope.get("path", ""), _get_client_ip(scope)


def _is_preflight(scope: Scope) -> bool:
    """CORS preflight: the browser never adds credentials to it."""
    return scope.get("method") == "OPTIONS" and any(
        name == b"access-control-request-method" for name, _ in scope.get("headers", [])
    )


def _extract_bearer_from_header(raw: bytes) -> str | None:
    """Extract the raw token from an ``Authorization: Bearer <tok>`` header value."""
    try:
        scheme, token = raw.decode("utf-8").split(" ", 1)
    except (ValueError, UnicodeDecodeError):
        return None
    return token if scheme.lower() == "bearer" else None


async def _send_json_error(send: Send, status: int, body_dict: dict) -> None:
    """Send a JSON error response."""
    body = json.dumps(body_dict).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                [b"content-type", b"application/json"],
                [b"content-length", str(len(body)).encode()],
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


async def _reject(scope: Scope, send: Send, status: int, body: dict) -> None:
    """Refuse the connection: close code 1008 on a WebSocket, JSON error on HTTP."""
    if scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 1008, "reason": body["error"]})
        return
    await _send_json_error(send, status, body)


def _build_send_tracker(
    send: Send,
    logger: logging.Logger,
    method: str,
    path: str,
    client_id: str | None,
    client_ip: str | None,
):
    """Wrap the ASGI *send* callable to log a summary line when the response finishes."""
    status_code = 0
    start_ts = time.perf_counter()

    async def _tracked_send(message: dict) -> None:
        nonlocal status_code
        msg_type = message["type"]

        if msg_type == "http.response.start":
            status_code = int(message.get("status", 0))

        elif msg_type == "http.response.body" and not message.get("more_body"):
            duration = time.perf_counter() - start_ts
            parts = [
                f"{method} {path} -> {status_code} ({duration:.3f}s)",
                f"client={client_id}" if client_id else None,
                f"ip={client_ip}" if client_ip else None,
            ]
            logger.info(
                " ".join(p for p in parts if p),
                extra={
                    "client_id": client_id,
                    "method": method,
                    "path": path,
                    "status": status_code,
                    "ip": client_ip,
                    "duration_s": round(duration, 3),
                },
            )

        await send(message)

    return _tracked_send


# ---------------------------------------------------------------------------
# API Key middleware
# ---------------------------------------------------------------------------


class ApiKeyMiddleware:
    """API Key authentication middleware (pure ASGI).

    Validates an API key from ``X-API-Key`` or ``X-Kibo-Api-Key`` (the Kibo
    ecosystem convention) by default — the first present header wins. Keys map
    to client identifiers so you know who is calling your agent.

    Compatible with SSE and streaming responses (does not use
    BaseHTTPMiddleware which breaks streaming/SSE).

    Args:
        app: The ASGI application.
        api_keys: dict mapping api_key -> client_id,
                  or list of valid api_keys (client_id defaults to "anonymous")
        exclude_paths: paths that skip auth (default: ["/ping", "/health"])
        header_names: header names to read the key from (default:
                  ``["x-api-key", "x-kibo-api-key"]``).

    Example:
        from kibo_fwk import KiboFwkRestApp

        app = KiboFwkRestApp(api_keys={
            "sk-frontend-abc": "web-app",
            "sk-agent-xyz": "recommender-agent",
        })

        @app.entrypoint
        async def invoke(payload, context):
            who = context.client_id  # "web-app" | "recommender-agent"
            return {"response": "hello", "called_by": who}
    """

    def __init__(
        self,
        app: ASGIApp,
        api_keys: Union[Dict[str, str], List[str]],
        exclude_paths: Optional[List[str]] = None,
        header_names: Optional[List[str]] = None,
    ):
        self.app = app
        if isinstance(api_keys, dict):
            self._keys = api_keys
        elif isinstance(api_keys, (list, tuple)):
            self._keys = {k: "anonymous" for k in api_keys}
        else:
            raise ValueError("api_keys must be a dict or list")
        self._exclude: Set[str] = set(exclude_paths or ["/ping", "/health"])
        # Accept any of these headers (first present wins). Defaults to
        # X-API-Key + X-Kibo-Api-Key so the Kibo ecosystem interoperates.
        self._header_names: List[str] = [
            h.lower() for h in (header_names or DEFAULT_API_KEY_HEADERS)
        ]
        self._logger = create_logger("kibo_fwk.middleware")

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        method, path, client_ip = _get_request_meta(scope)

        if path in self._exclude or _is_preflight(scope):
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        api_key = next(
            (
                value.decode()
                for name in self._header_names
                if (value := headers.get(name.encode()))
            ),
            "",
        )

        if not api_key:
            self._logger.warning("Rejected %s %s: missing API key", method, path)
            await _reject(
                scope,
                send,
                401,
                {"error": "Missing API key", "headers": self._header_names},
            )
            return

        client_id = self._keys.get(api_key)
        if client_id is None:
            self._logger.warning("Rejected %s %s: invalid API key", method, path)
            await _reject(scope, send, 403, {"error": "Invalid API key"})
            return

        scope.setdefault("state", {})["client_id"] = client_id

        self._logger.info(
            "Request from client",
            extra={
                "client_id": client_id,
                "method": method,
                "path": path,
                "ip": client_ip,
            },
        )

        tracked_send = _build_send_tracker(send, self._logger, method, path, client_id, client_ip)
        await self.app(scope, receive, tracked_send)


# ---------------------------------------------------------------------------
# OAuth Bearer middleware
# ---------------------------------------------------------------------------


def _anonymize_email(email: str) -> str:
    """Return a SHA-256 hash prefix of the email for safe logging."""
    return hashlib.sha256(email.encode("utf-8")).hexdigest()[:12]


class OAuthMiddleware:
    """OAuth Bearer authentication middleware (Azure Entra ID or local).

    Validates or decodes the Authorization: Bearer token using an AuthPort
    adapter (see kibo_fwk.oauth.adapters). On success, stores the claims and
    primary email in ``scope['state']`` for downstream handlers.

    Args:
        app: The ASGI application.
        auth_adapter: An :class:`~kibo_fwk.oauth.ports.AuthPort` implementation.
        log_pii: If ``False`` (default), user emails are SHA-256 hashed in
            logs.  Set to ``True`` to log raw emails (e.g. in dev).
    """

    def __init__(
        self,
        app: ASGIApp,
        auth_adapter,
        *,
        log_pii: bool = False,
        require: bool = False,
        public_paths: tuple[str, ...] = ("/health", "/ping", "/.well-known/"),
    ):
        self.app = app
        self._auth = auth_adapter
        self._log_pii = log_pii
        # require=True → a missing Authorization header is rejected with 401 for
        # every path except ``public_paths`` (health probes, agent card discovery).
        # Use it to actually ENFORCE M2M auth on an A2A/MCP endpoint; the default
        # (False) only validates a token when one is present (SSO-gateway mode).
        self._require = require
        self._public_paths = public_paths
        self._logger = create_logger("kibo_fwk.oauth")

    def _is_public(self, path: str) -> bool:
        # Only a path ending in "/" is a prefix: "/health" must not open "/health-records".
        return any(
            path == p or (p.endswith("/") and path.startswith(p)) for p in self._public_paths
        )

    # -- scope enrichment ----------------------------------------------------

    def _enrich_scope(self, scope: Scope, claims, email: str | None, bearer_token: str) -> None:
        """Store OAuth artefacts in ``scope['state']`` for downstream handlers."""
        state = scope.setdefault("state", {})
        state["oauth_claims"] = claims.model_dump(exclude_none=True)
        state["user_email"] = email

        # Lightweight session for OBO token acquisition.
        # Captures the per-request bearer so concurrent requests don't share state.
        auth_port = self._auth
        _token = bearer_token

        class _OAuthSession:
            async def get_token_for(self, audience: str) -> str | None:
                return await auth_port.acquire_on_behalf_of(audience, assertion=_token)

        state["oauth"] = _OAuthSession()

    def _log_auth(self, method: str, path: str, email: str | None, client_ip: str | None) -> None:
        safe_email = email if self._log_pii else (_anonymize_email(email) if email else None)
        display = safe_email or "unknown"
        parts = [
            f"AUTH {method} {path}",
            f"user={display}",
            f"ip={client_ip}" if client_ip else None,
        ]
        self._logger.info(
            " ".join(p for p in parts if p),
            extra={
                "user_email": safe_email,
                "method": method,
                "path": path,
                "ip": client_ip,
            },
        )

    # -- ASGI entrypoint -----------------------------------------------------

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        auth_header = headers.get(AUTH_HEADER.encode())

        if not auth_header:
            public = self._is_public(scope.get("path", "")) or _is_preflight(scope)
            if self._require and not public:
                await _reject(scope, send, 401, {"error": "Authentication required"})
                return
            # No Authorization — pass through (unauthenticated)
            await self.app(scope, receive, send)
            return

        claims = await self._auth.authenticate(headers)
        if claims is None:
            await _reject(scope, send, 401, {"error": "Invalid bearer token"})
            return

        # Extract the per-request bearer for OBO token acquisition.
        bearer_token = _extract_bearer_from_header(auth_header)

        method, path, client_ip = _get_request_meta(scope)
        email = self._auth.get_user_email(claims)

        self._enrich_scope(scope, claims, email, bearer_token or "")
        self._log_auth(method, path, email, client_ip)

        await self.app(scope, receive, send)
