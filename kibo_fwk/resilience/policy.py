"""Qué se reintenta y con qué cadencia."""

from __future__ import annotations

from dataclasses import dataclass, field

import httpx

DEFAULT_RETRY_STATUSES: frozenset[int] = frozenset({408, 425, 429, 500, 502, 503, 504})


class RetryableError(Exception):
    """Fallo transitorio; ``retry_after`` (segundos) manda sobre el backoff."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class TransientHttpError(RetryableError):
    """Respuesta HTTP con un estado que merece reintento (5xx, 429...)."""

    def __init__(self, response: httpx.Response, *, retry_after: float | None) -> None:
        super().__init__(
            f"{response.request.method} {response.request.url} -> {response.status_code}",
            retry_after=retry_after,
        )
        self.response = response
        self.status_code = response.status_code


@dataclass(frozen=True)
class RetryPolicy:
    """Backoff exponencial con jitter completo, acotado por intentos y tiempo."""

    max_attempts: int = 5
    initial_seconds: float = 0.5
    max_seconds: float = 30.0
    multiplier: float = 2.0
    jitter_seconds: float = 0.5
    max_total_seconds: float | None = 120.0
    retry_statuses: frozenset[int] = field(default=DEFAULT_RETRY_STATUSES)


def is_retryable(error: BaseException) -> bool:
    """Errores de transporte (timeouts, conexión) y los marcados como transitorios."""
    return isinstance(error, RetryableError | httpx.TransportError)
