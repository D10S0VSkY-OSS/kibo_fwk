"""Typed submit tools: how an agent hands back a structured result.

An agent ends a task by calling a submit tool whose argument is a Pydantic
model. The payload is validated by the model and by an optional domain
check; when either fails, the agent gets readable errors to fix and try
again, up to a maximum number of attempts per task. This is the pattern of
``kibo_fwk.instructor`` (model + retry with errors) placed at the MCP
boundary, where an agent driven by another runtime produces its result.

No MCP SDK is needed: the caller wraps ``SubmitTool.submit`` in a tool of
its server and turns the ``SubmitOutcome`` into the tool's answer.

Example:
    class Plan(BaseModel):
        tables: list[str]

    async def tables_exist(plan: Plan) -> list[str]:
        return [f"tables: unknown table {t}" for t in plan.tables if t not in known]

    submit_plan = SubmitTool(Plan, validate=tables_exist, accept=store_plan)

    @mcp.tool()
    async def submit_load_plan(task_id: str, plan: dict) -> dict:
        return (await submit_plan.submit(task_id, plan)).as_answer()
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Generic, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

__all__ = [
    "AttemptCounter",
    "MemoryAttemptCounter",
    "SubmitOutcome",
    "SubmitTool",
    "validation_messages",
]

ModelT = TypeVar("ModelT", bound=BaseModel)
DEFAULT_MAX_ATTEMPTS = 3


class AttemptCounter(Protocol):
    """Counts submit attempts per task; back it with the task's own record."""

    async def increment(self, key: str) -> int:
        """Record one more attempt and return how many there have been."""
        ...


@dataclass
class MemoryAttemptCounter:
    """Attempts kept in memory: enough for one process and for tests."""

    counts: Counter[str] = field(default_factory=Counter)

    async def increment(self, key: str) -> int:
        self.counts[key] += 1
        return self.counts[key]


def validation_messages(error: ValidationError) -> list[str]:
    """``field.path: reason`` per error; the input itself is never echoed,
    since it may carry data the agent should not see repeated."""
    return [
        f"{'.'.join(str(part) for part in item['loc']) or 'payload'}: {item['msg']}"
        for item in error.errors(include_input=False, include_url=False)
    ]


@dataclass(frozen=True)
class SubmitOutcome(Generic[ModelT]):
    """What a submit attempt ended in.

    ``accepted`` with the validated ``value``; otherwise the ``errors`` to fix,
    and ``exhausted`` once no attempt is left.
    """

    accepted: bool
    attempts: int
    max_attempts: int
    value: ModelT | None = None
    errors: tuple[str, ...] = ()

    @property
    def attempts_left(self) -> int:
        return max(self.max_attempts - self.attempts, 0)

    @property
    def exhausted(self) -> bool:
        return not self.accepted and self.attempts_left == 0

    def as_answer(self) -> dict[str, Any]:
        """The answer an agent reads: accepted, or what to fix and how many
        tries remain."""
        if self.accepted:
            return {"accepted": True}
        answer: dict[str, Any] = {
            "accepted": False,
            "errors": list(self.errors),
            "attempts_left": self.attempts_left,
        }
        if self.exhausted:
            answer["note"] = "No attempts left: stop and tell the person it failed."
        return answer


Validate = Callable[[ModelT], Awaitable[list[str]]]
Accept = Callable[[str, ModelT], Awaitable[None]]
Reject = Callable[[str, "SubmitOutcome[ModelT]"], Awaitable[None]]


class SubmitTool(Generic[ModelT]):
    """Validate a submitted payload as ``model``, then by ``validate``.

    ``accept`` stores a valid result; ``reject`` is told about every failed
    attempt (with ``exhausted`` on the last) so the task can be marked failed.
    """

    def __init__(
        self,
        model: type[ModelT],
        *,
        accept: Accept[ModelT],
        validate: Validate[ModelT] | None = None,
        reject: Reject[ModelT] | None = None,
        attempts: AttemptCounter | None = None,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._model = model
        self._accept = accept
        self._validate = validate
        self._reject = reject
        self._attempts = attempts or MemoryAttemptCounter()
        self._max = max_attempts

    async def submit(self, key: str, payload: Any) -> SubmitOutcome[ModelT]:
        """One attempt for the task ``key``; never raises on bad input."""
        attempt = await self._attempts.increment(key)
        if attempt > self._max:
            return self._refused(attempt, ("No attempts left for this task",))
        value, errors = await self._checked(payload)
        if value is None:
            return await self._rejected(key, attempt, errors)
        await self._accept(key, value)
        return SubmitOutcome(True, attempt, self._max, value=value)

    async def _checked(self, payload: Any) -> tuple[ModelT | None, tuple[str, ...]]:
        try:
            value = self._model.model_validate(payload)
        except ValidationError as error:
            return None, tuple(validation_messages(error))
        problems = await self._validate(value) if self._validate else []
        return (None, tuple(problems)) if problems else (value, ())

    async def _rejected(
        self, key: str, attempt: int, errors: tuple[str, ...]
    ) -> SubmitOutcome[ModelT]:
        outcome = self._refused(attempt, errors)
        if self._reject is not None:
            await self._reject(key, outcome)
        return outcome

    def _refused(self, attempt: int, errors: tuple[str, ...]) -> SubmitOutcome[ModelT]:
        return SubmitOutcome(False, min(attempt, self._max), self._max, errors=errors)
