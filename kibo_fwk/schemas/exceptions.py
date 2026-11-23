"""Domain exceptions shared across all Kibo agents."""

from __future__ import annotations


class LLMCallBudgetExceededError(Exception):
    """Raised when the orchestration-wide LLM call budget is exhausted."""

    def __init__(self, *, budget_key: str = "", limit: int = 0) -> None:
        self.budget_key = budget_key
        self.limit = limit
        detail = f" (key={budget_key}, limit={limit})" if budget_key else ""
        super().__init__(f"LLM call budget exceeded{detail}")


__all__ = ["LLMCallBudgetExceededError"]
