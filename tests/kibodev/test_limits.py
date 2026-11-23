from __future__ import annotations

from pathlib import Path


from kibo_fwk.kibodev import limits as mod
from kibo_fwk.kibodev.limits import Limits, check, file_findings, run_limits

SMALL = Limits(max_file_lines=5, max_function_lines=2, max_line_length=20)


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_file_findings_reports_each_kind_once(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "a.py",
        "def f():\n    x = 1\n    y = 2\n    return x + y\n\n\nz = 'a very long line indeed'\n",
    )
    findings = file_findings(path, SMALL)
    assert findings == [
        "7 líneas (> 5)",
        "1 líneas > 20 caracteres (primera: 7)",
        "función f de 4 líneas (> 2) en la línea 1",
    ]


def test_file_findings_reports_unparseable_files(tmp_path: Path) -> None:
    path = _write(tmp_path, "broken.py", "def (:\n")
    assert file_findings(path, SMALL)[0].startswith("no se pudo analizar")


def test_check_reports_violations_with_relative_paths_and_skips_excludes(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "pkg/ok.py", "x = 1\n")
    _write(tmp_path, "pkg/big.py", "x = 1\n" * 6)
    _write(tmp_path, "pkg/migrations/0001.py", "x = 1\n" * 6)
    _write(tmp_path, "pkg/generated.py", "x = 1\n" * 6)
    limits = Limits(paths=("pkg",), exclude=("pkg/generated.py",), max_file_lines=5)
    assert check(tmp_path, limits) == ["pkg/big.py: 6 líneas (> 5)"]


def test_debt_silences_known_files_but_must_shrink(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/big.py", "x = 1\n" * 6)
    _write(tmp_path, "pkg/fixed.py", "x = 1\n")
    limits = Limits(
        paths=("pkg",),
        max_file_lines=5,
        debt=frozenset({"pkg/big.py", "pkg/fixed.py", "pkg/gone.py"}),
    )
    assert check(tmp_path, limits) == [
        "pkg/fixed.py: ya cumple los límites; retíralo de la deuda",
        "pkg/gone.py: en la deuda pero no existe",
    ]


def test_limits_are_read_from_pyproject(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "pyproject.toml",
        '[tool.kibo.limits]\npaths = ["src"]\nexclude = ["src/gen/**"]\nmax_file_lines = 10\n'
        'debt = [{ path = "src/old.py", since = "2026-09-12" }]\n',
    )
    limits = Limits.from_pyproject(tmp_path / "pyproject.toml")
    assert limits == Limits(
        paths=("src",),
        exclude=("src/gen/**",),
        max_file_lines=10,
        debt=frozenset({"src/old.py"}),
    )
    assert Limits.from_pyproject(tmp_path / "missing.toml") == Limits()


def test_run_limits_prints_problems_and_returns_one(tmp_path: Path, monkeypatch, capsys) -> None:
    _write(tmp_path, "pyproject.toml", "[tool.kibo.limits]\nmax_file_lines = 2\n")
    _write(tmp_path, "m.py", "x = 1\n" * 3)
    monkeypatch.setattr(mod, "_project_root", lambda: str(tmp_path))
    assert run_limits() == 1
    assert "m.py: 3 líneas (> 2)" in capsys.readouterr().err
    (tmp_path / "m.py").write_text("x = 1\n")
    assert run_limits() == 0
