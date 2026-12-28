"""Access log of Hypercorn without the excluded endpoints, also in worker processes."""

from __future__ import annotations

from typing import Any

from hypercorn.logging import Logger

from kibo_fwk.shared.asgi import EndpointFilter

__all__ = ["FilteredLogger"]


class FilteredLogger(Logger):
    """Each process builds its own logger from the ``Config`` it receives."""

    def __init__(self, config: Any) -> None:
        super().__init__(config)
        if self.access_logger is not None:
            self.access_logger.addFilter(EndpointFilter(config.access_log_exclude))
