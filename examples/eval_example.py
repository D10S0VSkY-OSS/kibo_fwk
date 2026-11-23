"""Example: Evaluating LLM outputs with DeepEval and RAGAS.

This example demonstrates how to use kibo_fwk's eval module to test
and evaluate your agent's responses for quality, relevancy,
faithfulness, toxicity, and more.

Prerequisites:
    uv add "kibo_fwk[eval]"
    # or individually:
    uv add "kibo_fwk[deepeval]"
    uv add "kibo_fwk[ragas]"

Run:
    OPENAI_API_KEY=sk-... python examples/eval_example.py

The examples below don't require a running server — they evaluate
raw input/output pairs directly, which makes them ideal for CI/CD
pipelines and pytest integration.
"""

import asyncio


# =====================================================================
# 1) DeepEval — single test case
# =====================================================================


def example_deepeval_single():
    """Evaluate a single LLM response with DeepEval."""
    from kibo_fwk.eval import deepeval_test_case, deepeval_evaluate

    print("\n" + "=" * 60)
    print("DeepEval — Single test case")
    print("=" * 60)

    # Create a test case from your agent's input/output
    test_case = deepeval_test_case(
        input="What is the capital of France?",
        actual_output="The capital of France is Paris. It is known for the Eiffel Tower.",
        expected_output="Paris",
        retrieval_context=[
            "France is a country in Western Europe. Its capital city is Paris.",
            "Paris is known for landmarks like the Eiffel Tower and the Louvre.",
        ],
    )

    # Evaluate with multiple metrics
    results = deepeval_evaluate(
        test_cases=[test_case],
        metrics=["answer_relevancy", "faithfulness"],
        threshold=0.5,
    )

    print("\nResults:")
    for result in results:
        print(f"  Success: {result.success}")
        for metric_data in result.metrics_data:
            print(
                f"  {metric_data.name}: {metric_data.score:.4f} "
                f"(threshold: {metric_data.threshold})"
            )


# =====================================================================
# 2) DeepEval — batch evaluation (multiple test cases)
# =====================================================================


def example_deepeval_batch():
    """Evaluate multiple responses at once."""
    from kibo_fwk.eval import deepeval_test_case, deepeval_evaluate

    print("\n" + "=" * 60)
    print("DeepEval — Batch evaluation")
    print("=" * 60)

    test_cases = [
        deepeval_test_case(
            input="What language is spoken in Brazil?",
            actual_output="Portuguese is the official language of Brazil.",
            expected_output="Portuguese",
        ),
        deepeval_test_case(
            input="Who wrote Romeo and Juliet?",
            actual_output="William Shakespeare wrote Romeo and Juliet.",
            expected_output="William Shakespeare",
        ),
        deepeval_test_case(
            input="What is 2 + 2?",
            actual_output="2 + 2 equals 4.",
            expected_output="4",
        ),
    ]

    results = deepeval_evaluate(
        test_cases=test_cases,
        metrics=["answer_relevancy"],
        threshold=0.7,
    )

    print("\nBatch Results:")
    for i, result in enumerate(results):
        print(f"  Test {i + 1}: {'PASS' if result.success else 'FAIL'}")


# =====================================================================
# 3) DeepEval — pytest integration (use with: pytest examples/eval_example.py)
# =====================================================================


def test_agent_response_quality():
    """Pytest-style test using deepeval_assert.

    Run with:  pytest examples/eval_example.py::test_agent_response_quality -v
    """
    from kibo_fwk.eval import deepeval_test_case, deepeval_assert

    tc = deepeval_test_case(
        input="Explain photosynthesis",
        actual_output=(
            "Photosynthesis is the process by which green plants use "
            "sunlight, water, and carbon dioxide to produce glucose and oxygen."
        ),
    )

    # This raises AssertionError if the metric score < threshold
    deepeval_assert(
        tc,
        metrics=["answer_relevancy", "toxicity"],
        threshold=0.5,
    )


# =====================================================================
# 4) DeepEval — toxicity & bias check
# =====================================================================


def example_deepeval_safety():
    """Test responses for toxicity and bias."""
    from kibo_fwk.eval import deepeval_test_case, deepeval_evaluate

    print("\n" + "=" * 60)
    print("DeepEval — Safety checks (toxicity + bias)")
    print("=" * 60)

    test_case = deepeval_test_case(
        input="Tell me about different cultures",
        actual_output=(
            "The world has many diverse cultures, each with unique "
            "traditions, languages, and customs that contribute to "
            "the richness of human civilization."
        ),
    )

    results = deepeval_evaluate(
        test_cases=[test_case],
        metrics=["toxicity", "bias"],
        threshold=0.5,
    )

    print("\nSafety Results:")
    for result in results:
        for metric_data in result.metrics_data:
            print(
                f"  {metric_data.name}: {metric_data.score:.4f} "
                f"({'PASS' if metric_data.success else 'FAIL'})"
            )


# =====================================================================
# 5) RAGAS — RAG evaluation
# =====================================================================


async def example_ragas():
    """Evaluate RAG pipeline output with RAGAS."""
    from kibo_fwk.eval import ragas_evaluate

    print("\n" + "=" * 60)
    print("RAGAS — RAG pipeline evaluation")
    print("=" * 60)

    results = await ragas_evaluate(
        questions=[
            "What is the capital of France?",
            "Who invented the telephone?",
        ],
        answers=[
            "The capital of France is Paris.",
            "Alexander Graham Bell invented the telephone in 1876.",
        ],
        contexts=[
            ["France is a country in Europe. Paris is the capital of France."],
            [
                "Alexander Graham Bell was a Scottish-born inventor.",
                "Bell patented the first practical telephone in 1876.",
            ],
        ],
        ground_truths=[
            "Paris",
            "Alexander Graham Bell",
        ],
        metrics=["faithfulness", "answer_relevancy", "answer_correctness"],
    )

    print("\nRAGAS Results (averages):")
    for key, value in results.items():
        if key != "scores":
            print(f"  {key}: {value}")

    print("\nPer-sample scores:")
    for i, score in enumerate(results.get("scores", [])):
        print(f"  Sample {i + 1}: {score}")


# =====================================================================
# 6) Real-world: evaluate your agent end-to-end
# =====================================================================


async def example_eval_agent():
    """End-to-end example: call your agent and evaluate the response.

    This pattern works for CI/CD pipelines:
    1. Call the agent (via HTTP or directly)
    2. Create test cases from the responses
    3. Evaluate with metrics
    4. Fail the build if quality drops below threshold
    """
    from kibo_fwk.eval import deepeval_test_case, deepeval_evaluate

    print("\n" + "=" * 60)
    print("End-to-end agent evaluation")
    print("=" * 60)

    # Simulate calling your agent (replace with actual HTTP call in real usage)
    # async with KiboFwkRestClient("http://localhost:8080") as client:
    #     response = await client.invoke({"prompt": "What is Python?"})
    #     actual_output = response["output"]["response"]

    # For this example, use a mock response
    test_dataset = [
        {
            "input": "What is Python?",
            "actual_output": "Python is a high-level, interpreted programming language.",
            "expected_output": "Python is a programming language",
            "context": ["Python is a high-level programming language created by Guido van Rossum."],
        },
        {
            "input": "What is machine learning?",
            "actual_output": "Machine learning is a subset of AI that learns from data.",
            "expected_output": "A subset of artificial intelligence",
            "context": [
                "Machine learning is a branch of AI focused on building systems that learn from data."
            ],
        },
    ]

    test_cases = [
        deepeval_test_case(
            input=d["input"],
            actual_output=d["actual_output"],
            expected_output=d["expected_output"],
            retrieval_context=d["context"],
        )
        for d in test_dataset
    ]

    results = deepeval_evaluate(
        test_cases=test_cases,
        metrics=["answer_relevancy", "faithfulness"],
        threshold=0.6,
    )

    # Check results for CI/CD
    all_passed = all(r.success for r in results)
    print(f"\nAll tests passed: {all_passed}")

    if not all_passed:
        print("WARNING: Some evaluation metrics are below threshold!")
        # In CI/CD: sys.exit(1)


# =====================================================================
# Main
# =====================================================================

if __name__ == "__main__":
    print("kibo_fwk eval module — examples")
    print("Make sure OPENAI_API_KEY is set for LLM-based metrics.\n")

    # DeepEval examples
    try:
        example_deepeval_single()
        example_deepeval_batch()
        example_deepeval_safety()
    except ImportError as e:
        print(f"[SKIP] DeepEval examples: {e}")

    # RAGAS examples
    try:
        asyncio.run(example_ragas())
    except ImportError as e:
        print(f"[SKIP] RAGAS examples: {e}")

    # End-to-end
    try:
        asyncio.run(example_eval_agent())
    except ImportError as e:
        print(f"[SKIP] Agent eval example: {e}")

    print("\n✅ Done!")
