from __future__ import annotations

import json
from pathlib import Path

import pytest

from kibo_fwk.kibodev import cli, findings

_RISKY = "import subprocess\n\n\ndef run(cmd):\n    return subprocess.run(cmd, shell=True)\n"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(findings, "_project_root", lambda: str(tmp_path))
    (tmp_path / "src").mkdir()
    (tmp_path / "pyproject.toml").write_text(
        '[tool.kibo.security]\npaths = ["src"]\nsemgrep = []\naudit_dependencies = false\n'
        '[tool.kibo.complexity]\npaths = ["src"]\nmax = 2\n'
    )
    return tmp_path


def _finding(text: str, line: int = 1) -> findings.Finding:
    return findings.Finding("ruff", "S602", "src/a.py", line, text, "shell=True")


def test_the_fingerprint_ignores_the_line_number_and_indentation() -> None:
    assert _finding("  run(x)", 3).fingerprint == _finding("run(x)", 90).fingerprint


def test_only_findings_beyond_the_baseline_count_are_new() -> None:
    twice = [_finding("run(x)"), _finding("run(x)", 9)]
    assert findings.new_findings(twice, [twice[0].fingerprint]) == [twice[1]]
    assert findings.new_findings(twice, [twice[0].fingerprint] * 2) == []


def test_without_a_section_the_step_is_skipped(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(findings, "_project_root", lambda: str(tmp_path))
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    assert findings.run_findings("security") == 0
    assert "paso omitido" in capsys.readouterr().err


def test_a_missing_baseline_fails(project: Path, capsys) -> None:
    assert findings.run_findings("security") == 1
    assert "--update-baseline" in capsys.readouterr().err


def test_security_fails_on_new_code_and_accepts_the_baseline(project: Path, capsys) -> None:
    (project / "src" / "a.py").write_text("x = 1\n")
    assert findings.run_findings("security", update=True) == 0
    (project / "src" / "a.py").write_text(_RISKY)
    assert findings.run_findings("security") == 1
    assert "S602" in capsys.readouterr().err
    assert findings.run_findings("security", update=True) == 0
    assert findings.run_findings("security") == 0
    assert any(
        "S602" in p for p in json.loads((project / ".kibo-security-baseline.json").read_text())
    )


def test_complexity_flags_functions_above_the_maximum(project: Path, capsys) -> None:
    (project / "src" / "b.py").write_text(
        "def f(a, b, c):\n    if a:\n        return 1\n    if b:\n        return 2\n"
        "    if c:\n        return 3\n    return 4\n"
    )
    (project / ".kibo-complexity-baseline.json").write_text("[]\n")
    assert findings.run_findings("complexity") == 1
    assert "C901" in capsys.readouterr().err


@pytest.mark.parametrize("script", ["exit 1", "echo '[]'; exit 2", "echo not-json"])
def test_a_tool_that_does_not_report_fails_the_step(
    project: Path, monkeypatch, capsys, script: str
) -> None:
    fake = project / "bin" / "uv"
    fake.parent.mkdir()
    fake.write_text(f"#!/bin/sh\n{script}\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}:/usr/bin:/bin")
    (project / ".kibo-complexity-baseline.json").write_text("[]\n")
    assert findings.run_findings("complexity") == 2
    assert "falló" in capsys.readouterr().err


def test_the_cli_routes_both_commands(monkeypatch) -> None:
    seen: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        findings, "run_findings", lambda name, update: seen.append((name, update)) or 0
    )
    for argv in (["security"], ["complexity", "--update-baseline"]):
        args = cli._build_parser().parse_args(argv)
        args.func(args, [])
    assert seen == [("security", False), ("complexity", True)]
