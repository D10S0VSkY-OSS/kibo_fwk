"""HTTP application layer: orchestration and use-case composition.

Contains thin application services / orchestrators:
- KiboFwkRestApp (composition of ports/adapters & route wiring)
- HTTP client
"""

from __future__ import annotations

from kibo_fwk.http.application.server import KiboFwkRestApp
from kibo_fwk.http.application.client import KiboFwkRestClient

__all__ = [
    "KiboFwkRestApp",
    "KiboFwkRestClient",
]
