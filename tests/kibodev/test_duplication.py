from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from kibo_fwk.kibodev import cli, commands, duplication

_BLOCK = """def {name}(items):
    total = 0
    for item in items:
        if item.enabled and item.price > 10:
            total += item.price * item.quantity - item.discount
        else:
            total += item.price
    summary = {{"total": total, "count": len(items), "avg": total / max(len(items), 1)}}
    return summary
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(commands, "_project_root", lambda: str(tmp_path))
    monkeypatch.setattr(duplication, "_project_root", lambda: str(tmp_path))
    return tmp_path


def _configure(root: Path, extra: str = "") -> None:
    (root / "pyproject.toml").write_text(
        f'[tool.kibo.duplication]\npaths = ["src"]\nmin_tokens = 20\n{extra}'
    )


def test_without_a_section_the_step_is_skipped(project: Path, monkeypatch, capsys) -> None:
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    monkeypatch.setattr(duplication.subprocess, "run", lambda *a, **k: pytest.fail("no debía"))
    assert duplication.run_duplication() == 0
    assert "paso omitido" in capsys.readouterr().err


def test_the_config_falls_back_to_defaults(project: Path) -> None:
    (project / "pyproject.toml").write_text("[tool.kibo.duplication]\n")
    assert duplication.load_config(project) == duplication.DuplicationConfig()


def test_the_command_pins_jscpd_and_fails_only_on_new_clones(project: Path) -> None:
    _configure(project, 'ignore = ["**/gen/**"]\n')
    cfg = duplication.load_config(project)
    args = duplication.jscpd_args(cfg, "/tmp/r", update=False)
    assert args[:3] == ["bunx", f"jscpd@{duplication.JSCPD_VERSION}", "src"]
    assert "--fail-on-new-clones" in args and "--update-baseline" not in args
    assert args[args.index("--ignore") + 1].endswith("**/gen/**")
    update = duplication.jscpd_args(cfg, "/tmp/r", update=True)
    assert "--update-baseline" in update and "--fail-on-new-clones" not in update


def test_only_new_clones_are_listed() -> None:
    side = {"name": "a.py", "start": 1, "end": 9}
    report = {
        "duplicates": [
            {"firstFile": side, "secondFile": {**side, "name": "b.py"}, "lines": 9},
            {
                "firstFile": side,
                "secondFile": {**side, "name": "c.py"},
                "lines": 9,
                "isNew": True,
            },
        ]
    }
    assert duplication.new_clones(report) == ["a.py:1-9  ≈  c.py:1-9  (9 líneas)"]


def test_missing_bun_is_reported(project: Path, monkeypatch, capsys) -> None:
    _configure(project)

    def no_bun(*a, **k):
        raise FileNotFoundError("bunx")

    monkeypatch.setattr(duplication.subprocess, "run", no_bun)
    assert duplication.run_duplication() == 127
    assert "instala bun" in capsys.readouterr().err


def test_the_cli_forwards_update_baseline(monkeypatch) -> None:
    seen: list[bool] = []
    monkeypatch.setattr(duplication, "run_duplication", lambda *, update: seen.append(update) or 0)
    args, extra = cli._build_parser().parse_known_args(["duplication", "--update-baseline"])
    assert args.func(args, extra) == 0
    assert seen == [True]


@pytest.mark.skipif(shutil.which("bunx") is None, reason="requiere bun")
def test_a_new_copy_fails_and_the_baseline_accepts_it(project: Path, capsys) -> None:
    _configure(project)
    (project / "src").mkdir()
    (project / "src" / "a.py").write_text(_BLOCK.format(name="alpha"))
    (project / "src" / "b.py").write_text(_BLOCK.format(name="beta"))
    assert duplication.run_duplication() != 0
    assert "--update-baseline" in capsys.readouterr().err
    assert duplication.run_duplication(update=True) == 0
    assert duplication.run_duplication() == 0
    (project / "src" / "c.py").write_text(_BLOCK.format(name="gamma"))
    assert duplication.run_duplication() == 1
    assert "NUEVO  " in capsys.readouterr().err
