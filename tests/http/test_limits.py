from __future__ import annotations

from kibo_fwk.http.infrastructure.config import ServerLimits


def test_server_limits_byte_conversions() -> None:
    # Use model_construct to avoid pydantic-settings __init__ which
    # conflicts with coverage.py instrumentation.
    limits = ServerLimits.model_construct(
        max_json_body_mb=1,
        max_upload_file_mb=2,
        max_upload_total_mb=3,
        upload_b64_max_mb=4,
        upload_b64_small_max_mb=5,
        batch_max_concurrency=0,
        invoke_timeout_s=-1,
        stream_timeout_s=-2,
    )
    assert limits.max_json_body_bytes == 1 * 1024 * 1024
    assert limits.max_upload_file_bytes == 2 * 1024 * 1024
    assert limits.max_upload_total_bytes == 3 * 1024 * 1024
    assert limits.upload_b64_max_bytes == 4 * 1024 * 1024
    assert limits.upload_b64_small_max_bytes == 5 * 1024 * 1024
    # Normalized properties
    assert limits.batch_max_concurrency_normalized == 1
    assert limits.invoke_timeout_s_normalized == 0
    assert limits.stream_timeout_s_normalized == 0
