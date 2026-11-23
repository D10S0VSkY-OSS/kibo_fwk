"""Tests for kibo_fwk.shared.banner — detect_host, resolve_import_string, print_banner."""

from __future__ import annotations

import io
import sys
from unittest.mock import patch

from kibo_fwk.shared.banner import (
    _center_line,
    _load_banner_art,
    _terminal_width,
    detect_host,
    print_banner,
    resolve_import_string,
)


# ---------------------------------------------------------------------------
# detect_host
# ---------------------------------------------------------------------------


def test_detect_host_docker(monkeypatch):
    monkeypatch.setenv("DOCKER_CONTAINER", "1")
    assert detect_host() == "0.0.0.0"


def test_detect_host_non_docker(monkeypatch):
    monkeypatch.delenv("DOCKER_CONTAINER", raising=False)
    # Patch os.path.exists to return False for /.dockerenv
    with patch("os.path.exists", return_value=False):
        assert detect_host() == "127.0.0.1"


# ---------------------------------------------------------------------------
# resolve_import_string
# ---------------------------------------------------------------------------


def test_resolve_import_string_none_for_no_main():
    with patch.dict(sys.modules, {"__main__": None}):
        assert resolve_import_string(object()) is None


def test_resolve_import_string_none_for_no_file():
    import types

    fake_main = types.ModuleType("__main__")
    fake_main.__file__ = None
    with patch.dict(sys.modules, {"__main__": fake_main}):
        assert resolve_import_string(object()) is None


# ---------------------------------------------------------------------------
# _center_line
# ---------------------------------------------------------------------------


def test_center_line():
    result = _center_line("Hi", 10)
    assert len(result) == 10
    assert "Hi" in result


# ---------------------------------------------------------------------------
# _terminal_width
# ---------------------------------------------------------------------------


def test_terminal_width_fallback():
    with patch("os.get_terminal_size", side_effect=OSError):
        assert _terminal_width() == 80


# ---------------------------------------------------------------------------
# _load_banner_art
# ---------------------------------------------------------------------------


def test_load_banner_art_fallback(tmp_path, monkeypatch):
    # Pre-compute before patching os.path.join to avoid infinite recursion
    missing = str(tmp_path / "missing.txt")
    monkeypatch.setattr(
        "kibo_fwk.shared.banner.os.path.join",
        lambda *args: missing,
    )
    result = _load_banner_art()
    assert result == ["K I B O"]


# ---------------------------------------------------------------------------
# print_banner
# ---------------------------------------------------------------------------


def test_print_banner_outputs():
    buf = io.StringIO()
    with patch.object(sys, "stderr", buf):
        print_banner("HTTP Agent", "0.0.0.0", 8080)
    output = buf.getvalue()
    assert "HTTP Agent" in output
    assert "0.0.0.0:8080" in output
