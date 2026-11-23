"""Tests for the generic chunk → AG-UI event translator."""

from __future__ import annotations

import pytest

pytest.importorskip("ag_ui", reason="extra agui (ag-ui-protocol) no instalado")

from ag_ui.core import TextMessageContentEvent, ToolCallChunkEvent

from kibo_fwk.agui.translator import extract_text, is_passthrough, translate_chunk


def test_extract_text_from_str() -> None:
    assert extract_text("hola") == "hola"


def test_extract_text_from_dict_common_keys() -> None:
    assert extract_text({"delta": "a"}) == "a"
    assert extract_text({"content": "b"}) == "b"
    assert extract_text({"text": "c"}) == "c"
    assert extract_text({"token": "d"}) == "d"


def test_extract_text_returns_empty_for_unknown_shapes() -> None:
    assert extract_text({"unrelated": 1}) == ""
    assert extract_text(123) == ""
    assert extract_text(None) == ""


def test_is_passthrough_detects_events() -> None:
    event = ToolCallChunkEvent(tool_call_id="c1", tool_call_name="search", delta="{}")
    assert is_passthrough(event) is True
    assert is_passthrough("plain text") is False
    assert is_passthrough({"delta": "x"}) is False


def test_translate_chunk_passthrough_returns_event_unchanged() -> None:
    event = ToolCallChunkEvent(tool_call_id="c1", tool_call_name="search", delta="{}")
    result = translate_chunk(event, message_id="m1")
    assert result == [event]


def test_translate_chunk_text_becomes_content_event() -> None:
    result = translate_chunk("hi", message_id="m1")
    assert len(result) == 1
    assert isinstance(result[0], TextMessageContentEvent)
    assert result[0].delta == "hi"
    assert result[0].message_id == "m1"


def test_translate_chunk_without_text_is_empty() -> None:
    assert translate_chunk({"unrelated": 1}, message_id="m1") == []
