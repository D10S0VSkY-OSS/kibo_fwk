"""The closed rules a JSON Schema from outside must follow (pure checks)."""

from __future__ import annotations

from typing import Any

ALLOWED_KEYWORDS = frozenset(
    {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "enum",
        "title",
        "description",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
    }
)
_NESTING = ("items",)


class SchemaNotSupportedError(ValueError):
    """The schema breaks one rule of the accepted subset.

    ``rule`` names it (``ref``, ``keyword``, ``size``, ``depth``,
    ``properties``, ``type``, ``items``, ``root``, ``additional``); the
    message never repeats values from the schema beyond the keyword name.
    """

    def __init__(self, rule: str, message: str) -> None:
        super().__init__(f"{rule}: {message}")
        self.rule = rule


def check_keywords(node: Any) -> None:
    """Every keyword is in the subset, everywhere in the tree."""
    if not isinstance(node, dict):
        raise SchemaNotSupportedError("type", "every schema must be a JSON object")
    if "$ref" in node:
        raise SchemaNotSupportedError("ref", "$ref is not supported")
    unknown = sorted(set(node) - ALLOWED_KEYWORDS)
    if unknown:
        raise SchemaNotSupportedError("keyword", f"unsupported keyword {unknown[0]!r}")
    if node.get("additionalProperties", False) is not False:
        raise SchemaNotSupportedError("additional", "additionalProperties must be false")
    for child in _children(node):
        check_keywords(child)


def nesting_depth(node: dict[str, Any]) -> int:
    """Levels of objects and arrays, the root object counting as one."""
    children = _children(node)
    if not children:
        return 1 if node.get("type") in ("object", "array") else 0
    return 1 + max(nesting_depth(child) for child in children)


def count_properties(node: dict[str, Any]) -> int:
    """Properties declared anywhere in the tree."""
    own = len(node.get("properties", {}))
    return own + sum(count_properties(child) for child in _children(node))


def _children(node: dict[str, Any]) -> list[Any]:
    properties = node.get("properties", {})
    if not isinstance(properties, dict):
        raise SchemaNotSupportedError("properties", "properties must be an object")
    nested = [node[key] for key in _NESTING if key in node]
    return [*properties.values(), *nested]
