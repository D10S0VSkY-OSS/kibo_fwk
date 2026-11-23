from __future__ import annotations

import pytest

from kibo_fwk.http.infrastructure import DefaultUploadPolicy
from kibo_fwk.http.infrastructure.config import ServerLimits
from kibo_fwk.http.domain import UploadStrategy


def _policy(**overrides):
    # Use model_construct to avoid pydantic-settings __init__ which
    # conflicts with coverage.py instrumentation.
    defaults = {f.alias or name: f.default for name, f in ServerLimits.model_fields.items()}
    defaults.update(overrides)
    limits = ServerLimits.model_construct(**defaults)
    return DefaultUploadPolicy(limits)


def test_policy_accepts_and_rejects_files_by_count() -> None:
    policy = _policy(max_upload_files=2, reject_on_limit=True)
    assert policy.accept_file(0) is True
    assert policy.accept_file(1) is True
    with pytest.raises(ValueError):
        policy.accept_file(2)


def test_policy_validates_sizes() -> None:
    policy = _policy(max_upload_file_mb=1, max_upload_total_mb=2, reject_on_limit=True)
    # File size
    policy.validate_file_size("a.txt", 1 * 1024 * 1024)
    with pytest.raises(ValueError):
        policy.validate_file_size("a.txt", 2 * 1024 * 1024)
    # Total size
    policy.validate_total_size(2 * 1024 * 1024)
    with pytest.raises(ValueError):
        policy.validate_total_size(3 * 1024 * 1024)


def test_policy_base64_logic() -> None:
    policy = _policy(upload_b64=True, upload_b64_max_mb=1, upload_b64_small_max_mb=1)
    # General b64 flag
    assert policy.should_encode_b64(0) is True
    assert policy.should_encode_b64(2 * 1024 * 1024) is False
    # Small-file inclusion
    assert policy.should_include_b64_small(0) is True
    assert policy.should_include_b64_small(2 * 1024 * 1024) is False


def test_policy_strategy_and_tuning() -> None:
    policy = _policy(
        upload_strategy=UploadStrategy.TEMPFILE,
        upload_chunk_size_kb=256,
        upload_temp_dir="",
        upload_spool_threshold_mb=8,
    )
    assert policy.strategy() == UploadStrategy.TEMPFILE
    assert policy.chunk_size_bytes() == 256 * 1024
    assert policy.temp_dir() is None
    assert policy.spool_threshold_bytes() == 8 * 1024 * 1024
