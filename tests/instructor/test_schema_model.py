"""schema_model: one test per rule of the subset plus a round trip."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from kibo_fwk.instructor import SchemaLimits, SchemaNotSupportedError, schema_model

INVOICE = {
    "type": "object",
    "title": "Invoice",
    "properties": {
        "number": {"type": "string", "minLength": 1, "maxLength": 20},
        "total": {"type": "number", "minimum": 0},
        "status": {"enum": ["paid", "due"]},
        "lines": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {"sku": {"type": "string"}, "qty": {"type": "integer"}},
                "required": ["sku", "qty"],
                "additionalProperties": False,
            },
        },
        "note": {"type": ["string", "null"]},
        "first-name": {"type": "boolean"},
    },
    "required": ["number", "total", "status"],
    "additionalProperties": False,
}


def _nested(depth: int) -> dict:
    node: dict = {"type": "object", "properties": {}}
    for _ in range(depth - 1):
        node = {"type": "object", "properties": {"child": node}}
    return node


def test_valid_instance_round_trips_with_original_names() -> None:
    model = schema_model(INVOICE)
    value = model.model_validate(
        {
            "number": "A-1",
            "total": 10,
            "status": "paid",
            "lines": [{"sku": "x", "qty": 2}],
            "first-name": True,
        }
    )
    dumped = value.model_dump(by_alias=True, exclude_none=True)
    assert dumped["first-name"] is True
    assert dumped["lines"] == [{"sku": "x", "qty": 2}]


def test_round_trip_schema_keeps_properties_and_required() -> None:
    generated = schema_model(INVOICE).model_json_schema(by_alias=True)
    assert set(generated["properties"]) == set(INVOICE["properties"])
    assert set(generated["required"]) == set(INVOICE["required"])
    assert generated["additionalProperties"] is False


@pytest.mark.parametrize(
    "instance",
    [
        {"number": "A", "total": 1, "status": "late"},
        {"number": "A", "total": -1, "status": "due"},
        {"number": "", "total": 1, "status": "due"},
        {"number": "A", "total": 1, "status": "due", "extra": 1},
        {"number": 7, "total": 1, "status": "due"},
        {"total": 1, "status": "due"},
        {"number": "A", "total": 1, "status": "due", "lines": [{"sku": "x"}] * 4},
    ],
)
def test_invalid_instances_are_rejected(instance: dict) -> None:
    with pytest.raises(ValidationError):
        schema_model(INVOICE).model_validate(instance)


@pytest.mark.parametrize(
    ("schema", "rule"),
    [
        ({"type": "object", "properties": {"a": {"$ref": "http://x/s"}}}, "ref"),
        ({"type": "object", "properties": {"a": {"$ref": "#/$defs/a"}}}, "ref"),
        ({"type": "object", "properties": {"a": {"type": "string", "pattern": "a"}}}, "keyword"),
        ({"type": "object", "additionalProperties": True}, "additional"),
        ({"type": "array", "items": {"type": "string"}}, "root"),
        ({"type": "object", "properties": {"a": {"type": "date"}}}, "type"),
        ({"type": "object", "properties": {"a": {"type": "array"}}}, "items"),
        ([], "root"),
    ],
)
def test_unsupported_schemas_name_the_rule(schema, rule: str) -> None:
    with pytest.raises(SchemaNotSupportedError) as error:
        schema_model(schema)
    assert error.value.rule == rule


def test_size_limit() -> None:
    big = {"type": "object", "description": "x" * 17_000}
    with pytest.raises(SchemaNotSupportedError) as error:
        schema_model(big)
    assert error.value.rule == "size"


def test_depth_limit() -> None:
    schema_model(_nested(5))
    with pytest.raises(SchemaNotSupportedError) as error:
        schema_model(_nested(6))
    assert error.value.rule == "depth"


def test_property_limit() -> None:
    properties = {f"p{i}": {"type": "string"} for i in range(101)}
    with pytest.raises(SchemaNotSupportedError) as error:
        schema_model({"type": "object", "properties": properties})
    assert error.value.rule == "properties"


def test_limits_are_configurable() -> None:
    with pytest.raises(SchemaNotSupportedError):
        schema_model(INVOICE, limits=SchemaLimits(max_properties=3))
