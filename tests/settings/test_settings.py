from __future__ import annotations

import pytest
from pydantic import Field, ValidationError

from kibo_fwk.settings import KiboSettings
from kibo_fwk.settings.testing import settings_for


class ServiceSettings(KiboSettings):
    agent_model: str = Field(default="model-a", validation_alias="AGENT_MODEL")
    workers: int = Field(default=2, validation_alias="KIBO_WORKERS")


def test_defaults_apply_without_environment() -> None:
    settings = settings_for(ServiceSettings)
    assert settings.agent_model == "model-a" and settings.workers == 2


def test_values_come_from_the_aliased_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_MODEL", "model-b")
    monkeypatch.setenv("KIBO_WORKERS", "8")
    settings = settings_for(ServiceSettings)
    assert settings.agent_model == "model-b" and settings.workers == 8


def test_empty_and_unknown_variables_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_MODEL", "")
    monkeypatch.setenv("KIBO_SOMETHING_ELSE", "x")
    assert settings_for(ServiceSettings).agent_model == "model-a"


def test_invalid_values_fail_at_startup() -> None:
    with pytest.raises(ValidationError):
        settings_for(ServiceSettings, workers="many")
