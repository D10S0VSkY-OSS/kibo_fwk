"""Typed submit tools: validation, domain checks, retries and exhaustion."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, Field

from kibo_fwk.mcp import MemoryAttemptCounter, SubmitOutcome, SubmitTool


class Plan(BaseModel):
    tables: list[str] = Field(min_length=1)
    rows: int = Field(ge=0)


KNOWN = {"orders", "customers"}


async def _known_tables(plan: Plan) -> list[str]:
    return [f"tables: unknown table {t}" for t in plan.tables if t not in KNOWN]


class Recorder:
    def __init__(self) -> None:
        self.accepted: dict[str, Plan] = {}
        self.rejected: list[tuple[str, SubmitOutcome[Plan]]] = []

    async def accept(self, key: str, plan: Plan) -> None:
        self.accepted[key] = plan

    async def reject(self, key: str, outcome: SubmitOutcome[Plan]) -> None:
        self.rejected.append((key, outcome))


def _tool(recorder: Recorder, max_attempts: int = 2) -> SubmitTool[Plan]:
    return SubmitTool(
        Plan,
        accept=recorder.accept,
        validate=_known_tables,
        reject=recorder.reject,
        max_attempts=max_attempts,
    )


async def test_a_valid_payload_is_accepted_and_stored() -> None:
    recorder = Recorder()
    outcome = await _tool(recorder).submit("t1", {"tables": ["orders"], "rows": 3})
    assert outcome.accepted and outcome.as_answer() == {"accepted": True}
    assert recorder.accepted["t1"] == Plan(tables=["orders"], rows=3)


async def test_schema_errors_name_the_field_without_echoing_the_input() -> None:
    recorder = Recorder()
    outcome = await _tool(recorder).submit("t1", {"tables": [], "rows": "secret-value"})
    answer = outcome.as_answer()
    assert answer["accepted"] is False and answer["attempts_left"] == 1
    assert any(error.startswith("tables:") for error in answer["errors"])
    assert any(error.startswith("rows:") for error in answer["errors"])
    assert "secret-value" not in str(answer)
    assert recorder.accepted == {}


async def test_domain_errors_come_back_for_a_retry_that_then_succeeds() -> None:
    recorder = Recorder()
    tool = _tool(recorder, max_attempts=3)
    first = await tool.submit("t1", {"tables": ["nope"], "rows": 1})
    second = await tool.submit("t1", {"tables": ["orders"], "rows": 1})
    assert first.errors == ("tables: unknown table nope",)
    assert second.accepted and second.attempts == 2


async def test_the_last_failed_attempt_is_exhausted_and_reported_once() -> None:
    recorder = Recorder()
    tool = _tool(recorder, max_attempts=2)
    await tool.submit("t1", {"tables": ["nope"], "rows": 1})
    last = await tool.submit("t1", {"tables": ["nope"], "rows": 1})
    after = await tool.submit("t1", {"tables": ["orders"], "rows": 1})
    assert last.exhausted and "note" in last.as_answer()
    assert after.exhausted and not after.accepted and after.attempts == 2
    assert [o.exhausted for _, o in recorder.rejected] == [False, True]
    assert recorder.accepted == {}


async def test_attempts_are_counted_per_task_and_a_payload_may_be_anything() -> None:
    counter = MemoryAttemptCounter()
    recorder = Recorder()
    tool = SubmitTool(Plan, accept=recorder.accept, attempts=counter)
    await tool.submit("a", "not an object")
    await tool.submit("b", None)
    assert counter.counts == {"a": 1, "b": 1}


def test_at_least_one_attempt_is_required() -> None:
    with pytest.raises(ValueError):
        SubmitTool(Plan, accept=Recorder().accept, max_attempts=0)
