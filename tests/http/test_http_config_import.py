from __future__ import annotations


def test_import_http_config() -> None:
    from kibo_fwk.http.infrastructure.config import ServerLimits

    limits = ServerLimits()
    assert isinstance(limits, ServerLimits)
