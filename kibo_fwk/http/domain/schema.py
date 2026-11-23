"""Pydantic schemas for HTTP server configuration.

Groups constructor parameters of ``KiboFwkRestApp`` into a
single, well-typed object that can be built incrementally, serialized,
or validated by Pydantic.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class HttpServerParams(BaseModel):
    """Grouped parameters for :class:`~kibo_fwk.http.server.KiboFwkRestApp`.

    Example::

        from kibo_fwk.http.domain.schema import HttpServerParams
        from kibo_fwk.http.domain.config import ServerLimits

        params = HttpServerParams(
            api_keys={"sk-my-key": "web-app"},
            debug=True,
        )
        app = KiboFwkRestApp(params=params, limits=ServerLimits(invoke_timeout_s=60))
    """

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    debug: bool = False
    api_keys: Optional[Dict[str, str]] = Field(default=None, exclude=True, repr=False)
    middleware: Optional[List[Any]] = None
    # Optional OAuth configuration (single-tenant Azure or local)
    oauth: Optional[Any] = None
    # Set to False to skip the built-in LangServe routes (invoke/stream/batch/etc.)
    # and serve only your @app.route custom endpoints.
    default_routes: bool = True
