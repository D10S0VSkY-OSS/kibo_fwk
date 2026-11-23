from __future__ import annotations


def test_import_streaming_module() -> None:
    # Direct import to ensure coverage sees the module as imported
    import kibo_fwk.http.infrastructure as streaming  # noqa: F401

    # Basic sanity: exported helpers exist
    assert hasattr(streaming, "sse_event")
    assert hasattr(streaming, "streaming_response")
