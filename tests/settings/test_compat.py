from __future__ import annotations

import pytest
from pydantic_settings import SettingsConfigDict

from kibo_fwk.settings.compat import LegacyPrefixSettings, env_choices, getenv_compat


@pytest.fixture
def legacy(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.setenv("KIBO_LEGACY_ENV_PREFIXES", "OLD_, OLDER_")
    for name in ("KIBO_PORT", "OLD_PORT", "OLDER_PORT"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_without_legacy_prefixes_only_the_kibo_name_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KIBO_LEGACY_ENV_PREFIXES", raising=False)
    monkeypatch.setenv("OLD_PORT", "1")
    assert getenv_compat("KIBO_PORT", "d") == "d"
    assert env_choices("KIBO_PORT").choices == ["KIBO_PORT"]


def test_kibo_name_wins_then_legacy_in_declared_order(legacy: pytest.MonkeyPatch) -> None:
    legacy.setenv("OLDER_PORT", "3")
    assert getenv_compat("KIBO_PORT") == "3"
    legacy.setenv("OLD_PORT", "2")
    assert getenv_compat("KIBO_PORT") == "2"
    legacy.setenv("KIBO_PORT", "1")
    assert getenv_compat("KIBO_PORT") == "1"
    assert env_choices("KIBO_PORT").choices == ["KIBO_PORT", "OLD_PORT", "OLDER_PORT"]


def test_prefixed_settings_fall_back_to_the_legacy_prefix(legacy: pytest.MonkeyPatch) -> None:
    class Server(LegacyPrefixSettings):
        model_config = SettingsConfigDict(env_prefix="KIBO_")
        port: int = 0

    legacy.setenv("OLD_PORT", "8080")
    assert Server().port == 8080
    legacy.setenv("KIBO_PORT", "9090")
    assert Server().port == 9090
