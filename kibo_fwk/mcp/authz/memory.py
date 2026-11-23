"""Adaptador en memoria del :class:`AuthzStore` (desarrollo y tests)."""

from __future__ import annotations

from mcp.server.auth.provider import AuthorizationCode
from mcp.shared.auth import OAuthClientInformationFull

from kibo_fwk.mcp.authz.models import PendingAuthorization, StoredToken


class InMemoryAuthzStore:
    def __init__(self) -> None:
        self.clients: dict[str, OAuthClientInformationFull] = {}
        self.pending: dict[str, PendingAuthorization] = {}
        self.codes: dict[str, AuthorizationCode] = {}
        self.tokens: dict[str, StoredToken] = {}

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return self.clients.get(client_id)

    async def save_client(self, client: OAuthClientInformationFull) -> None:
        assert client.client_id is not None
        self.clients[client.client_id] = client

    async def save_pending(self, pending: PendingAuthorization) -> None:
        self.pending[pending.request_id] = pending

    async def pop_pending(self, request_id: str) -> PendingAuthorization | None:
        return self.pending.pop(request_id, None)

    async def save_code(self, code_hash: str, code: AuthorizationCode) -> None:
        self.codes[code_hash] = code

    async def pop_code(self, code_hash: str) -> AuthorizationCode | None:
        return self.codes.pop(code_hash, None)

    async def save_token(self, token: StoredToken) -> None:
        self.tokens[token.token_hash] = token

    async def get_token(self, token_hash: str) -> StoredToken | None:
        return self.tokens.get(token_hash)

    async def delete_token(self, token_hash: str) -> None:
        self.tokens.pop(token_hash, None)

    async def revoke_family(self, family: str) -> None:
        for key in [k for k, t in self.tokens.items() if t.family == family]:
            del self.tokens[key]
