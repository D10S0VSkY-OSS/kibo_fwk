"""Generic custom route registration for KiboFwkRestApp.

Provides :func:`register_route` and the shared :func:`_build_endpoint` helper
used by both the generic and OpenAI-compat registration paths.

Supports two handler styles:
    1. **Legacy (payload, context)** — wrapped with ``_build_endpoint``
    2. **FastAPI-native** — registered directly via ``add_api_route`` with
       ``Depends()`` support and automatic validation
"""

from __future__ import annotations

import inspect
import json
from typing import Any, Callable, Optional, Type

from fastapi import Request
from fastapi.params import Depends as DependsClass
from pydantic import BaseModel
from starlette.responses import Response

from kibo_fwk.http.application.server_parts.response_builder import ResponseBuilder
from kibo_fwk.http.infrastructure._streaming import streaming_response


def _check_route_conflict(app, path: str, methods: list[str]) -> None:
    """Raise ValueError if any of *methods* is already registered on *path*."""
    for r in app.routes:
        existing_path = getattr(r, "path", None)
        existing_methods = set(getattr(r, "methods", []) or [])
        if existing_path == path and any(m in existing_methods for m in methods):
            raise ValueError(f"Route conflict: {methods} {path} already exists")


def _is_fastapi_style(handler: Callable) -> bool:
    """Return True when *handler* uses FastAPI Depends() annotations."""
    sig = inspect.signature(handler)
    return any(
        isinstance(p.default, DependsClass)
        for p in sig.parameters.values()
        if p.default is not inspect.Parameter.empty
    )


def _build_endpoint(
    app,
    handler: Callable,
    input_schema: Optional[Type[BaseModel]],
) -> Callable:
    """Return an ASGI endpoint that wraps *handler* with the standard pipeline.

    Pipeline:
        1. Build :class:`~kibo_fwk.shared.entities.RequestContext`
        2. Parse JSON body; decode as Pydantic model when *input_schema* is given
        3. Dispatch through :class:`InvokeDispatcher` (async/sync, timeout)
        4. Return response: ``Response`` as-is, generators as SSE, dicts/models as JSON
    """

    async def _endpoint(request):
        context = app._context_factory.build(request)
        try:
            raw = await request.body()
            try:
                payload_dict = json.loads(raw.decode("utf-8")) if raw else {}
            except UnicodeDecodeError as exc:
                return ResponseBuilder.error(400, {"detail": f"Invalid UTF-8: {exc}"})

            model_payload: Any = payload_dict
            if isinstance(input_schema, type) and issubclass(input_schema, BaseModel):
                try:
                    model_payload = input_schema.model_validate(payload_dict)
                except Exception as exc:
                    return ResponseBuilder.error(400, {"detail": f"Invalid request body: {exc}"})

            result = await app._dispatcher.run_with_timeout(
                handler,
                model_payload,
                context,
                app._limits.stream_timeout_s_normalized,
            )

            if isinstance(result, Response):
                return result
            if inspect.isasyncgen(result) or inspect.isgenerator(result):
                return streaming_response(result, context.request_id)
            return ResponseBuilder.json(result)

        except Exception as exc:
            status, body = app._components.error_handler.handle(exc)
            return ResponseBuilder.error(status, body)

    return _endpoint


# OpenAPI ``$ref`` must point at the document-level component store, not the
# model-local ``$defs`` block Pydantic emits by default. Rewriting the ref
# template at schema-generation time keeps every nested model resolvable once
# its ``$defs`` are hoisted into ``components/schemas``.
_OPENAPI_REF_TEMPLATE = "#/components/schemas/{model}"


def _schema_and_defs(model: Type[BaseModel]) -> tuple[dict, dict]:
    """Return *(schema_without_defs, defs)* with refs pointing at components."""
    schema = model.model_json_schema(ref_template=_OPENAPI_REF_TEMPLATE)
    defs = schema.pop("$defs", {})
    return schema, defs


def _openapi_extra_for(
    app,
    input_schema: Optional[Type[BaseModel]],
    output_schema: Optional[Type[BaseModel]],
) -> Optional[dict]:
    """Build an ``openapi_extra`` dict describing the request/response bodies.

    The legacy pipeline parses and validates the body itself, so we cannot let
    FastAPI own the signature. Instead we hand FastAPI the JSON schemas directly
    via ``openapi_extra`` so ``/docs`` shows the request/response shape without
    changing any runtime behaviour.

    Nested-model definitions are hoisted onto ``app`` so they can be merged into
    the document-level ``components/schemas`` when the OpenAPI spec is built;
    otherwise their ``$ref`` pointers would dangle and Swagger UI would fail to
    resolve them.
    """
    extra: dict[str, Any] = {}
    pending_defs: dict[str, Any] = {}

    if isinstance(input_schema, type) and issubclass(input_schema, BaseModel):
        schema, defs = _schema_and_defs(input_schema)
        pending_defs.update(defs)
        extra["requestBody"] = {
            "required": True,
            "content": {"application/json": {"schema": schema}},
        }

    if isinstance(output_schema, type) and issubclass(output_schema, BaseModel):
        schema, defs = _schema_and_defs(output_schema)
        pending_defs.update(defs)
        extra["responses"] = {
            "200": {
                "description": "Successful Response",
                "content": {"application/json": {"schema": schema}},
            }
        }

    if pending_defs:
        _register_component_schemas(app, pending_defs)

    return extra or None


def _register_component_schemas(app, defs: dict[str, Any]) -> None:
    """Accumulate nested-model ``$defs`` and ensure they reach the OpenAPI spec.

    FastAPI's ``openapi_extra`` is merged per-operation but never contributes to
    the shared ``components/schemas`` store. We collect the definitions on the
    app and wrap ``app.openapi`` once so they are injected into the generated
    document (and the cache is cleared so the next build picks them up).
    """
    store: Optional[dict[str, Any]] = getattr(app._asgi_app, "_kibo_extra_schemas", None)
    if store is None:
        store = {}
        app._asgi_app._kibo_extra_schemas = store
        _patch_openapi(app._asgi_app)

    store.update(defs)


def _patch_openapi(asgi_app) -> None:
    """Wrap ``asgi_app.openapi`` to merge collected component schemas in.

    Implementation note — this is a monkey-patch on the FastAPI app plus a
    dynamic ``_kibo_extra_schemas`` attribute. It is guarded against double-
    wrapping (the store is created once) and only acts on a FastAPI we own,
    but it is still action-at-a-distance on ``app._asgi_app``. The cleaner
    long-term home for this override is where ``_asgi_app`` is constructed
    inside ``KiboFwkRestApp``; keep that refactor in mind if this file grows.

    Known limitation — name collisions in ``components/schemas``:
    ``_OPENAPI_REF_TEMPLATE`` keys component schemas by the model's bare class
    name (Pydantic's default), so two different models that share a class name
    (e.g. across modules, or colliding with a name FastAPI generated for a
    native handler) will silently merge: ``setdefault`` keeps the first one and
    every later ``$ref`` targeting that name resolves to the wrong schema in
    the docs. FastAPI handles this by suffixing names; we deliberately do not,
    because the hoisted ``$defs`` come straight from Pydantic without enough
    context to disambiguate. The impact is only on the rendered ``/docs`` /
    ``/openapi.json`` (runtime validation is unaffected). If this becomes a
    real problem, switch to fully-qualified names (module + class) here and in
    ``_OPENAPI_REF_TEMPLATE``.
    """
    original = asgi_app.openapi

    def _openapi() -> dict:
        if asgi_app.openapi_schema:
            return asgi_app.openapi_schema
        schema = original()
        extra = getattr(asgi_app, "_kibo_extra_schemas", None)
        if extra:
            components = schema.setdefault("components", {}).setdefault("schemas", {})
            for name, definition in extra.items():
                components.setdefault(name, definition)
        asgi_app.openapi_schema = schema
        return schema

    asgi_app.openapi = _openapi


def register_route(
    app,
    handler: Callable,
    path: str,
    *,
    methods: list[str] | None = None,
    input_schema: Optional[Type[BaseModel]] = None,
    output_schema: Optional[Type[BaseModel]] = None,
) -> None:
    """Register a custom POST (or *methods*) endpoint on *app*.

    Both handler styles are registered via ``add_api_route`` so they appear in
    the OpenAPI schema (``/docs``):

    * **FastAPI-native** (uses ``Depends()``) — registered directly so
      dependency injection and validation work.
    * **Legacy** ``(payload, context)`` — wrapped with the standard pipeline.
      The request/response shapes are documented from *input_schema* /
      *output_schema* via ``openapi_extra`` so they show up in ``/docs``
      without FastAPI taking over body parsing.
    """
    _methods = methods or ["POST"]
    _check_route_conflict(app, path, _methods)

    if _is_fastapi_style(handler):
        app._asgi_app.add_api_route(path, handler, methods=_methods)
    else:
        endpoint = _build_endpoint(app, handler, input_schema)

        async def _documented(request: Request) -> Any:
            return await endpoint(request)

        # Copy ``__name__`` / ``__doc__`` by hand instead of using
        # ``functools.wraps``: ``wraps`` would also set ``__wrapped__``, which
        # FastAPI follows back to the original ``(payload, context)`` handler
        # and treats those parameters as query params — exactly what this
        # wrapper is trying to hide.
        handler_name = getattr(handler, "__name__", "endpoint")
        _documented.__name__ = handler_name
        _documented.__doc__ = handler.__doc__

        app._asgi_app.add_api_route(
            path,
            _documented,
            methods=_methods,
            name=handler_name,
            openapi_extra=_openapi_extra_for(app, input_schema, output_schema),
        )

    # Invalidate any cached spec so newly registered routes are reflected even
    # when no nested ``$defs`` were hoisted (flat schemas, FastAPI-native, or
    # schema-less legacy handlers). Routes are normally registered at startup
    # so this is a defensive no-op in practice, but it keeps late registration
    # correct after ``/docs`` has already been served once.
    app._asgi_app.openapi_schema = None
