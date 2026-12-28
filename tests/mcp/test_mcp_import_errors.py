from __future__ import annotations

import importlib
import pytest


def test_mcp_client_import_error_message() -> None:
    # If fastmcp is not installed, importing client should raise ImportError with hint.
    # If installed, skip this test (mirrors A2A behaviour).
    try:
        importlib.reload(importlib.import_module("kibo_fwk.mcp.client"))
    except ImportError as exc:
        assert 'uv add "kibo-fwk[mcp]"' in str(exc)
    else:
        pytest.skip("fastmcp installed; skipping ImportError assertion")
