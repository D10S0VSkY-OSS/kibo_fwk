"""Instructor helpers for kibo_fwk — structured LLM outputs via Pydantic.

Thin accelerator layer over the `instructor` library.  The framework
never forces a schema — the user passes any Pydantic model and gets
validated, typed results back.

Requires the ``instructor`` optional dependency::

    uv add "kibo_fwk[instructor]"
    # or: uv sync --extra instructor

Quick usage::

    from pydantic import BaseModel
    from kibo_fwk.instructor import extract

    class City(BaseModel):
        name: str
        country: str
        population: int

    result = await extract(
        response_model=City,
        messages=[{"role": "user", "content": "Tell me about Paris"}],
    )
    print(result.name)  # "Paris"

All functions raise ``ImportError`` with an actionable install hint
when the ``instructor`` package is not installed (see ``_check_available()``).
"""

from __future__ import annotations

from typing import Any, List, Optional, Type, TypeVar

from pydantic import BaseModel

from kibo_fwk.shared.logger import create_logger

logger = create_logger("kibo_fwk.instructor")

try:
    import instructor as _instructor

    _INSTRUCTOR_AVAILABLE = True
except ModuleNotFoundError:
    _INSTRUCTOR_AVAILABLE = False


def _check_available() -> None:
    """Raise ImportError with a helpful message if instructor is missing."""
    if not _INSTRUCTOR_AVAILABLE:
        raise ImportError(
            "Instructor support requires the 'instructor' package. "
            'Install with: uv add "kibo_fwk[instructor]" '
            "(or: uv sync --extra instructor)."
        )


T = TypeVar("T", bound=BaseModel)

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

from kibo_fwk.instructor.litellm_client import (
    StructuredClient,
    StructuredResult,
    UsageTally,
    create_litellm_client,
)
from kibo_fwk.instructor.schema_model import (
    SchemaLimits,
    SchemaNotSupportedError,
    schema_model,
)

__all__ = [
    "SchemaLimits",
    "SchemaNotSupportedError",
    "StructuredClient",
    "StructuredResult",
    "UsageTally",
    "create_client",
    "create_litellm_client",
    "extract",
    "extract_sync",
    "schema_model",
]


def create_client(
    provider: str = "openai/gpt-4o-mini",
    *,
    async_client: bool = True,
    **kwargs: Any,
) -> Any:
    """Create an Instructor-patched LLM client.

    Uses ``instructor.from_provider()`` which supports OpenAI, Anthropic,
    Google, Mistral, and any provider the library supports.

    Args:
        provider: Provider string, e.g. ``"openai/gpt-4o-mini"``,
            ``"anthropic/claude-3-haiku-20240307"``.
        async_client: If True (default), returns an async client.
        **kwargs: Extra kwargs forwarded to ``from_provider()``.

    Returns:
        An Instructor-patched client ready for ``.create()`` calls.

    Example::

        client = create_client("openai/gpt-4o-mini")
        result = await client.create(
            response_model=MyModel,
            messages=[{"role": "user", "content": "..."}],
        )
    """
    _check_available()
    return _instructor.from_provider(provider, async_client=async_client, **kwargs)


async def extract(
    response_model: Type[T],
    messages: List[Any],
    *,
    provider: str = "openai/gpt-4o-mini",
    max_retries: int = 3,
    client: Optional[Any] = None,
    **kwargs: Any,
) -> T:
    """Extract structured data from an LLM in one call (async).

    Creates a temporary Instructor client, sends the messages, and
    returns a validated Pydantic model.  For repeated calls consider
    creating a client once with :func:`create_client` and passing it
    via the ``client`` parameter.

    Args:
        response_model: The Pydantic model class to extract into.
        messages: Chat messages in OpenAI format
            (``[{"role": "user", "content": "..."}]``).
        provider: Provider string (ignored if ``client`` is given).
        max_retries: Automatic retries on validation failure.
        client: Pre-built Instructor client (from :func:`create_client`).
            If ``None``, a new async client is created per call.
        **kwargs: Extra kwargs forwarded to ``client.create()``.

    Returns:
        An instance of ``response_model`` with validated fields.

    Example::

        class Sentiment(BaseModel):
            label: str
            score: float

        result = await extract(
            Sentiment,
            [{"role": "user", "content": "I love this product!"}],
        )
    """
    _check_available()
    if client is None:
        client = _instructor.from_provider(provider, async_client=True)
    return await client.create(
        response_model=response_model,
        messages=messages,
        max_retries=max_retries,
        **kwargs,
    )


def extract_sync(
    response_model: Type[T],
    messages: List[Any],
    *,
    provider: str = "openai/gpt-4o-mini",
    max_retries: int = 3,
    client: Optional[Any] = None,
    **kwargs: Any,
) -> T:
    """Extract structured data from an LLM in one call (sync).

    Synchronous variant of :func:`extract`.  Same parameters and
    behaviour, but blocks until the result is ready.
    """
    _check_available()
    if client is None:
        client = _instructor.from_provider(provider, async_client=False)
    return client.create(
        response_model=response_model,
        messages=messages,
        max_retries=max_retries,
        **kwargs,
    )
