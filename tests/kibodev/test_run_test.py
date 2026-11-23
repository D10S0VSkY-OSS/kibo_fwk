"""``kibo test`` picks what to run, not just how to run it.

The default is the whole ``tests/`` tree. A repository with more than one suite
often needs less: integration tests that want a live database cannot run from a
bare checkout, so ``kibo test tests/unit`` has to mean *only* the unit suite.
Appending the target to the default would have run both.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kibo_fwk.kibodev import commands


@pytest.fixture
def project(monkeypatch, tmp_path: Path) -> Path:
    """A checkout with a unit and an integration suite, and a captured run."""
    root = tmp_path / "proj"
    (root / "tests" / "unit").mkdir(parents=True)
    (root / "tests" / "integration").mkdir(parents=True)
    (root / "tests" / "unit" / "test_thing.py").write_text("def test_x(): pass\n")
    monkeypatch.setattr(commands, "_project_root", lambda: str(root))
    return root


@pytest.fixture
def captured(monkeypatch) -> list[str]:
    recorded: list[str] = []

    class DummyResult:
        returncode = 0

    def fake_run(args, cwd):
        recorded[:] = args
        return DummyResult()

    monkeypatch.setattr(commands.subprocess, "run", fake_run)
    return recorded


def test_no_arguments_runs_the_whole_tree(project, captured):
    assert commands.run_test([]) == 0

    assert captured == ["uv", "run", "pytest", "tests/"]


def test_an_explicit_directory_replaces_the_default(project, captured):
    """The point of the change: this must not also run tests/integration."""
    commands.run_test(["tests/unit"])

    assert captured == ["uv", "run", "pytest", "tests/unit"]
    assert "tests/" not in captured


def test_a_node_id_replaces_the_default_too(project, captured):
    commands.run_test(["tests/unit/test_thing.py::test_x"])

    assert captured == ["uv", "run", "pytest", "tests/unit/test_thing.py::test_x"]


def test_flags_still_reach_pytest_with_the_default_target(project, captured):
    commands.run_test(["-q", "--maxfail=3"])

    assert captured == ["uv", "run", "pytest", "tests/", "-q", "--maxfail=3"]


def test_a_target_and_flags_travel_together(project, captured):
    commands.run_test(["-q", "tests/unit", "--maxfail=1"])

    assert captured == ["uv", "run", "pytest", "tests/unit", "-q", "--maxfail=1"]


def test_a_path_that_does_not_exist_is_left_to_pytest(project, captured):
    """Not our job to reject it: pytest reports a missing path better than we do."""
    commands.run_test(["tests/nope"])

    assert captured == ["uv", "run", "pytest", "tests/", "tests/nope"]


def test_a_flag_value_is_never_mistaken_for_a_target(project, captured):
    """``-k tests/unit`` selects by name; the word after -k is not a path."""
    commands.run_test(["-p", "no:randomly"])

    assert captured == ["uv", "run", "pytest", "tests/", "-p", "no:randomly"]
