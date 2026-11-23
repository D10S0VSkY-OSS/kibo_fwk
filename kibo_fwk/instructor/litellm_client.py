"""Structured extraction over LiteLLM, with explicit retries and usage.

``create_client`` goes through ``instructor.from_provider``, which picks the
provider SDK from a ``"openai/..."`` string and so ignores the models a
product configures for itself. Products that already route every call
through LiteLLM (with their own keys, base URLs and model names) use this
client instead: the completion function is LiteLLM's (or any compatible
callable), temperature and ``max_retries`` are always explicit, and every
attempt's token usage is added up so the caller can bill it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)
Completion = Callable[..., Awaitable[Any]]

__all__ = ["StructuredClient", "StructuredResult", "UsageTally", "create_litellm_client"]


@dataclass(slots=True)
class UsageTally:
    """Tokens of every attempt, the failed ones included."""

    attempts: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def add(self, response: Any) -> None:
        self.attempts += 1
        usage = getattr(response, "usage", None)
        self.prompt_tokens += int(getattr(usage, "prompt_tokens", 0) or 0)
        self.completion_tokens += int(getattr(usage, "completion_tokens", 0) or 0)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass(frozen=True, slots=True)
class StructuredResult(Generic[T]):
    value: T
    usage: UsageTally = field(default_factory=UsageTally)


class StructuredClient:
    """One model, fixed sampling: ``extract`` returns a validated instance."""

    def __init__(
        self,
        completion: Completion,
        *,
        model: str,
        temperature: float,
        max_retries: int,
        mode: Any = None,
        completion_kwargs: dict[str, Any] | None = None,
    ) -> None:
        self._completion = completion
        self._model = model
        self._temperature = temperature
        self._max_retries = max_retries
        self._mode = mode
        self._completion_kwargs = dict(completion_kwargs or {})

    async def extract(
        self, response_model: type[T], messages: list[dict[str, Any]]
    ) -> StructuredResult[T]:
        """Raise ``instructor``'s retry error when every attempt fails."""
        tally = UsageTally()
        client = self._patched()
        client.on("completion:response", tally.add)
        value = await client.create(
            response_model=response_model,
            messages=messages,
            model=self._model,
            temperature=self._temperature,
            max_retries=self._max_retries,
            **self._completion_kwargs,
        )
        return StructuredResult(value=value, usage=tally)

    def _patched(self) -> Any:
        # One patched client per call: hooks are per client, so concurrent
        # extractions never add their usage to each other's tally.
        instructor = _instructor()
        mode = self._mode or instructor.Mode.TOOLS
        completion = self._completion

        # Instructor tells sync from async with iscoroutinefunction, which a
        # callable object with an async __call__ fails: wrap it.
        async def acompletion(*args: Any, **kwargs: Any) -> Any:
            return await completion(*args, **kwargs)

        return instructor.from_litellm(acompletion, mode=mode)


def create_litellm_client(
    *,
    model: str,
    temperature: float = 0.0,
    max_retries: int = 2,
    completion: Completion | None = None,
    mode: Any = None,
    **completion_kwargs: Any,
) -> StructuredClient:
    """A :class:`StructuredClient` on ``litellm.acompletion`` unless another
    completion is given. ``completion_kwargs`` (``api_key``, ``api_base``...)
    reach every call."""
    _instructor()
    return StructuredClient(
        completion or _litellm_acompletion(),
        model=model,
        temperature=temperature,
        max_retries=max_retries,
        mode=mode,
        completion_kwargs=completion_kwargs,
    )


def _instructor() -> Any:
    try:
        import instructor
    except ModuleNotFoundError as error:
        raise ImportError(
            "Instructor support requires the 'instructor' package. "
            'Install with: uv add "kibo_fwk[instructor]".'
        ) from error
    return instructor


def _litellm_acompletion() -> Completion:
    try:
        import litellm
    except ModuleNotFoundError as error:
        raise ImportError(
            "create_litellm_client needs 'litellm' or an explicit completion: uv add litellm."
        ) from error
    return litellm.acompletion
