from __future__ import annotations

from pathlib import Path

import pytest

from kibo_fwk.kibodev import commands


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    codes = {"lint-fix": 0}

    def fake_exec(args: list[str]) -> int:
        label = "tests" if args[:3] == ["uv", "run", "pytest"] else "lint-fix"
        calls.append(label)
        return codes.get(label, 0)

    monkeypatch.setattr(commands, "run_secrets", lambda extra: calls.append("secrets") or 0)
    monkeypatch.setattr(commands, "run_format", lambda extra: calls.append("format") or 0)
    monkeypatch.setattr(commands, "run_compile_once", lambda extra: calls.append("type-check") or 0)
    monkeypatch.setattr(commands, "run_lint_imports", lambda: calls.append("architecture") or 0)
    monkeypatch.setattr(commands, "_run_limits", lambda: calls.append("limits") or 0)
    monkeypatch.setattr(commands, "_run_duplication", lambda: calls.append("duplication") or 0)
    monkeypatch.setattr(commands, "_run_findings", lambda name: calls.append(name) or 0)
    monkeypatch.setattr(commands, "_exec", fake_exec)
    calls.append("codes")
    calls.clear()
    monkeypatch.setattr(commands, "_FAKE_CODES", codes, raising=False)
    return calls


def test_verify_runs_every_step_in_order(recorded: list[str]) -> None:
    assert commands.run_verify([]) == 0
    assert recorded == [
        "secrets",
        "format",
        "type-check",
        "lint-fix",
        "architecture",
        "limits",
        "complexity",
        "duplication",
        "security",
        "tests",
    ]


def test_verify_stops_at_the_first_failing_step(recorded: list[str], monkeypatch) -> None:
    monkeypatch.setattr(commands, "_run_limits", lambda: recorded.append("limits") or 3)
    assert commands.run_verify([]) == 3
    assert recorded[-1] == "limits" and "tests" not in recorded


def test_unconfigured_steps_are_reported_as_skipped(
    recorded: list[str], tmp_path: Path, monkeypatch, capsys
) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.kibo.complexity]\n")
    monkeypatch.setattr(commands, "_project_root", lambda: str(tmp_path))

    assert commands.run_verify([]) == 0

    assert recorded == [
        "secrets",
        "format",
        "type-check",
        "lint-fix",
        "limits",
        "complexity",
        "tests",
    ]
    output = capsys.readouterr().err
    assert "7 passed · 3 skipped (architecture, duplication, security)" in output
    assert "skipped: no [tool.kibo.security] in pyproject.toml" in output
    assert "no new security findings" not in output


def test_summary_says_all_when_nothing_is_skipped(recorded: list[str], capsys) -> None:
    assert commands.run_verify([]) == 0
    assert "All 10 checks passed" in capsys.readouterr().err


def test_verify_forwards_unsafe_fixes_and_extra_args(monkeypatch) -> None:
    seen: list[list[str]] = []
    for name in ("run_secrets", "run_format", "run_compile_once"):
        monkeypatch.setattr(commands, name, lambda extra: 0)
    monkeypatch.setattr(commands, "run_lint_imports", lambda: 0)
    monkeypatch.setattr(commands, "_run_limits", lambda: 0)
    monkeypatch.setattr(commands, "_run_duplication", lambda: 0)
    monkeypatch.setattr(commands, "_run_findings", lambda name: 0)
    monkeypatch.setattr(commands, "_exec", lambda args: seen.append(args) or 0)
    commands.run_verify(["--select", "E"], unsafe=True)
    assert seen[0] == [
        "uv",
        "run",
        "ruff",
        "check",
        "--fix",
        "--unsafe-fixes",
        ".",
        "--select",
        "E",
    ]


def test_lint_imports_is_skipped_without_contracts(tmp_path: Path, monkeypatch, capsys) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    monkeypatch.setattr(commands, "_project_root", lambda: str(tmp_path))
    monkeypatch.setattr(commands, "_exec", lambda args: pytest.fail("no debía ejecutarse"))
    assert commands.run_lint_imports() == 0
    assert "paso omitido" in capsys.readouterr().err


def test_lint_imports_runs_when_contracts_exist(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.importlinter]\nroot_package = 'x'\n")
    monkeypatch.setattr(commands, "_project_root", lambda: str(tmp_path))
    seen: list[list[str]] = []
    monkeypatch.setattr(commands, "_exec", lambda args: seen.append(args) or 7)
    assert commands.run_lint_imports() == 7
    assert seen == [["uv", "run", "lint-imports"]]
