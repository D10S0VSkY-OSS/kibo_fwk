from __future__ import annotations

from typing import Any

from pydantic_core import to_json
from starlette.responses import JSONResponse, Response, StreamingResponse


class ResponseBuilder:
    """Internal helper — wraps Starlette responses. Not part of the public API."""

    @staticmethod
    def json(data: Any, status_code: int = 200) -> Response:
        # One pass, Pydantic models included; NaN has no JSON form, so it goes out as null.
        return ResponseBuilder.raw_json(to_json(data, inf_nan_mode="null"), status_code)

    @staticmethod
    def raw_json(content: str | bytes, status_code: int = 200) -> Response:
        return Response(content, media_type="application/json", status_code=status_code)

    @staticmethod
    def stream(content_iter: Any, media_type: str = "text/event-stream") -> Response:
        return StreamingResponse(content_iter, media_type=media_type)

    @staticmethod
    def error(status_code: int, detail: dict) -> Response:
        return JSONResponse(detail, status_code=status_code)
