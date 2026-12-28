"""``ragas_evaluate`` gives a score for every metric, under the name asked for."""

from __future__ import annotations

import pandas as pd
import pytest

ragas = pytest.importorskip("ragas")

from kibo_fwk.eval import RAGAS_METRICS, ragas_evaluate


class _Result:
    def __init__(self, metrics) -> None:
        self._names = [m.name for m in metrics]

    def to_pandas(self) -> pd.DataFrame:
        return pd.DataFrame([{name: 0.5 for name in self._names}])


@pytest.fixture
def calls(monkeypatch) -> list[dict]:
    seen: list[dict] = []

    async def fake(dataset, metrics, **kwargs):
        seen.append(kwargs)
        return _Result(metrics)

    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setattr(ragas, "aevaluate", fake)
    return seen


async def test_scores_use_the_requested_names(calls) -> None:
    results = await ragas_evaluate(["q"], ["a"], [["c"]], ["t"], metrics=RAGAS_METRICS)
    assert set(results) == {*RAGAS_METRICS, "scores"}
    assert results["scores"] == [dict.fromkeys(RAGAS_METRICS, 0.5)]


async def test_embeddings_have_the_methods_the_metrics_call(calls) -> None:
    await ragas_evaluate(["q"], ["a"], metrics=["answer_relevancy"])
    assert hasattr(calls[0]["embeddings"], "embed_query")


async def test_no_embeddings_are_built_when_no_metric_needs_them(calls) -> None:
    await ragas_evaluate(["q"], ["a"], [["c"]], metrics=["faithfulness"])
    assert "embeddings" not in calls[0]
