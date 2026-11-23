from __future__ import annotations

import inspect
import time
from typing import Any
import logging
import uuid
import asyncio

from starlette.responses import Response

from kibo_fwk.http.application.server_parts.collaborators import to_log_entry
from kibo_fwk.http.application.server_parts.response_builder import ResponseBuilder
from kibo_fwk.http.infrastructure._streaming import streaming_response
from kibo_fwk.shared.entities import (
    InvokeResponse,
    InvokeResponseMetadata,
    BatchResponse,
    BatchResponseMetadata,
)


async def handle_invoke(app, request) -> Response:
    context = app._context_factory.build(request)
    start = time.time()
    try:
        invoke_req = await app._parser.parse_invoke(request)
        handler = app._registry.main
        if not handler:
            return ResponseBuilder.error(500, {"detail": "No entrypoint defined"})
        result = await app._dispatcher.run_with_timeout(
            handler,
            invoke_req.input,
            context,
            app._limits.invoke_timeout_s_normalized,
        )
        duration = time.time() - start
        if inspect.isgenerator(result) or inspect.isasyncgen(result):
            return ResponseBuilder.error(
                400, {"detail": "Handler returned a stream. Use POST /stream instead."}
            )
        app._log(
            logging.INFO,
            "Invoke completed (%.3fs)" % duration,
            context,
            llm_usage=getattr(context, "_llm_usage", None),
        )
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


async def handle_stream(app, request) -> Response:
    context = app._context_factory.build(request)
    start = time.time()
    try:
        invoke_req = await app._parser.parse_invoke(request)
        handler = app._registry.main
        if not handler:
            return ResponseBuilder.error(500, {"detail": "No entrypoint defined"})
        result = await app._dispatcher.run_with_timeout(
            handler,
            invoke_req.input,
            context,
            app._limits.stream_timeout_s_normalized,
        )
        if not inspect.isasyncgen(result) and not inspect.isgenerator(result):
            app._log(
                logging.INFO,
                "Stream completed (non-streaming handler, %.3fs)" % (time.time() - start),
                context,
                llm_usage=getattr(context, "_llm_usage", None),
            )
        return streaming_response(result, context.request_id)
    except Exception as exc:
        status, body = app._components.error_handler.handle(exc)
        app._log(logging.ERROR, str(exc), context)
        return ResponseBuilder.error(status, body)


async def handle_stream_log(app, request) -> Response:
    context = app._context_factory.build(request)
    try:
        invoke_req = await app._parser.parse_invoke(request)
        handler = app._registry.stream_log or app._registry.main
        if not handler:
            return ResponseBuilder.error(500, {"detail": "No entrypoint defined"})
        result = await app._dispatcher.run_with_timeout(
            handler,
            invoke_req.input,
            context,
            app._limits.stream_timeout_s_normalized,
        )
        return streaming_response(result, context.request_id, transform=to_log_entry)
    except Exception as exc:
        status, body = app._components.error_handler.handle(exc)
        app._log(logging.ERROR, str(exc), context)
        return ResponseBuilder.error(status, body)


async def handle_batch(app, request) -> Response:
    context = app._context_factory.build(request)
    start = time.time()
    try:
        batch_req = await app._parser.parse_batch(request)
        handler = app._registry.main
        if not handler:
            return ResponseBuilder.error(500, {"detail": "No entrypoint defined"})
        run_ids = [str(uuid.uuid4()) for _ in batch_req.inputs]
        sem = asyncio.Semaphore(app._limits.batch_max_concurrency_normalized)
        timeout_s = app._limits.invoke_timeout_s_normalized

        async def _run_one(inp):
            async with sem:
                ctx = context.model_copy(
                    update={
                        "headers": dict(context.headers),
                        **(
                            {"oauth_claims": dict(context.oauth_claims)}
                            if context.oauth_claims is not None
                            else {}
                        ),
                    }
                )
                return await app._dispatcher.run_with_timeout(handler, inp, ctx, timeout_s)

        tasks = [_run_one(inp) for inp in batch_req.inputs]
        results: list[Any] = await asyncio.gather(*tasks, return_exceptions=True)
        outputs: list[Any] = [
            {"error": str(r), "type": type(r).__name__} if isinstance(r, Exception) else r
            for r in results
        ]
        app._log(
            logging.INFO,
            "Batch completed (%d inputs, %.3fs)" % (len(batch_req.inputs), time.time() - start),
            context,
        )
        response = BatchResponse(
            output=outputs,
            callback_events=[],
            metadata=BatchResponseMetadata(run_ids=run_ids, feedback_tokens=[]),
        )
        return ResponseBuilder.raw_json(response.model_dump_json())
    except Exception as exc:
        status, body = app._components.error_handler.handle(exc)
        app._log(logging.ERROR, str(exc), context)
        return ResponseBuilder.error(status, body)
