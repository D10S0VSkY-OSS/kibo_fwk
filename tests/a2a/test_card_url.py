"""The URL of the Agent Card: what the user sets wins, and the path of the host is added."""

from __future__ import annotations

import logging

import pytest

pytest.importorskip("a2a", reason="extra a2a (a2a-sdk) no instalado")

from kibo_fwk.a2a.card_url import DERIVED_URL_ENV, CardUrl

LOGGER = logging.getLogger("test.card_url")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no .env of the repository
    monkeypatch.delenv("KIBO_A2A_RUN_URL", raising=False)
    monkeypatch.setenv(DERIVED_URL_ENV, "")


def _card(params_url: str | None = None, mount: str = "") -> CardUrl:
    card = CardUrl(params_url)
    card.mount_path = mount
    return card


def test_params_url_wins_over_everything(monkeypatch) -> None:
    monkeypatch.setenv("KIBO_A2A_RUN_URL", "https://env.example")
    card = _card("https://mine.example/x/", "/a2a")
    card.listen_on("http", "0.0.0.0", 9000, LOGGER)
    assert card.resolve() == "https://mine.example/x/"


@pytest.mark.parametrize(
    "url", ["https://a.example", "https://a.example/a2a", "https://a.example/a2a/"]
)
def test_run_url_wins_over_the_listening_address(monkeypatch, url) -> None:
    monkeypatch.setenv("KIBO_A2A_RUN_URL", url)
    card = _card(mount="/a2a")
    card.listen_on("http", "0.0.0.0", 9000, LOGGER)
    assert card.resolve() == "https://a.example/a2a/"


def test_wildcard_host_is_not_advertised_and_warns(caplog) -> None:
    card = _card(mount="/a2a")
    with caplog.at_level(logging.WARNING, logger=LOGGER.name):
        card.listen_on("http", "0.0.0.0", 9000, LOGGER)
    assert card.resolve() == "http://localhost:9000/a2a/"
    assert "KIBO_A2A_RUN_URL" in caplog.text


def test_worker_process_inherits_the_listening_address() -> None:
    _card().listen_on("https", "10.0.0.5", 9000, LOGGER)
    assert _card(mount="/a2a").resolve() == "https://10.0.0.5:9000/a2a/"
