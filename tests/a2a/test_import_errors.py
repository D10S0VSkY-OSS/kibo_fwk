from __future__ import annotations

import importlib
import pytest


def test_a2a_client_import_error_message() -> None:
    try:
        importlib.reload(importlib.import_module("kibo_fwk.a2a.client"))
    except ImportError as ei:
        assert 'uv add "kibo-fwk[a2a]"' in str(ei)
    else:
        pytest.skip("a2a-sdk is installed; skipping ImportError assertion")
