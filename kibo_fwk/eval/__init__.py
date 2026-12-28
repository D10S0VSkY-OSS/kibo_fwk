"""LLM evaluation helpers for kibo_fwk — DeepEval & RAGAS.

Thin accelerator layer over **DeepEval** and **RAGAS**.  Provides
convenience functions to create test cases, choose metrics, and run
evaluations without limiting access to the underlying libraries.

Install the extras you need::

    uv add "kibo_fwk[deepeval]"       # DeepEval only
    uv add "kibo_fwk[ragas]"          # RAGAS only
    uv add "kibo_fwk[eval]"           # Both

Quick usage — DeepEval::

    from kibo_fwk.eval import deepeval_test_case, deepeval_evaluate

    test_case = deepeval_test_case(
        input="What is the capital of France?",
        actual_output="The capital of France is Paris.",
    )
    results = deepeval_evaluate(test_cases=[test_case], metrics=["answer_relevancy"])
    print(results)

Quick usage — RAGAS::

    from kibo_fwk.eval import ragas_evaluate

    results = await ragas_evaluate(
        questions=["What is the capital of France?"],
        answers=["The capital of France is Paris."],
        contexts=[["France is a country in Europe. Its capital is Paris."]],
        metrics=["faithfulness", "answer_relevancy"],
    )
    print(results)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Union, cast
import inspect

from kibo_fwk.shared.logger import create_logger

logger = create_logger("kibo_fwk.eval")

# ---------------------------------------------------------------------------
# Optional dependency detection
# ---------------------------------------------------------------------------

try:
    import deepeval  # noqa: F401
    from deepeval.test_case import LLMTestCase
    from deepeval.metrics import (
        AnswerRelevancyMetric,
        FaithfulnessMetric,
        ContextualPrecisionMetric,
        ContextualRecallMetric,
        HallucinationMetric,
        ToxicityMetric,
        BiasMetric,
    )

    _deepeval_evaluate = getattr(deepeval, "evaluate", None)  # type: ignore[assignment]
    _deepeval_assert_test = getattr(deepeval, "assert_test", None)  # type: ignore[assignment]

    _DEEPEVAL_AVAILABLE = True
except ModuleNotFoundError:
    _DEEPEVAL_AVAILABLE = False

try:
    import ragas  # noqa: F401

    _RAGAS_AVAILABLE = True
except ModuleNotFoundError:
    _RAGAS_AVAILABLE = False


def _check_deepeval() -> None:
    """Raise ImportError with a helpful message if deepeval is missing."""
    if not _DEEPEVAL_AVAILABLE:
        raise ImportError(
            "DeepEval support requires the 'deepeval' package. "
            'Install with: uv add "kibo_fwk[deepeval]" '
            "(or: uv sync --extra deepeval)."
        )


def _check_ragas() -> None:
    """Raise ImportError with a helpful message if ragas is missing."""
    if not _RAGAS_AVAILABLE:
        raise ImportError(
            "RAGAS support requires the 'ragas' package. "
            'Install with: uv add "kibo_fwk[ragas]" '
            "(or: uv sync --extra ragas)."
        )


# ---------------------------------------------------------------------------
# DeepEval metric registry
# ---------------------------------------------------------------------------

_DEEPEVAL_METRICS_REGISTRY: Dict[str, Any] = {}

if _DEEPEVAL_AVAILABLE:
    _DEEPEVAL_METRICS_REGISTRY = {
        "answer_relevancy": AnswerRelevancyMetric,
        "faithfulness": FaithfulnessMetric,
        "contextual_precision": ContextualPrecisionMetric,
        "contextual_recall": ContextualRecallMetric,
        "hallucination": HallucinationMetric,
        "toxicity": ToxicityMetric,
        "bias": BiasMetric,
    }


def _resolve_deepeval_metrics(
    names: Sequence[str],
    threshold: float = 0.5,
    model: Optional[str] = None,
) -> List[Any]:
    """Resolve metric names to DeepEval metric instances.

    Args:
        names: Metric names (e.g. ``["answer_relevancy", "faithfulness"]``).
        threshold: Minimum passing score for all metrics (default 0.5).
        model: LLM model to use for evaluation (e.g. ``"gpt-4o-mini"``).
            If ``None``, uses DeepEval's default.

    Returns:
        List of instantiated DeepEval metric objects.
    """
    metrics = []
    kwargs: Dict[str, Any] = {
        "threshold": threshold,
        **{k: v for k, v in {"model": model}.items() if v is not None},
    }

    for name in names:
        metric_cls = _DEEPEVAL_METRICS_REGISTRY.get(name)
        if metric_cls is None:
            available = ", ".join(sorted(_DEEPEVAL_METRICS_REGISTRY.keys()))
            raise ValueError(
                f"Unknown DeepEval metric '{name}'. "
                f"Available metrics: {available}. "
                f"You can also pass DeepEval metric instances directly."
            )
        # Disable Confident AI cloud logging — metrics are run locally only.
        # _log_metric_to_confident is a deepeval internal param; skip if not supported.
        import inspect as _inspect

        cls_sig = _inspect.signature(metric_cls.__init__)
        local_kwargs = dict(kwargs)
        if "_log_metric_to_confident" in cls_sig.parameters:
            local_kwargs["_log_metric_to_confident"] = False
        metrics.append(metric_cls(**local_kwargs))
    return metrics


def _resolve_deepeval_metrics_mixed(
    metrics: List[Any],
    threshold: float = 0.5,
    model: Optional[str] = None,
) -> List[Any]:
    """Resolve a mixed list of metric names (str) and instances into instances."""
    resolved: List[Any] = []
    for m in metrics:
        if isinstance(m, str):
            resolved.extend(_resolve_deepeval_metrics([m], threshold=threshold, model=model))
        else:
            resolved.append(m)
    return resolved


# ---------------------------------------------------------------------------
# Public API — DeepEval
# ---------------------------------------------------------------------------

__all__ = [
    # DeepEval
    "deepeval_test_case",
    "deepeval_evaluate",
    "deepeval_assert",
    "DEEPEVAL_METRICS",
    # RAGAS
    "ragas_evaluate",
    "RAGAS_METRICS",
]


DEEPEVAL_METRICS = [
    "answer_relevancy",
    "faithfulness",
    "contextual_precision",
    "contextual_recall",
    "hallucination",
    "toxicity",
    "bias",
]
"""List of available DeepEval metric names."""

RAGAS_METRICS = [
    "faithfulness",
    "answer_relevancy",
    "context_precision",
    "context_recall",
    "answer_correctness",
    "answer_similarity",
]
"""List of available RAGAS metric names."""


def deepeval_test_case(
    input: str,
    actual_output: str,
    *,
    expected_output: Optional[str] = None,
    context: Optional[List[str]] = None,
    retrieval_context: Optional[List[str]] = None,
    **kwargs: Any,
) -> Any:
    """Create a DeepEval ``LLMTestCase``.

    Thin wrapper so you don't need to import from deepeval directly.

    Args:
        input: The user query / prompt.
        actual_output: The LLM's actual response.
        expected_output: The expected (ground truth) response.
        context: Ground truth context strings (for contextual metrics).
        retrieval_context: Retrieved context strings (for RAG metrics).
        **kwargs: Extra fields forwarded to ``LLMTestCase()``.

    Returns:
        A ``deepeval.test_case.LLMTestCase`` instance.

    Example::

        tc = deepeval_test_case(
            input="What is Paris?",
            actual_output="Paris is the capital of France.",
            retrieval_context=["Paris is the capital of France."],
        )
    """
    _check_deepeval()
    return LLMTestCase(
        input=input,
        actual_output=actual_output,
        expected_output=expected_output,
        context=context,
        retrieval_context=retrieval_context,
        **kwargs,
    )


def deepeval_evaluate(
    test_cases: Union[Any, List[Any]],
    metrics: Optional[Union[List[str], List[Any]]] = None,
    *,
    threshold: float = 0.5,
    model: Optional[str] = None,
    print_results: bool = True,
    **kwargs: Any,
) -> List[Any]:
    """Run DeepEval evaluation on one or more test cases.

    Args:
        test_cases: A single ``LLMTestCase`` or list of them.
        metrics: Metric names (strings) or pre-built metric instances.
            If ``None``, defaults to ``["answer_relevancy"]``.
        threshold: Minimum passing score for string-based metrics.
        model: LLM model for evaluation (e.g. ``"gpt-4o-mini"``).
        print_results: Whether to print results to console.
        **kwargs: Extra kwargs forwarded to ``deepeval.evaluate()``.

    Returns:
        List of ``TestResult`` objects from DeepEval.

    Example::

        results = deepeval_evaluate(
            test_cases=[tc1, tc2],
            metrics=["answer_relevancy", "faithfulness"],
            threshold=0.7,
        )
        for r in results:
            print(r.success, r.metrics_data)
    """
    _check_deepeval()

    if not isinstance(test_cases, list):
        test_cases = [test_cases]

    if metrics is None:
        metrics = ["answer_relevancy"]

    resolved_metrics = _resolve_deepeval_metrics_mixed(metrics, threshold, model)

    if _deepeval_evaluate is None:
        raise RuntimeError("deepeval.evaluate not available in this version")

    # Disable Confident AI cloud upload so evaluation runs fully locally.
    # deepeval reads API_KEY (a generic env var name) as its Confident AI key,
    # which causes ConfidentApiError when API_KEY is set to an unrelated service
    # key. We temporarily clear it from deepeval's Settings singleton for the
    # duration of this call, then restore it.
    _saved_api_key = None
    _settings = None
    try:
        from deepeval.config.settings import get_settings  # lazy: optional dep

        _settings = get_settings()
        _settings.CONFIDENT_API_KEY = None
        _saved_api_key = _settings.API_KEY  # deepeval 4 dropped it: the except skips it
        _settings.API_KEY = None
    except Exception:
        pass

    try:
        # Some deepeval versions don't accept print_results; filter by signature
        sig = inspect.signature(_deepeval_evaluate)  # type: ignore[arg-type]
        call_kwargs: Dict[str, Any] = {
            "test_cases": test_cases,
            "metrics": resolved_metrics,
            **kwargs,
        }
        if "print_results" in sig.parameters:
            call_kwargs["print_results"] = print_results
        raw = cast(Any, _deepeval_evaluate)(**call_kwargs)
    finally:
        if hasattr(_settings, "API_KEY"):
            cast(Any, _settings).API_KEY = _saved_api_key
    # Normalise across deepeval versions so callers always get a flat
    # list of TestResult objects (each with .success / .metrics_data).
    #  • deepeval <3  → returns List[TestResult]
    #  • deepeval 3.x → returns EvaluationResult (has .test_results)
    #  • some builds  → returns (EvaluationResult, metadata) tuple
    if isinstance(raw, tuple):
        raw = raw[0]
    if hasattr(raw, "test_results"):
        raw = raw.test_results
    if not isinstance(raw, list):
        raw = [raw]
    return raw


def deepeval_assert(
    test_case: Any,
    metrics: Optional[Union[List[str], List[Any]]] = None,
    *,
    threshold: float = 0.5,
    model: Optional[str] = None,
) -> None:
    """Assert a test case passes all metrics (raises on failure).

    Designed for use in pytest tests::

        def test_my_agent():
            tc = deepeval_test_case(
                input="What is Paris?",
                actual_output=agent_response,
            )
            deepeval_assert(tc, metrics=["answer_relevancy", "toxicity"])

    Args:
        test_case: A ``LLMTestCase``.
        metrics: Metric names or instances.
        threshold: Minimum passing score.
        model: LLM model for evaluation.

    Raises:
        AssertionError: If any metric fails.
    """
    _check_deepeval()

    if metrics is None:
        metrics = ["answer_relevancy"]

    resolved_metrics = _resolve_deepeval_metrics_mixed(metrics, threshold, model)

    from typing import Any, cast as _cast_any

    for metric in resolved_metrics:
        if _deepeval_assert_test is None:
            raise RuntimeError("deepeval.assert_test not available in this version")
        _cast_any(Any, _deepeval_assert_test)(test_case, [metric])


# ---------------------------------------------------------------------------
# Public API — RAGAS
# ---------------------------------------------------------------------------

_RAGAS_METRICS_REGISTRY: Dict[str, Any] = {}


def _init_ragas_registry() -> None:
    """Lazily initialise the RAGAS metrics registry."""
    global _RAGAS_METRICS_REGISTRY
    if _RAGAS_METRICS_REGISTRY:
        return  # already initialised

    from ragas.metrics import (
        Faithfulness,
        ResponseRelevancy,
        LLMContextPrecisionWithoutReference,
        LLMContextRecall,
        AnswerCorrectness,
        SemanticSimilarity,
    )

    _RAGAS_METRICS_REGISTRY = {
        "faithfulness": Faithfulness(),
        "answer_relevancy": ResponseRelevancy(),
        "context_precision": LLMContextPrecisionWithoutReference(),
        "context_recall": LLMContextRecall(),
        "answer_correctness": AnswerCorrectness(),
        "answer_similarity": SemanticSimilarity(),
    }


def _resolve_ragas_metrics(names: Sequence[str]) -> List[Any]:
    """Resolve metric names to RAGAS metric instances."""
    _init_ragas_registry()
    metrics = []
    for name in names:
        metric = _RAGAS_METRICS_REGISTRY.get(name)
        if metric is None:
            available = ", ".join(sorted(_RAGAS_METRICS_REGISTRY.keys()))
            raise ValueError(
                f"Unknown RAGAS metric '{name}'. "
                f"Available: {available}. "
                f"You can also pass RAGAS metric instances directly."
            )
        metrics.append(metric)
    return metrics


def _resolve_ragas_metrics_mixed(metrics: List[Any]) -> List[Any]:
    """Resolve a mixed list of metric names (str) and instances into instances."""
    resolved: List[Any] = []
    for m in metrics:
        if isinstance(m, str):
            resolved.extend(_resolve_ragas_metrics([m]))
        else:
            resolved.append(m)
    return resolved


def _default_ragas_embeddings(metrics: List[Any]) -> Optional[Any]:
    """OpenAI embeddings when a metric needs them and brings none.

    The ones ragas 0.4 picks by itself lack the methods its own metrics call, so
    answer_relevancy, answer_correctness and answer_similarity came back as NaN.
    """
    from ragas.metrics.base import MetricWithEmbeddings

    needed = any(isinstance(m, MetricWithEmbeddings) and m.embeddings is None for m in metrics)
    if not needed:
        return None
    from langchain_openai import OpenAIEmbeddings  # a dependency of ragas

    return OpenAIEmbeddings(model="text-embedding-3-small")


async def ragas_evaluate(
    questions: List[str],
    answers: List[str],
    contexts: Optional[List[List[str]]] = None,
    ground_truths: Optional[List[str]] = None,
    metrics: Optional[Union[List[str], List[Any]]] = None,
    *,
    llm: Optional[Any] = None,
    embeddings: Optional[Any] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Run RAGAS evaluation on a set of questions/answers.

    Args:
        questions: List of user queries.
        answers: List of LLM responses (same order as questions).
        contexts: List of context lists per question (for RAG eval).
        ground_truths: List of expected answers (for correctness metrics).
        metrics: Metric names (strings) or pre-built RAGAS metric instances.
            If ``None``, defaults to ``["faithfulness", "answer_relevancy"]``.
        llm: LangChain LLM to use for evaluation (e.g. ``ChatOpenAI``).
            If ``None``, RAGAS uses its default.
        embeddings: LangChain embeddings model for similarity metrics.
            If ``None``, OpenAI ``text-embedding-3-small``.
        **kwargs: Extra kwargs forwarded to ``ragas.evaluate()``.

    Returns:
        Dict with metric scores, e.g.::

            {
                "faithfulness": 0.92,
                "answer_relevancy": 0.87,
                "scores": [
                    {"faithfulness": 0.95, "answer_relevancy": 0.85},
                    {"faithfulness": 0.89, "answer_relevancy": 0.89},
                ],
            }

    Example::

        results = await ragas_evaluate(
            questions=["What is Python?"],
            answers=["Python is a programming language."],
            contexts=[["Python is a high-level programming language."]],
            metrics=["faithfulness", "answer_relevancy"],
        )
    """
    _check_ragas()

    from ragas import aevaluate as _ragas_evaluate
    from ragas import EvaluationDataset, SingleTurnSample

    if metrics is None:
        metrics = ["faithfulness", "answer_relevancy"]

    resolved_metrics = _resolve_ragas_metrics_mixed(metrics)

    # Build dataset
    samples = []
    for i, (q, a) in enumerate(zip(questions, answers)):
        optional = {
            k: v
            for k, v in {
                "retrieved_contexts": cast(Any, contexts[i])
                if contexts is not None and i < len(contexts)
                else None,
                "reference": cast(Any, ground_truths[i])
                if ground_truths is not None and i < len(ground_truths)
                else None,
            }.items()
            if v is not None
        }
        samples.append(SingleTurnSample(user_input=q, response=a, **optional))

    dataset = EvaluationDataset(samples=samples)

    if embeddings is None:
        embeddings = _default_ragas_embeddings(resolved_metrics)

    # Build evaluate kwargs
    eval_kwargs: Dict[str, Any] = {
        **kwargs,
        **{k: v for k, v in {"llm": llm, "embeddings": embeddings}.items() if v is not None},
    }

    from typing import Any as _Any, cast as _cast

    result = await _cast(_Any, _ragas_evaluate)(
        dataset=dataset,
        metrics=resolved_metrics,
        **eval_kwargs,
    )

    # Format output
    output: Dict[str, Any] = {}
    scores_df: Any = result.to_pandas()

    # ragas names some metrics differently ("context_precision" comes back as
    # "llm_context_precision_without_reference"): answer with the name asked for.
    names = {
        getattr(m, "name", str(m)): asked if isinstance(asked, str) else getattr(m, "name", str(m))
        for m, asked in zip(resolved_metrics, metrics)
    }
    scores_df = scores_df.rename(columns=names)
    metric_names = [name for name in names.values() if name in scores_df.columns]

    # Aggregate averages
    for name in metric_names:
        output[name] = round(float(scores_df[name].mean()), 4)
        if missing := int(scores_df[name].isna().sum()):
            logger.warning("RAGAS gave no %s score for %d sample(s)", name, missing)

    # Per-sample scores (flat comprehension — no nested loop)
    output["scores"] = [
        {name: round(float(row[name]), 4) for name in metric_names}
        for _, row in scores_df.iterrows()
    ]

    return output
