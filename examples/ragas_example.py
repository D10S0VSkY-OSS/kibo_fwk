"""Example: RAGAS tests for RAG pipeline evaluation.

All functions are pytest-compatible test cases (async).

Install:
    uv add "kibo_fwk[ragas]"

Run all tests:
    OPENAI_API_KEY=sk-... pytest examples/ragas_example.py -v

Run a single test:
    OPENAI_API_KEY=sk-... pytest examples/ragas_example.py::test_faithfulness -v

Note: RAGAS tests require pytest-asyncio (installed with ragas).
"""

import pytest

from kibo_fwk.eval import ragas_evaluate


# -- 1) Faithfulness ------------------------------------------------------


@pytest.mark.asyncio
async def test_faithfulness():
    """Answers should be faithful to the retrieved context."""
    results = await ragas_evaluate(
        questions=["What is the capital of France?"],
        answers=["The capital of France is Paris."],
        contexts=[["France is a country in Europe. Paris is the capital of France."]],
        metrics=["faithfulness"],
    )

    score = results["faithfulness"]
    assert score >= 0.5, f"Faithfulness score too low: {score}"


# -- 2) Answer relevancy --------------------------------------------------


@pytest.mark.asyncio
async def test_answer_relevancy():
    """Answers should be relevant to the question asked."""
    results = await ragas_evaluate(
        questions=["Who invented the telephone?"],
        answers=["Alexander Graham Bell invented the telephone in 1876."],
        contexts=[
            [
                "Alexander Graham Bell was a Scottish-born inventor.",
                "Bell patented the first practical telephone in 1876.",
            ]
        ],
        metrics=["answer_relevancy"],
    )

    score = results["answer_relevancy"]
    assert score >= 0.5, f"Answer relevancy score too low: {score}"


# -- 3) Answer correctness ------------------------------------------------


@pytest.mark.asyncio
async def test_answer_correctness():
    """Answers should match the expected ground truth."""
    results = await ragas_evaluate(
        questions=["What is machine learning?"],
        answers=["Machine learning is a subset of AI that enables systems to learn from data."],
        contexts=[
            [
                "Machine learning is a branch of artificial intelligence.",
                "ML systems learn patterns from data without explicit programming.",
            ]
        ],
        ground_truths=["A subset of artificial intelligence that learns from data"],
        metrics=["answer_correctness"],
    )

    score = results["answer_correctness"]
    assert score >= 0.5, f"Answer correctness score too low: {score}"


# -- 4) Full RAG evaluation (multiple metrics + multiple samples) ----------


@pytest.mark.asyncio
async def test_full_rag_evaluation():
    """End-to-end RAG evaluation with multiple metrics and samples."""
    questions = [
        "What is the capital of France?",
        "Who invented the telephone?",
        "What is machine learning?",
    ]
    answers = [
        "The capital of France is Paris.",
        "Alexander Graham Bell invented the telephone in 1876.",
        "Machine learning is a subset of AI that learns from data.",
    ]
    contexts = [
        ["France is a country in Europe. Paris is the capital of France."],
        [
            "Alexander Graham Bell was a Scottish-born inventor.",
            "Bell patented the first practical telephone in 1876.",
        ],
        [
            "Machine learning is a branch of artificial intelligence.",
            "ML systems learn patterns from data without explicit programming.",
        ],
    ]
    ground_truths = [
        "Paris",
        "Alexander Graham Bell",
        "A subset of artificial intelligence that learns from data",
    ]

    results = await ragas_evaluate(
        questions=questions,
        answers=answers,
        contexts=contexts,
        ground_truths=ground_truths,
        metrics=["faithfulness", "answer_relevancy", "answer_correctness"],
    )

    # Check average scores
    for metric_name in ["faithfulness", "answer_relevancy", "answer_correctness"]:
        score = results.get(metric_name, 0)
        assert score >= 0.5, f"{metric_name} average too low: {score}"

    # Check per-sample scores exist
    assert len(results["scores"]) == 3, "Expected 3 per-sample results"


# -- Main (also runnable standalone) --------------------------------------

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
