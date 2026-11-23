"""Tests for the shared schemas module."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from kibo_fwk.schemas import (
    AgentParams,
    Attachment,
    ChatCompletionRequest,
    CustomBot,
    IACapability,
    LLMCallBudgetExceededError,
    KiboRuntimeContext,
    SubagentConfig,
    build_thread_id,
    build_trace_metadata,
)


_VALID_PARAMS = {
    "session_id": str(uuid.uuid4()),
    "user_id": "u1",
    "kibo_model_id": str(uuid.uuid4()),
    "user_email": "u@x.com",
    "user_name": "Test User",
    "custom_bot_id": str(uuid.uuid4()),
    "collection_name": "test_collection",
}


class TestAgentParams:
    def test_required_fields(self):
        params = AgentParams(**_VALID_PARAMS)
        assert params.user_id == "u1"
        assert params.user_email == "u@x.com"

    def test_missing_required_field_raises(self):
        incomplete = {k: v for k, v in _VALID_PARAMS.items() if k != "user_id"}
        with pytest.raises(ValidationError):
            AgentParams(**incomplete)

    def test_optional_fields_default_to_none(self):
        params = AgentParams(**_VALID_PARAMS)
        assert params.oauth_user_id is None
        assert params.access_token is None
        assert params.thread_id is None
        assert params.parent_thread_id is None
        assert params.user_timezone is None

    def test_user_timezone_accepts_snake_and_camel_case(self):
        snake = AgentParams(**_VALID_PARAMS, user_timezone="Europe/Madrid")
        camel = AgentParams.model_validate({**_VALID_PARAMS, "userTimezone": "Asia/Tokyo"})
        assert snake.user_timezone == "Europe/Madrid"
        assert camel.user_timezone == "Asia/Tokyo"

    def test_user_question_id_auto_generated(self):
        params = AgentParams(**_VALID_PARAMS)
        assert params.user_question_id.startswith("uq_")

    def test_user_question_id_alias(self):
        params = AgentParams(**_VALID_PARAMS, userQuestionId="custom_id")
        assert params.user_question_id == "custom_id"

    def test_extensible_via_subclass(self):
        class MyAgentParams(AgentParams):
            custom_field: str = "default"

        params = MyAgentParams(**_VALID_PARAMS, custom_field="custom_value")
        assert params.custom_field == "custom_value"
        assert params.user_id == "u1"


class TestChatCompletionRequest:
    def test_basic_request(self):
        body = {
            "model": "gpt-4",
            "messages": [{"role": "user", "content": "hello"}],
            "agentParams": _VALID_PARAMS,
        }
        req = ChatCompletionRequest[AgentParams].model_validate(body)
        assert req.model == "gpt-4"
        assert req.agent_params.user_id == "u1"
        assert req.tool_selected is None

    def test_camel_case_wire_format(self):
        body = {
            "model": "gpt-4",
            "messages": [],
            "agentParams": _VALID_PARAMS,
            "toolSelected": "TavilyTool",
            "structuredOutputEnabled": True,
        }
        req = ChatCompletionRequest[AgentParams].model_validate(body)
        assert req.tool_selected == "TavilyTool"
        assert req.structured_output_enabled is True

    def test_model_dump_produces_camel_case(self):
        body = {
            "model": "gpt-4",
            "messages": [],
            "agentParams": _VALID_PARAMS,
            "toolSelected": "TavilyTool",
        }
        req = ChatCompletionRequest[AgentParams].model_validate(body)
        dumped = req.model_dump(by_alias=True)
        assert "agentParams" in dumped
        assert "toolSelected" in dumped
        assert "agent_params" not in dumped

    def test_generic_with_extended_params(self):
        class ExtParams(AgentParams):
            custom: str = "x"

        body = {
            "model": "gpt-4",
            "messages": [],
            "agentParams": {**_VALID_PARAMS, "custom": "y"},
        }
        req = ChatCompletionRequest[ExtParams].model_validate(body)
        assert req.agent_params.custom == "y"


class TestAttachment:
    def test_content_type_alias(self):
        att = Attachment(
            id="1",
            name="test.pdf",
            contentType="application/pdf",
            url="https://example.com/test.pdf",
        )
        assert att.content_type == "application/pdf"

    def test_dump_uses_alias(self):
        att = Attachment(
            id="1",
            name="test.pdf",
            content_type="application/pdf",
            url="https://example.com/test.pdf",
        )
        dumped = att.model_dump(by_alias=True)
        assert "contentType" in dumped


class TestCustomBot:
    def test_full_bot(self):
        bot = CustomBot(
            id="b1",
            name="Test Bot",
            subagents=[SubagentConfig(id="s1", name="Sub1", url="http://sub1")],
            ia_capabilities=[IACapability(id="c1", internal_name="cap1")],
        )
        assert len(bot.subagents) == 1
        assert len(bot.ia_capabilities) == 1

    def test_capabilities_alias(self):
        data = {
            "id": "b1",
            "name": "Bot",
            "capabilities": [{"id": "c1", "internalName": "x"}],
        }
        bot = CustomBot.model_validate(data)
        assert len(bot.ia_capabilities) == 1

    def test_dump_uses_camel_case(self):
        bot = CustomBot(id="b1", name="Bot", description_prompt="test")
        dumped = bot.model_dump(by_alias=True)
        assert "descriptionPrompt" in dumped


class TestKiboRuntimeContext:
    def test_requires_session_id(self):
        with pytest.raises(ValueError, match="session_id"):
            KiboRuntimeContext(session_id="", user_id="u1")

    def test_requires_user_id(self):
        with pytest.raises(ValueError, match="user_id"):
            KiboRuntimeContext(session_id="s1", user_id="")

    def test_from_params(self):
        params = AgentParams(**_VALID_PARAMS)
        body = {"model": "gpt-4", "messages": [], "agentParams": _VALID_PARAMS}
        request = ChatCompletionRequest[AgentParams].model_validate(body)

        ctx = KiboRuntimeContext.from_params(params, request, llm_call_budget_limit=40)

        assert ctx.session_id == str(params.session_id)
        assert ctx.user_id == str(params.user_id)
        assert ctx.llm_model == "gpt-4"
        assert ctx.llm_call_budget_limit == 40
        assert ctx.thread_id is not None

    def test_from_params_with_cookies(self):
        params = AgentParams(**_VALID_PARAMS, access_token="tk", oauth_user_id="ou1")
        body = {"model": "gpt-4", "messages": [], "agentParams": _VALID_PARAMS}
        request = ChatCompletionRequest[AgentParams].model_validate(body)

        ctx = KiboRuntimeContext.from_params(params, request, forward_cookies={"session": "abc"})

        assert ctx.access_token == "tk"
        assert ctx.oauth_user_id == "ou1"
        assert ctx.cookies == {"session": "abc"}


class TestThreadHelpers:
    def test_build_thread_id_with_provided(self):
        assert build_thread_id(provided_thread_id="my-thread") == "my-thread"

    def test_build_thread_id_generates_uuid(self):
        tid = build_thread_id()
        uuid.UUID(tid)

    def test_build_trace_metadata(self):
        meta = build_trace_metadata(
            session_id="s1", user_id="u1", user_name="User", parent_thread_id="p1"
        )
        assert meta["session_id"] == "s1"
        assert meta["parent_thread_id"] == "p1"

    def test_build_trace_metadata_omits_empty_optionals(self):
        meta = build_trace_metadata(session_id="s1", user_id="u1")
        assert "parent_thread_id" not in meta
        assert "custom_bot_id" not in meta


class TestSSEStreamResponse:
    async def test_sse_stream_normal(self):
        from kibo_fwk.schemas import sse_stream_response

        async def gen():
            yield "data: chunk1\n\n"
            yield "data: chunk2\n\n"

        response = await sse_stream_response(gen())
        assert response.media_type == "text/event-stream"

    async def test_sse_stream_budget_error(self):
        from kibo_fwk.schemas import sse_stream_response

        async def gen():
            raise LLMCallBudgetExceededError(budget_key="test", limit=10)
            yield ""  # noqa: RUF027 — unreachable, needed for generator type

        response = await sse_stream_response(gen())
        body = b""
        async for chunk in response.body_iterator:
            body += chunk.encode() if isinstance(chunk, str) else chunk
        assert b"superado" in body

    async def test_sse_stream_timeout(self):
        from kibo_fwk.schemas import sse_stream_response

        async def gen():
            raise TimeoutError()
            yield ""  # noqa: RUF027

        response = await sse_stream_response(gen())
        body = b""
        async for chunk in response.body_iterator:
            body += chunk.encode() if isinstance(chunk, str) else chunk
        assert b"tardado" in body


class TestExceptions:
    def test_budget_exceeded_with_context(self):
        exc = LLMCallBudgetExceededError(budget_key="s1:uq_abc", limit=40)
        assert exc.budget_key == "s1:uq_abc"
        assert exc.limit == 40
        assert "s1:uq_abc" in str(exc)

    def test_budget_exceeded_without_context(self):
        exc = LLMCallBudgetExceededError()
        assert "exceeded" in str(exc)
