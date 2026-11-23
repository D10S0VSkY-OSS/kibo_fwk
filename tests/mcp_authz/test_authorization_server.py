"""Flujo OAuth 2.1 completo contra las rutas reales de fastmcp/mcp SDK."""

from __future__ import annotations

import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

pytest.importorskip("fastmcp")

from mcp.server.auth.provider import AuthorizeError, TokenError  # noqa: E402
from starlette.applications import Starlette  # noqa: E402

from kibo_fwk.mcp.authz import (  # noqa: E402
    InMemoryAuthzStore,
    KiboAuthorizationServer,
    TokenLifetimes,
)
from kibo_fwk.oauth.pkce import new_pkce_pair

BASE = "https://mcp.test"
SCOPES = ["projects:read", "deployments:write"]


class Clock:
    """Reloj controlable que arranca en el tiempo real: el SDK compara la
    caducidad de los códigos con ``time.time()``."""

    def __init__(self) -> None:
        self.now = time.time()

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def server(clock: Clock) -> KiboAuthorizationServer:
    return KiboAuthorizationServer(
        base_url=BASE,
        login_url=f"{BASE}/login",
        store=InMemoryAuthzStore(),
        valid_scopes=SCOPES,
        lifetimes=TokenLifetimes(access_token_seconds=600, refresh_token_seconds=3600),
        clock=clock,
    )


@pytest.fixture
def client(server: KiboAuthorizationServer) -> httpx.AsyncClient:
    app = Starlette(routes=server.get_routes(mcp_path="/mcp"))
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url=BASE)


async def _register(client: httpx.AsyncClient) -> dict:
    response = await client.post(
        "/register",
        json={
            "client_name": "Claude Code",
            "redirect_uris": ["http://localhost:9999/callback"],
            "grant_types": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_method": "none",
            "scope": " ".join(SCOPES),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _authorize(client: httpx.AsyncClient, client_id: str, challenge: str) -> str:
    response = await client.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": "http://localhost:9999/callback",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "xyz",
            "scope": " ".join(SCOPES),
            "resource": f"{BASE}/mcp",
        },
    )
    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(f"{BASE}/login?authz=")
    return parse_qs(urlsplit(location).query)["authz"][0]


async def _token(client: httpx.AsyncClient, data: dict) -> httpx.Response:
    return await client.post("/token", data=data)


async def test_metadata_advertises_pkce_dcr_and_protected_resource(client) -> None:
    metadata = (await client.get("/.well-known/oauth-authorization-server")).json()
    assert metadata["issuer"].rstrip("/") == BASE
    assert metadata["registration_endpoint"] == f"{BASE}/register"
    assert metadata["code_challenge_methods_supported"] == ["S256"]
    assert "refresh_token" in metadata["grant_types_supported"]
    resource = (await client.get("/.well-known/oauth-protected-resource/mcp")).json()
    assert resource["resource"] == f"{BASE}/mcp"
    assert resource["authorization_servers"][0].rstrip("/") == BASE


async def _grant(server, client) -> tuple[dict, dict, object]:
    """Registro dinámico + /authorize + login del producto + canje PKCE."""
    registered = await _register(client)
    pkce = new_pkce_pair()
    request_id = await _authorize(client, registered["client_id"], pkce.challenge)
    back = await server.complete_authorization(request_id, "user:42")
    query = parse_qs(urlsplit(back).query)
    assert back.startswith("http://localhost:9999/callback?") and query["state"] == ["xyz"]
    grant = {
        "grant_type": "authorization_code",
        "code": query["code"][0],
        "redirect_uri": "http://localhost:9999/callback",
        "client_id": registered["client_id"],
        "code_verifier": pkce.verifier,
        "resource": f"{BASE}/mcp",
    }
    exchange = await _token(client, grant)
    assert exchange.status_code == 200, exchange.text
    return registered, exchange.json(), grant


async def test_full_flow_login_bridge_and_pkce_exchange(server, client, clock) -> None:
    _, tokens, grant = await _grant(server, client)
    assert tokens["access_token"].startswith("qat_") and tokens["expires_in"] == 600

    access = await server.verify_token(tokens["access_token"])
    assert access is not None and access.subject == "user:42"
    assert access.resource == f"{BASE}/mcp" and set(access.scopes) == set(SCOPES)

    replay = await _token(client, grant)  # el código no se puede reutilizar
    assert replay.status_code in (400, 401)

    clock.now += 601
    assert await server.verify_token(tokens["access_token"]) is None


async def test_refresh_rotation_and_reuse_detection(server, client) -> None:
    registered, tokens, _ = await _grant(server, client)
    refresh_grant = {
        "grant_type": "refresh_token",
        "refresh_token": tokens["refresh_token"],
        "client_id": registered["client_id"],
    }
    refreshed = await _token(client, refresh_grant)
    assert refreshed.status_code == 200, refreshed.text
    rotated = refreshed.json()
    assert rotated["refresh_token"] != tokens["refresh_token"]
    assert await server.verify_token(rotated["access_token"]) is not None

    # reutilizar el refresh viejo revoca toda la familia, también el nuevo
    reuse = await _token(client, refresh_grant)
    assert reuse.status_code in (400, 401)
    assert await server.verify_token(rotated["access_token"]) is None


async def test_registration_rejects_unknown_scopes(client) -> None:
    response = await client.post(
        "/register",
        json={"redirect_uris": ["http://localhost/cb"], "scope": "admin:everything"},
    )
    assert response.status_code == 400


async def test_pending_authorization_expiry_and_denial(server, client, clock) -> None:
    registered = await _register(client)
    request_id = await _authorize(client, registered["client_id"], "chal")
    denied = await server.deny_authorization(request_id)
    assert denied is not None and "error=access_denied" in denied and "state=xyz" in denied
    assert await server.deny_authorization(request_id) is None
    with pytest.raises(AuthorizeError):
        await server.complete_authorization(request_id, "user:1")

    request_id = await _authorize(client, registered["client_id"], "chal")
    clock.now += 601
    with pytest.raises(AuthorizeError):
        await server.complete_authorization(request_id, "user:1")


async def test_code_is_bound_to_client_and_expires(server, client, clock) -> None:
    registered = await _register(client)
    other = await _register(client)
    pkce = new_pkce_pair()
    request_id = await _authorize(client, registered["client_id"], pkce.challenge)
    code = parse_qs(urlsplit(await server.complete_authorization(request_id, "u")).query)["code"][0]
    stranger = await server.get_client(other["client_id"])
    assert await server.load_authorization_code(stranger, code) is None  # consumido

    request_id = await _authorize(client, registered["client_id"], pkce.challenge)
    code = parse_qs(urlsplit(await server.complete_authorization(request_id, "u")).query)["code"][0]
    clock.now += 301
    owner = await server.get_client(registered["client_id"])
    assert await server.load_authorization_code(owner, code) is None


async def test_refresh_edge_cases_and_revocation(server, client, clock) -> None:
    registered = await _register(client)
    owner = await server.get_client(registered["client_id"])
    pkce = new_pkce_pair()
    request_id = await _authorize(client, registered["client_id"], pkce.challenge)
    code = parse_qs(urlsplit(await server.complete_authorization(request_id, "u")).query)["code"][0]
    loaded = await server.load_authorization_code(owner, code)
    tokens = await server.exchange_authorization_code(owner, loaded)

    assert await server.load_refresh_token(owner, "qrt_unknown") is None
    assert await server.load_refresh_token(owner, tokens.access_token) is None
    refresh = await server.load_refresh_token(owner, tokens.refresh_token)
    with pytest.raises(TokenError):
        await server.exchange_refresh_token(owner, refresh, ["admin:everything"])

    clock.now += 3601
    assert await server.load_refresh_token(owner, tokens.refresh_token) is None

    clock.now -= 3601
    request_id = await _authorize(client, registered["client_id"], pkce.challenge)
    code = parse_qs(urlsplit(await server.complete_authorization(request_id, "u")).query)["code"][0]
    loaded = await server.load_authorization_code(owner, code)
    tokens = await server.exchange_authorization_code(owner, loaded)
    access = await server.load_access_token(tokens.access_token)
    await server.revoke_token(access)
    assert await server.load_access_token(tokens.access_token) is None
    await server.revoke_token(access)  # idempotente


async def test_register_client_guards_scopes_even_without_the_http_handler(
    server,
) -> None:
    from mcp.shared.auth import OAuthClientInformationFull

    stranger = OAuthClientInformationFull(
        client_id="direct",
        redirect_uris=["http://localhost/cb"],
        scope="admin:everything",
    )
    with pytest.raises(ValueError, match="admin:everything"):
        await server.register_client(stranger)
    await server.register_client(
        OAuthClientInformationFull(client_id="ok", redirect_uris=["http://localhost/cb"])
    )
    assert (await server.get_client("ok")) is not None
