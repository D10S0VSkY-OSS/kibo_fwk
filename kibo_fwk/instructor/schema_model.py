"""A Pydantic model from a bounded subset of JSON Schema.

Callers outside the process (another agent, an integration) describe the
shape they want back as JSON Schema. Turning that into a Pydantic model lets
the same schema drive Instructor and a submit tool, so there is one validator
per schema. Only a small, closed subset is accepted: anything else is a
:class:`SchemaNotSupportedError` naming the rule it broke, never a silent
approximation.

Accepted keywords: ``type`` (``object``, ``array``, ``string``, ``integer``,
``number``, ``boolean``, ``null`` or a list of them), ``properties``,
``required``, ``additionalProperties`` (only ``false``), ``items``, ``enum``,
``title``, ``description``, ``minLength``, ``maxLength``, ``minimum``,
``maximum``, ``minItems`` and ``maxItems``. ``$ref`` (local or external) and
``pattern`` (a regular expression from outside is a denial-of-service risk)
are rejected. The root must be an object.

Fields keep the property names as aliases: dump with ``by_alias=True``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, create_model

from kibo_fwk.instructor.schema_rules import (
    SchemaNotSupportedError,
    check_keywords,
    count_properties,
    nesting_depth,
)

__all__ = ["SchemaLimits", "SchemaNotSupportedError", "schema_model"]

_STRICT = {"strict": True}
_SCALARS: dict[str, Any] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "null": None,
}
_FIELD_CONSTRAINTS = {
    "minLength": "min_length",
    "maxLength": "max_length",
    "minimum": "ge",
    "maximum": "le",
    "minItems": "min_length",
    "maxItems": "max_length",
}


@dataclass(frozen=True, slots=True)
class SchemaLimits:
    """How big a schema from outside may be."""

    max_bytes: int = 16 * 1024
    max_depth: int = 5
    max_properties: int = 100


def schema_model(
    json_schema: dict[str, Any],
    *,
    limits: SchemaLimits | None = None,
    name: str = "StructuredOutput",
) -> type[BaseModel]:
    """Build the model for ``json_schema`` or raise :class:`SchemaNotSupportedError`."""
    bounds = limits or SchemaLimits()
    _check_bounds(json_schema, bounds)
    if json_schema.get("type") != "object":
        raise SchemaNotSupportedError("root", "the root must be an object")
    return _object_model(json_schema, name)


def _check_bounds(json_schema: dict[str, Any], bounds: SchemaLimits) -> None:
    if not isinstance(json_schema, dict):
        raise SchemaNotSupportedError("root", "the schema must be a JSON object")
    size = len(json.dumps(json_schema, separators=(",", ":")).encode())
    if size > bounds.max_bytes:
        raise SchemaNotSupportedError("size", f"larger than {bounds.max_bytes} bytes")
    check_keywords(json_schema)
    if nesting_depth(json_schema) > bounds.max_depth:
        raise SchemaNotSupportedError("depth", f"deeper than {bounds.max_depth} levels")
    if count_properties(json_schema) > bounds.max_properties:
        raise SchemaNotSupportedError("properties", f"more than {bounds.max_properties} properties")


def _object_model(node: dict[str, Any], name: str) -> type[BaseModel]:
    required = set(node.get("required", []))
    fields: dict[str, Any] = {}
    for index, (prop, sub) in enumerate(node.get("properties", {}).items()):
        annotation = _annotation(sub, f"{name}_{index}")
        default = ... if prop in required else None
        if prop not in required:
            annotation = annotation | None
        fields[f"field_{index}"] = (
            annotation,
            Field(default, alias=prop, description=sub.get("description")),
        )
    config = ConfigDict(extra="forbid", populate_by_name=False, title=node.get("title"))
    return create_model(name, __config__=config, **fields)


def _annotation(node: dict[str, Any], name: str) -> Any:
    if "enum" in node:
        return Literal[tuple(node["enum"])]
    kinds = node.get("type")
    if isinstance(kinds, list):
        return Union[tuple(_single(kind, node, name) for kind in kinds)]  # noqa: UP007
    return _single(kinds, node, name)


def _single(kind: Any, node: dict[str, Any], name: str) -> Any:
    builder = _BUILDERS.get(kind)
    if builder is None:
        raise SchemaNotSupportedError("type", f"type {kind!r} is not supported")
    return builder(node, name)


def _scalar(kind: str):
    def build(node: dict[str, Any], _name: str) -> Any:
        python_type = _SCALARS[kind]
        if python_type is None:
            return type(None)
        return _constrained(python_type, node)

    return build


def _array(node: dict[str, Any], name: str) -> Any:
    items = node.get("items")
    if not isinstance(items, dict):
        raise SchemaNotSupportedError("items", "an array needs one items schema")
    return _constrained(list[_annotation(items, f"{name}_item")], node)


def _object(node: dict[str, Any], name: str) -> Any:
    return _object_model(node, name)


def _constrained(python_type: Any, node: dict[str, Any]) -> Any:
    constraints = {
        target: node[source] for source, target in _FIELD_CONSTRAINTS.items() if source in node
    }
    strictness = _STRICT if python_type in (int, bool, str) else {}
    if not constraints and not strictness:
        return python_type
    return Annotated[python_type, Field(**constraints, **strictness)]


_BUILDERS = {
    "string": _scalar("string"),
    "integer": _scalar("integer"),
    "number": _scalar("number"),
    "boolean": _scalar("boolean"),
    "null": _scalar("null"),
    "array": _array,
    "object": _object,
}
