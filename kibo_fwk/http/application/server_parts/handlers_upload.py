from __future__ import annotations

import inspect
import logging
import time

from starlette.responses import Response

from kibo_fwk.http.application.server_parts.response_builder import ResponseBuilder
from kibo_fwk.http.infrastructure._streaming import streaming_response
from kibo_fwk.shared.entities import InvokeResponse, InvokeResponseMetadata


async def handle_upload(app, request) -> Response:
    """POST /upload/{name} — multipart file upload."""
    name = request.path_params["name"]
    handler = app._registry.uploads.get(name)
    if not handler:
        return ResponseBuilder.error(
            404, {"detail": "No upload handler registered for '%s'" % name}
        )

    context = app._context_factory.build(request)
    start = time.time()
    try:
        async with app._uploader.process(request) as payload:
            result = await app._dispatcher.run_with_timeout(
                handler,
                payload,
                context,
                app._limits.invoke_timeout_s_normalized,
            )
            duration = time.time() - start
            app._log(
                logging.INFO,
                "Upload '%s' completed (%.3fs, %d file(s))"
                % (name, duration, len(payload["files"])),
                context,
                llm_usage=getattr(context, "_llm_usage", None),
            )
            if inspect.isasyncgen(result) or inspect.isgenerator(result):
                return streaming_response(result, context.request_id)
            response = InvokeResponse(
                output=result,
                callback_events=[],
                metadata=InvokeResponseMetadata(
                    run_id=context.request_id,
                    feedback_tokens=[],
                ),
            )
            return ResponseBuilder.raw_json(response.model_dump_json())
    except Exception as exc:
        status, body = app._components.error_handler.handle(exc)
        app._log(logging.ERROR, str(exc), context)
        return ResponseBuilder.error(status, body)
