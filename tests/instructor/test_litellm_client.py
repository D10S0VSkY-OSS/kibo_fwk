"""create_litellm_client: retries after a validation error and adds usage."""

from __future__ import annotations

import json
from typing import Any

from openai.types.chat import ChatCompletion
from pydantic import BaseModel

from kibo_fwk.instructor import create_litellm_client


class City(BaseModel):
    name: str
    population: int


def _completion(arguments: dict, prompt: int, completion: int) -> ChatCompletion:
    return ChatCompletion.model_validate(
        {
            "id": "c",
            "object": "chat.completion",
            "created": 0,
            "model": "m",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "t",
                                "type": "function",
                                "function": {
                                    "name": "City",
                                    "arguments": json.dumps(arguments),
                                },
                            }
                        ],
                    },
                }
            ],
            "usage": {
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": prompt + completion,
            },
        }
    )


class FakeCompletion:
    def __init__(self, answers: list[ChatCompletion]) -> None:
        self.answers = answers
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> ChatCompletion:
        self.calls.append(kwargs)
        return self.answers[len(self.calls) - 1]


async def test_retries_after_validation_error_and_sums_usage() -> None:
    fake = FakeCompletion(
        [
            _completion({"name": "Paris", "population": "many"}, 10, 5),
            _completion({"name": "Paris", "population": 2_100_000}, 20, 6),
        ]
    )
    client = create_litellm_client(
        model="bedrock/x", temperature=0, max_retries=2, completion=fake, api_key="k"
    )
    result = await client.extract(City, [{"role": "user", "content": "Paris"}])

    assert result.value.model_dump() == {"name": "Paris", "population": 2_100_000}
    assert result.usage.attempts == 2
    assert result.usage.prompt_tokens == 30
    assert result.usage.completion_tokens == 11
    assert result.usage.total_tokens == 41
    assert all(call["temperature"] == 0 for call in fake.calls)
    assert all(call["model"] == "bedrock/x" for call in fake.calls)
    assert fake.calls[0]["api_key"] == "k"


async def test_each_extraction_has_its_own_tally() -> None:
    fake = FakeCompletion(
        [
            _completion({"name": "A", "population": 1}, 1, 1),
            _completion({"name": "B", "population": 2}, 2, 2),
        ]
    )
    client = create_litellm_client(model="m", completion=fake)
    first = await client.extract(City, [{"role": "user", "content": "a"}])
    second = await client.extract(City, [{"role": "user", "content": "b"}])
    assert (first.usage.attempts, second.usage.attempts) == (1, 1)
    assert second.usage.prompt_tokens == 2
