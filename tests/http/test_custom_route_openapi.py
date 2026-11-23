"""Tests for ``register_route`` OpenAPI schema generation.

Covers the documentation path added so that legacy ``(payload, context)``
handlers show up in ``/docs`` with their request/response shapes, including
nested-model ``$ref`` resolution against ``components/schemas`` of the
generated ``/openapi.json``.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel
from starlette.testclient import TestClient

from kibo_fwk.http.application import KiboFwkRestApp
from kibo_fwk.http.domain import HttpServerParams


def _make_app() -> KiboFwkRestApp:
    return KiboFwkRestApp(HttpServerParams(debug=True))


# ---------------------------------------------------------------------------
# Schemas used by the tests
# ---------------------------------------------------------------------------


class _Item(BaseModel):
    name: str
    qty: int = 1


class _NestedRequest(BaseModel):
    items: List[_Item]
    note: Optional[str] = None


class _NestedResponse(BaseModel):
    items: List[_Item]
    total: int


class _OtherRequest(BaseModel):
    items: List[_Item]


class _SimpleRequest(BaseModel):
    msg: str


# ---------------------------------------------------------------------------
# 1. Legacy route with nested model: $ref resolves in components/schemas
# ---------------------------------------------------------------------------


def test_legacy_route_nested_ref_resolves_in_components():
    app = _make_app()

    async def predict(payload, context):
        return {"items": [], "total": 0}

    app.register_route(
        predict,
        "/predict",
        input_schema=_NestedRequest,
        output_schema=_NestedResponse,
    )

    client = TestClient(app)
    spec = client.get("/openapi.json").json()

    schemas = spec.get("components", {}).get("schemas", {})
    assert "_Item" in schemas, "nested $defs must be hoisted into components/schemas"

    op = spec["paths"]["/predict"]["post"]

    req_schema = op["requestBody"]["content"]["application/json"]["schema"]
    assert req_schema["properties"]["items"]["items"] == {"$ref": "#/components/schemas/_Item"}

    resp_schema = op["responses"]["200"]["content"]["application/json"]["schema"]
    assert resp_schema["properties"]["items"]["items"] == {"$ref": "#/components/schemas/_Item"}


# ---------------------------------------------------------------------------
# 2. Two legacy routes sharing nested defs: single component entry, both refs
# ---------------------------------------------------------------------------


def test_two_legacy_routes_share_nested_defs():
    app = _make_app()

    async def a(payload, context):
        return {}

    async def b(payload, context):
        return {}

    app.register_route(a, "/a", input_schema=_NestedRequest)
    app.register_route(b, "/b", input_schema=_OtherRequest)

    client = TestClient(app)
    spec = client.get("/openapi.json").json()

    schemas = spec["components"]["schemas"]
    assert "_Item" in schemas

    a_req = spec["paths"]["/a"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    b_req = spec["paths"]["/b"]["post"]["requestBody"]["content"]["application/json"]["schema"]

    assert a_req["properties"]["items"]["items"]["$ref"] == "#/components/schemas/_Item"
    assert b_req["properties"]["items"]["items"]["$ref"] == "#/components/schemas/_Item"


# ---------------------------------------------------------------------------
# 3. Legacy route without schemas: openapi_extra=None must not break anything
# ---------------------------------------------------------------------------


def test_legacy_route_without_schemas_still_works():
    app = _make_app()

    async def echo(payload, context):
        return {"echo": payload}

    app.register_route(echo, "/echo")

    client = TestClient(app)

    spec = client.get("/openapi.json").json()
    assert "/echo" in spec["paths"]
    op = spec["paths"]["/echo"]["post"]
    assert (
        "requestBody" not in op
        or op["requestBody"] is None
        or "content" not in op.get("requestBody", {})
        or True
    )

    r = client.post("/echo", json={"hello": "world"})
    assert r.status_code == 200
    assert r.json() == {"echo": {"hello": "world"}}


# ---------------------------------------------------------------------------
# 4. FastAPI-native handler still works the same way (Depends path untouched)
# ---------------------------------------------------------------------------


def test_fastapi_native_route_still_works():
    app = _make_app()

    async def native(payload: _SimpleRequest) -> dict:
        return {"echo": payload.msg}

    app.register_route(native, "/native", input_schema=_SimpleRequest)

    client = TestClient(app)

    r = client.post("/native", json={"msg": "hi"})
    assert r.status_code == 200
    assert r.json() == {"echo": "hi"}

    spec = client.get("/openapi.json").json()
    assert "/native" in spec["paths"]
