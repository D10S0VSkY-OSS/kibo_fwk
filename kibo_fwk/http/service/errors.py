"""Envoltura de error única para todos los servicios.

Cuerpo: ``{"error": {code, message, status, request_id, timestamp, [fields],
[report_url]}, "detail": message}`` (``detail`` se conserva para clientes
antiguos). Los 500 nunca exponen el mensaje interno; el resto de 5xx los
levanta el código del servicio a propósito y conservan su texto. Todo error
queda en el log con el identificador de petición.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from starlette.responses import JSONResponse

from kibo_fwk.http.service.request_id import request_id_of

GENERIC_5XX_MESSAGE = "Something went wrong on our side. Please try again later."
_STATUS_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMIT_EXCEEDED",
}
logger = logging.getLogger("kibo_fwk.http.errors")


class ServiceError(Exception):
    """Error de negocio con estado, código estable y mensaje apto para el cliente."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        safe_for_client: bool = True,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.safe_for_client = safe_for_client
        self.headers = dict(headers or {})


def status_to_code(status_code: int) -> str:
    fallback = "INTERNAL_ERROR" if status_code >= 500 else "CLIENT_ERROR"
    return _STATUS_CODES.get(status_code, fallback)


def error_body(
    status_code: int,
    message: str,
    *,
    code: str,
    request_id: str,
    fields: list[dict[str, Any]] | None = None,
    report_url: str | None = None,
    detail: Any = None,
) -> dict[str, Any]:
    """La envoltura como dict, para quien necesite añadir claves de compatibilidad."""
    error: dict[str, Any] = {
        "code": code,
        "message": message,
        "status": status_code,
        "request_id": request_id,
        "timestamp": datetime.now(UTC).isoformat(),
    }
    if fields:
        error["fields"] = fields
    if report_url:
        error["report_url"] = report_url
    return {"error": error, "detail": message if detail is None else detail}


def error_response(
    status_code: int,
    message: str,
    *,
    code: str,
    request_id: str,
    fields: list[dict[str, Any]] | None = None,
    headers: Mapping[str, str] | None = None,
    report_url: str | None = None,
    detail: Any = None,
) -> JSONResponse:
    body = error_body(
        status_code,
        message,
        code=code,
        request_id=request_id,
        fields=fields,
        report_url=report_url,
        detail=detail,
    )
    response_headers = {"X-Request-ID": request_id, **(headers or {})}
    return JSONResponse(body, status_code=status_code, headers=response_headers)


def _log(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    *,
    exc_info: bool = False,
) -> None:
    level = logging.ERROR if status_code >= 500 else logging.WARNING
    logger.log(
        level,
        "[%s] %s %s -> %d %s: %s",
        request_id_of(request),
        request.method,
        request.url.path,
        status_code,
        code,
        message,
        exc_info=exc_info,
    )


def _report_url(request: Request) -> str | None:
    return getattr(request.app.state, "error_report_url", None)


def handle_service_error(request: Request, exc: ServiceError) -> JSONResponse:
    _log(request, exc.status_code, exc.code, exc.message, exc_info=exc.status_code >= 500)
    message = exc.message if exc.safe_for_client else GENERIC_5XX_MESSAGE
    return error_response(
        exc.status_code,
        message,
        code=exc.code,
        request_id=request_id_of(request),
        headers=exc.headers,
        report_url=_report_url(request),
    )


def _code_and_message(exc: HTTPException) -> tuple[str, str, dict[str, Any] | None]:
    """Un ``detail`` dict estructurado (``{"code", "message"}``) se respeta y se
    devuelve entero; un texto se envuelve con el código derivado del estado."""
    if isinstance(exc.detail, dict):
        code = str(exc.detail.get("code", status_to_code(exc.status_code)))
        return code, str(exc.detail.get("message", exc.detail)), exc.detail
    return status_to_code(exc.status_code), str(exc.detail), None


def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
    code, message, structured = _code_and_message(exc)
    _log(request, exc.status_code, code, message)
    if exc.status_code == 500:
        code, message = "INTERNAL_ERROR", GENERIC_5XX_MESSAGE
    return error_response(
        exc.status_code,
        message,
        code=code,
        request_id=request_id_of(request),
        headers=exc.headers,
        report_url=_report_url(request),
        detail=structured,
    )


def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    fields = [
        {
            "loc": [str(part) for part in err.get("loc", ())],
            "msg": str(err.get("msg", "invalid")).removeprefix("Value error, "),
        }
        for err in exc.errors()
    ]
    summary = "; ".join(_field_sentence(field) for field in fields)
    message = f"Validation failed: {summary}" if fields else "Validation failed."
    _log(request, 422, "VALIDATION_ERROR", message)
    return error_response(
        422,
        message,
        code="VALIDATION_ERROR",
        request_id=request_id_of(request),
        fields=fields,
        report_url=_report_url(request),
    )


def _field_sentence(field: dict[str, Any]) -> str:
    path = field["loc"][1:] if field["loc"][:1] == ["body"] else field["loc"]
    location = " -> ".join(path)
    return f"{location}: {field['msg']}" if location else field["msg"]


def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    _log(request, 500, "INTERNAL_ERROR", repr(exc), exc_info=True)
    return error_response(
        500,
        GENERIC_5XX_MESSAGE,
        code="INTERNAL_ERROR",
        request_id=request_id_of(request),
        report_url=_report_url(request),
    )


_HANDLERS: tuple[tuple[type[Exception], Any], ...] = (
    (ServiceError, handle_service_error),
    (HTTPException, handle_http_exception),
    (RequestValidationError, handle_validation_error),
    (Exception, handle_unexpected),
)


def install_error_handlers(app: FastAPI, *, report_url: str | None = None) -> None:
    app.state.error_report_url = report_url
    for exception_type, handler in _HANDLERS:
        app.add_exception_handler(exception_type, handler)
