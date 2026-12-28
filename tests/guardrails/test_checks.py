"""The guardrails block what the rail blocks and whatever could not be checked."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("nemoguardrails")

from nemoguardrails.rails.llm.options import RailsResult, RailStatus

from kibo_fwk import guardrails
from kibo_fwk.guardrails import GuardrailsMiddleware, check_input, check_output

EXAMPLE = Path(__file__).parents[2] / "examples" / "guardrails_config"
GATEWAY = "https://gateway.test/v1"


class _Rails:
    """Rails whose judge answers *status*, or fails when it is ``None``."""

    def __init__(self, status: RailStatus | None, flows: tuple[str, ...] = ("check",)) -> None:
        rail = SimpleNamespace(flows=flows)
        self.config = SimpleNamespace(rails=SimpleNamespace(input=rail, output=rail))
        self._status = status

    async def check_async(self, messages, rail_types):
        if self._status is None:
            raise ConnectionError("judge down")
        return RailsResult(status=self._status, content="from the rail")


async def test_a_blocked_text_carries_the_answer_of_the_rail() -> None:
    rails = _Rails(RailStatus.BLOCKED)
    assert await check_input(rails, "q") == (False, "from the rail")
    assert await check_output(rails, "q", "a") == (False, "from the rail")


async def test_an_apology_is_not_a_block() -> None:
    rails = _Rails(RailStatus.PASSED)
    assert await check_input(rails, "say i'm sorry") == (True, None)
    assert await check_output(rails, "q", "I'm sorry to hear that") == (
        True,
        "I'm sorry to hear that",
    )


async def test_nothing_goes_through_when_the_judge_is_down() -> None:
    rails = _Rails(None)
    assert (await check_input(rails, "q"))[0] is False
    assert (await check_output(rails, "q", "a"))[0] is False

    @GuardrailsMiddleware(rails)
    async def handler(payload):
        raise AssertionError("the handler must not run")

    assert (await handler({"prompt": "q"}))["blocked"] is True


async def test_a_rail_that_is_not_configured_lets_the_text_through() -> None:
    rails = _Rails(None, flows=())
    assert await check_input(rails, "q") == (True, None)
    assert await check_output(rails, "q", "a") == (True, "a")


@pytest.mark.parametrize(
    "create",
    [guardrails.create_rails, lambda: guardrails.create_rails_from_path(str(EXAMPLE))],
    ids=["default", "example folder"],
)
def test_the_judge_goes_through_the_gateway(monkeypatch, create) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setenv("OPENAI_BASE_URL", GATEWAY)
    assert [m.parameters["base_url"] for m in create().config.models] == [GATEWAY]


async def test_the_blocked_response_comes_from_the_environment(monkeypatch) -> None:
    monkeypatch.setenv("KIBO_GUARDRAILS_BLOCKED_RESPONSE", "Not here")
    guarded = GuardrailsMiddleware(_Rails(RailStatus.BLOCKED))(lambda payload: payload)
    assert (await guarded({"prompt": "q"}))["response"] == "Not here"
