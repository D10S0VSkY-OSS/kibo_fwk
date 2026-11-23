"""Tests for _collapse_parent_history — message filtering for sub-agent payloads."""

from __future__ import annotations

from types import SimpleNamespace

from kibo_fwk.remote.parent_history import _collapse_parent_history


def _human(content: str) -> SimpleNamespace:
    return SimpleNamespace(type="human", content=content)


def _ai(content: str, *, tool_calls: list | None = None) -> SimpleNamespace:
    return SimpleNamespace(type="ai", content=content, tool_calls=tool_calls or [])


def _system(content: str) -> SimpleNamespace:
    return SimpleNamespace(type="system", content=content)


def _tool(content: str, tool_call_id: str = "tc1") -> SimpleNamespace:
    return SimpleNamespace(type="tool", content=content, tool_call_id=tool_call_id)


class TestCollapseParentHistory:
    def test_empty_messages_returns_query_only(self) -> None:
        result = _collapse_parent_history([], "hello")
        assert result == [{"role": "user", "content": "hello"}]

    def test_none_messages_returns_query_only(self) -> None:
        result = _collapse_parent_history(None, "hello")
        assert result == [{"role": "user", "content": "hello"}]

    def test_simple_user_assistant_user(self) -> None:
        msgs = [_human("q1"), _ai("a1"), _human("q2")]
        result = _collapse_parent_history(msgs, "new query")
        assert len(result) == 3
        assert result[0]["role"] == "user"
        assert result[1]["role"] == "assistant"
        assert result[2]["role"] == "user"
        assert result[2]["content"] == "new query"

    def test_drops_system_messages(self) -> None:
        msgs = [_system("sys"), _human("q")]
        result = _collapse_parent_history(msgs, "q")
        assert not any(m["role"] == "system" for m in result)

    def test_drops_tool_messages(self) -> None:
        msgs = [
            _human("q"),
            _ai("", tool_calls=[{"id": "tc1", "name": "t"}]),
            _tool("result"),
        ]
        result = _collapse_parent_history(msgs, "q")
        assert not any(m["role"] == "tool" for m in result)

    def test_drops_ai_with_only_tool_calls(self) -> None:
        msgs = [_human("q"), _ai("", tool_calls=[{"id": "tc1", "name": "t"}])]
        result = _collapse_parent_history(msgs, "q")
        assert not any(m["role"] == "assistant" for m in result)

    def test_keeps_ai_with_text_and_tool_calls(self) -> None:
        msgs = [
            _human("q"),
            _ai("I'll search for that", tool_calls=[{"id": "tc1", "name": "t"}]),
        ]
        result = _collapse_parent_history(msgs, "q")
        assert any(m["role"] == "assistant" and "search" in m["content"] for m in result)

    def test_trailing_assistant_gets_user_appended(self) -> None:
        """Bug fix: when the last kept message is assistant (delegation intent),
        a user message must be appended so Claude doesn't reject."""
        msgs = [_human("q"), _ai("I'll delegate to the sub-agent")]
        result = _collapse_parent_history(msgs, "my query")
        assert result[-1]["role"] == "user"
        assert result[-1]["content"] == "my query"

    def test_trailing_assistant_with_tool_calls_gets_user_appended(self) -> None:
        msgs = [
            _human("q"),
            _ai("Let me call the tool", tool_calls=[{"id": "tc1", "name": "t"}]),
        ]
        result = _collapse_parent_history(msgs, "query")
        assert result[-1]["role"] == "user"

    def test_consecutive_assistants_are_collapsed(self) -> None:
        """Bug fix: two AIMessages in a row (e.g. error + retry) must be
        merged into one to satisfy Claude's alternation requirement."""
        msgs = [_human("q"), _ai("first reply"), _ai("second reply")]
        result = _collapse_parent_history(msgs, "query")
        assistant_msgs = [m for m in result if m["role"] == "assistant"]
        assert len(assistant_msgs) == 1
        assert "first reply" in assistant_msgs[0]["content"]
        assert "second reply" in assistant_msgs[0]["content"]

    def test_consecutive_assistants_then_user(self) -> None:
        msgs = [_human("q1"), _ai("a1"), _ai("a2"), _human("q2")]
        result = _collapse_parent_history(msgs, "new q")
        roles = [m["role"] for m in result]
        for i in range(len(roles) - 1):
            if roles[i] == "assistant":
                assert roles[i + 1] != "assistant", f"consecutive assistants at {i},{i + 1}"

    def test_no_user_messages_falls_back(self) -> None:
        msgs = [_system("sys"), _ai("only ai")]
        result = _collapse_parent_history(msgs, "fallback query")
        assert result == [{"role": "user", "content": "fallback query"}]

    def test_rewrites_last_user_with_query(self) -> None:
        msgs = [_human("old q1"), _ai("a"), _human("old q2")]
        result = _collapse_parent_history(msgs, "new query")
        user_msgs = [m for m in result if m["role"] == "user"]
        assert user_msgs[-1]["content"] == "new query"

    def test_real_scenario_delegation_with_error(self) -> None:
        """Reproduces the production bug: parent says 'I'll delegate' then
        'there was an error', both as AIMessages with text."""
        msgs = [
            _human("Necesito idear nombres de marca"),
            _ai(
                "Perfecto, voy a delegar al subagente especializado",
                tool_calls=[{"id": "tc1", "name": "call_sub"}],
            ),
            _tool("Remote agent failed"),
            _ai("Hubo un problema técnico al conectar con el subagente"),
        ]
        result = _collapse_parent_history(msgs, "Necesito idear nombres de marca")
        assert result[-1]["role"] == "user"
        roles = [m["role"] for m in result]
        for i in range(len(roles) - 1):
            assert not (roles[i] == "assistant" and roles[i + 1] == "assistant")

    def test_real_scenario_simple_delegation(self) -> None:
        """Reproduces the production bug: parent says 'I'll delegate' as an
        AIMessage with text + tool_call. After filtering tool messages,
        the result is [user, assistant] — must end in user."""
        msgs = [
            _human("Idear nombres para omeprazol"),
            _ai(
                "Perfecto, voy a iniciar el proceso",
                tool_calls=[{"id": "tc1", "name": "call_sub"}],
            ),
        ]
        result = _collapse_parent_history(msgs, "Idear nombres para omeprazol")
        assert result[-1]["role"] == "user"

    def test_exception_in_impl_falls_back(self) -> None:
        result = _collapse_parent_history("not a list", "fallback")  # type: ignore[arg-type]
        assert result == [{"role": "user", "content": "fallback"}]
