"""`kibo secrets` must see every file of the project, not only what git tracks."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kibo_fwk.kibodev import secret_scan


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _write_fake_key(path: Path) -> None:
    # Built at runtime: a literal key here would trip the scanners of this repository.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'KEY = "{"AK" + "IA"}{"Q3EGRT7YZ2KLMN4P"}"\n')


def _scanned_findings(project: Path) -> set[str]:
    scan = [sys.executable, "-m", "kibo_fwk.kibodev.secret_scan", "scan"]
    done = subprocess.run(scan, cwd=project, capture_output=True, text=True, check=True)
    return set(json.loads(done.stdout)["results"])


def test_project_files_include_untracked_but_not_ignored(tmp_path: Path, monkeypatch) -> None:
    _git(tmp_path, "init", "-q")
    for name in ("tracked.py", "new ñ.py", "ignored.py"):
        (tmp_path / name).write_text("")
    (tmp_path / ".gitignore").write_text("ignored.py\n")
    _git(tmp_path, "add", "tracked.py")
    monkeypatch.chdir(tmp_path)

    assert secret_scan.project_files() == {".gitignore", "tracked.py", "new ñ.py"}


@pytest.mark.parametrize("tracked", [True, False])
def test_finds_secrets_in_a_monorepo_subfolder(tmp_path: Path, tracked: bool) -> None:
    _git(tmp_path, "init", "-q")
    service = tmp_path / "services" / "orders"
    _write_fake_key(service / "leak.py")
    _write_fake_key(tmp_path / "other" / "leak.py")
    if tracked:
        _git(tmp_path, "add", "-A")

    assert _scanned_findings(service) == {"leak.py"}


def test_without_git_scans_everything_but_dependencies(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    _write_fake_key(tmp_path / "src" / "leak.py")
    _write_fake_key(tmp_path / ".venv" / "lib" / "leak.py")

    assert _scanned_findings(tmp_path) == {"src/leak.py"}
