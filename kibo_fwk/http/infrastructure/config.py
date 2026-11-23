"""Configuration for the HTTP server and client.

All settings can be provided via:
1. **Constructor kwarg** — ``ServerLimits(max_upload_file_mb=32)``
2. **Environment variable** — ``KIBO_MAX_UPLOAD_FILE_MB=32``
3. **.env file** — loaded automatically from the working directory.
4. **Default** value defined in each class.

Priority: constructor > env var > .env > default.
"""

from __future__ import annotations

from kibo_fwk.settings.compat import LegacyPrefixSettings
from pydantic_settings import SettingsConfigDict
from kibo_fwk.http.domain.constants import BYTES_PER_MB
from kibo_fwk.http.domain.enums import UploadStrategy


class ServerLimits(LegacyPrefixSettings):
    """Resource limits, timeouts, and operational settings for *KiboFwkRestApp*.

    Env-var prefix: ``KIBO_`` (case-insensitive).

    Example::

        from kibo_fwk.http.infrastructure.config import ServerLimits

        # All defaults (reads from env / .env automatically)
        limits = ServerLimits()

        # Override specific values
        limits = ServerLimits(invoke_timeout_s=60, batch_max_concurrency=4)

        # Or via env: KIBO_MAX_UPLOAD_FILE_MB=32 python app.py
    """

    model_config = SettingsConfigDict(
        env_prefix="KIBO_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # --- Resource limits ---
    max_json_body_mb: int = 4
    max_upload_file_mb: int = 16
    max_upload_total_mb: int = 64
    max_upload_files: int = 8
    batch_inputs_limit: int = 64
    batch_max_concurrency: int = 8

    # --- Upload encoding ---
    upload_b64: bool = True
    upload_b64_max_mb: int = 4
    # Include Base64 only for small files (avoid duplication for large files)
    upload_b64_small_max_mb: int = 2

    # --- Upload handling strategy & tuning ---
    upload_strategy: UploadStrategy = UploadStrategy.TEMPFILE
    upload_chunk_size_kb: int = 256
    upload_temp_dir: str = ""
    upload_spool_threshold_mb: int = 8

    # --- Timeouts (soft, seconds) ---
    invoke_timeout_s: int = 120
    stream_timeout_s: int = 300

    # --- Operational ---
    log_payload_sizes: bool = True
    reject_on_limit: bool = True

    # --- Normalized/computed properties (bytes, clamped, etc.) ---------------
    @property
    def max_json_body_bytes(self) -> int:
        return max(0, self.max_json_body_mb) * BYTES_PER_MB

    @property
    def max_upload_file_bytes(self) -> int:
        return max(0, self.max_upload_file_mb) * BYTES_PER_MB

    @property
    def max_upload_total_bytes(self) -> int:
        return max(0, self.max_upload_total_mb) * BYTES_PER_MB

    @property
    def upload_b64_max_bytes(self) -> int:
        return max(0, self.upload_b64_max_mb) * BYTES_PER_MB

    @property
    def upload_b64_small_max_bytes(self) -> int:
        return max(0, self.upload_b64_small_max_mb) * BYTES_PER_MB

    @property
    def batch_max_concurrency_normalized(self) -> int:
        return max(1, self.batch_max_concurrency)

    @property
    def invoke_timeout_s_normalized(self) -> int:
        return max(0, self.invoke_timeout_s)

    @property
    def stream_timeout_s_normalized(self) -> int:
        return max(0, self.stream_timeout_s)


class HttpClientConfig(LegacyPrefixSettings):
    """Configuration for *KiboFwkRestClient*.

    Env-var prefix: ``KIBO_CLIENT_`` (case-insensitive).

    Example::

        from kibo_fwk.http.infrastructure.config import HttpClientConfig

        cfg = HttpClientConfig(base_url="http://my-server:8080", timeout=60)
    """

    model_config = SettingsConfigDict(
        env_prefix="KIBO_CLIENT_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    base_url: str = "http://localhost:8080"
    api_key: str = ""
    timeout: float = 120.0
