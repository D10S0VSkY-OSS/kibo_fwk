"""Standard SSE streaming helper with error classification."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncGenerator

from starlette.responses import StreamingResponse

from kibo_fwk.schemas.exceptions import LLMCallBudgetExceededError

logger = logging.getLogger(__name__)

# X-Accel-Buffering: without it nginx holds the events until the response ends.
SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def _sse_error(message: str) -> str:
    """Format an error as an SSE data line with the standard wire shape."""
    event = ["values", {"error": message}]
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


async def sse_stream_response(
    generator: AsyncGenerator[str, None],
) -> StreamingResponse:
    """Wrap a chat stream with standard error handling and SSE headers.

    Catches common agent errors and emits user-facing error events in the
    standard ``["values", {"error": "..."}]`` wire format so the chatbot
    frontend can display them. Unknown exceptions are logged server-side
    with a generic user message.
    """

    async def _stream() -> AsyncGenerator[str, None]:
        try:
            async for chunk in generator:
                yield chunk
        except LLMCallBudgetExceededError:
            logger.warning("LLM budget exceeded during stream")
            yield _sse_error(
                "Se ha superado el límite de llamadas para esta consulta. Intenta reformular la pregunta."
            )
        except TimeoutError:
            logger.warning("Stream timed out")
            yield _sse_error("La solicitud ha tardado demasiado. Intenta de nuevo.")
        except Exception:
            logger.exception("Stream failed")
            yield _sse_error("[Error interno — revisa los logs del servidor]")

    return StreamingResponse(_stream(), media_type="text/event-stream", headers=SSE_HEADERS)


__all__ = ["sse_stream_response"]
