"""Core domain entities for kibo_fwk."""

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr


class HealthStatus(str, Enum):
    """Health status for ping/health endpoints."""

    HEALTHY = "Healthy"
    BUSY = "Busy"


class LLMUsage(BaseModel):
    """Optional LLM response metadata for structured logging.

    All fields are optional. Pass an instance to ``_log()`` or attach
    it to a log record via ``extra={"llm_usage": usage}`` to include
    LLM metrics in the JSON log output.

    Example:
        usage = LLMUsage(
            model="gpt-4o-mini",
            input_tokens=120,
            output_tokens=58,
            total_tokens=178,
            latency_ms=430.5,
        )
        self._log(logging.INFO, "LLM call done", context, llm_usage=usage)
    """

    model_config = ConfigDict(extra="allow")

    model: Optional[str] = None
    provider: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    latency_ms: Optional[float] = None
    extra: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Return non-None fields as a dict."""
        return self.model_dump(exclude_none=True)


class RequestContext(BaseModel):
    """Request context passed to handler functions."""

    model_config = ConfigDict(extra="allow")

    request_id: str = ""
    session_id: Optional[str] = None
    client_id: Optional[str] = None
    headers: Dict[str, str] = Field(default_factory=dict)
    request: Any = None
    user_email: Optional[str] = None
    oauth_claims: Optional[Dict[str, Any]] = None
    _llm_usage: Optional[Any] = PrivateAttr(default=None)


# ---------------------------------------------------------------------------
# LangServe-compatible request / response envelopes
# ---------------------------------------------------------------------------


class InvokeRequest(BaseModel):
    """LangServe-style invoke request envelope."""

    model_config = ConfigDict(extra="allow")

    input: Any
    config: Optional[Dict[str, Any]] = None
    kwargs: Optional[Dict[str, Any]] = None


class InvokeResponseMetadata(BaseModel):
    """Metadata block inside an invoke response (LangServe-compatible)."""

    model_config = ConfigDict(extra="allow")

    run_id: str = ""
    feedback_tokens: List[Any] = Field(default_factory=list)


class InvokeResponse(BaseModel):
    """LangServe-style invoke response envelope."""

    model_config = ConfigDict(extra="allow")

    output: Any
    callback_events: List[Any] = Field(default_factory=list)
    metadata: InvokeResponseMetadata = Field(default_factory=InvokeResponseMetadata)


class BatchRequest(BaseModel):
    """LangServe-style batch request envelope."""

    model_config = ConfigDict(extra="allow")

    inputs: List[Any]
    config: Optional[Dict[str, Any]] = None


class BatchResponseMetadata(BaseModel):
    """Metadata block inside a batch response (LangServe-compatible)."""

    model_config = ConfigDict(extra="allow")

    run_ids: List[str] = Field(default_factory=list)
    feedback_tokens: List[Any] = Field(default_factory=list)


class BatchResponse(BaseModel):
    """LangServe-style batch response envelope."""

    model_config = ConfigDict(extra="allow")

    output: List[Any]
    callback_events: List[Any] = Field(default_factory=list)
    metadata: BatchResponseMetadata = Field(default_factory=BatchResponseMetadata)
