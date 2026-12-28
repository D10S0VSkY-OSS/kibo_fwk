"""``get_langchain_prompt`` returns templates that can be piped into a model."""

from __future__ import annotations

import pytest

pytest.importorskip("langfuse")
pytest.importorskip("langchain_core")

from langfuse.api import Prompt_Chat, Prompt_Text
from langfuse.model import ChatPromptClient, TextPromptClient

from kibo_fwk.prompts import PromptManager

COMMON = {"name": "p", "version": 1, "labels": [], "tags": [], "config": {}}
TEXT = TextPromptClient(Prompt_Text(type="text", prompt="Answer {{question}}", **COMMON))
CHAT = ChatPromptClient(
    Prompt_Chat(type="chat", prompt=[{"role": "system", "content": "You are {{name}}"}], **COMMON)
)


class _Client:
    def __init__(self, prompt) -> None:
        self._prompt = prompt

    def get_prompt(self, name, **_):
        return self._prompt


@pytest.mark.parametrize(
    ("prompt", "variables", "expected"),
    [(TEXT, {"question": "why"}, "Answer why"), (CHAT, {"name": "Kibo"}, "You are Kibo")],
)
def test_it_is_a_template(monkeypatch, prompt, variables, expected) -> None:
    manager = PromptManager()
    monkeypatch.setattr(manager, "_get_client", lambda: _Client(prompt))
    template = manager.get_langchain_prompt("p")
    assert set(template.input_variables) == set(variables)
    assert expected in template.invoke(variables).to_string()
