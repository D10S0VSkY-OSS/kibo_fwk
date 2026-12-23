"""``deepeval_evaluate`` runs a real evaluation with a metric that needs no model."""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("deepeval")

from deepeval.metrics import BaseMetric

from kibo_fwk.eval import deepeval_evaluate, deepeval_test_case


class Exact(BaseMetric):
    def __init__(self) -> None:
        self.threshold = 1.0
        self.async_mode = False

    def measure(self, test_case: Any, *args: Any, **kwargs: Any) -> float:
        self.score = float(test_case.actual_output == test_case.expected_output)
        self.success = self.score >= self.threshold
        self.reason = "exact match"
        return self.score

    async def a_measure(self, test_case: Any, *args: Any, **kwargs: Any) -> float:
        return self.measure(test_case)

    def is_successful(self) -> bool:
        return bool(self.success)

    @property
    def __name__(self) -> str:
        return "Exact"


def test_an_evaluation_runs_locally(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")
    case = deepeval_test_case(input="2+2", actual_output="4", expected_output="4")
    results = deepeval_evaluate(test_cases=[case], metrics=[Exact()], print_results=False)
    assert [result.success for result in results] == [True]
