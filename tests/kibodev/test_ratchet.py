from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from kibo_fwk.kibodev import ratchet

PYPROJECT = '[tool.pytest.ini_options]\naddopts = "-q --cov=pkg --cov-fail-under={}"\n'


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    project = tmp_path / "svc"
    project.mkdir()
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@t")
    _git(tmp_path, "config", "user.name", "t")
    (project / "pyproject.toml").write_text(PYPROJECT.format(50))
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    monkeypatch.setattr(ratchet, "_project_root", lambda: str(project))
    return project


def test_read_fail_under_parses_int_and_float_or_none() -> None:
    assert ratchet.read_fail_under(PYPROJECT.format(80)) == 80
    assert ratchet.read_fail_under('addopts = "--cov-fail-under 92.5"') == 92.5
    assert ratchet.read_fail_under('addopts = "-q"') is None


def test_lowering_the_threshold_fails(repo: Path, capsys) -> None:
    (repo / "pyproject.toml").write_text(PYPROJECT.format(40))
    assert ratchet.run_ratchet("HEAD") == 1
    assert "bajó de 50" in capsys.readouterr().err


def test_removing_the_threshold_fails(repo: Path) -> None:
    (repo / "pyproject.toml").write_text('addopts = "-q"\n')
    assert ratchet.run_ratchet("HEAD") == 1


def test_keeping_or_raising_passes(repo: Path, capsys) -> None:
    assert ratchet.run_ratchet("HEAD") == 0
    (repo / "pyproject.toml").write_text(PYPROJECT.format(55))
    assert ratchet.run_ratchet("HEAD") == 0
    assert "55 ≥ 50" in capsys.readouterr().out


def test_base_without_threshold_passes_with_notice(repo: Path, capsys) -> None:
    (repo / "pyproject.toml").write_text('addopts = "-q"\n')
    _git(repo.parent, "commit", "-qam", "sin umbral")
    (repo / "pyproject.toml").write_text(PYPROJECT.format(10))
    assert ratchet.run_ratchet("HEAD") == 0
    assert "nada que proteger" in capsys.readouterr().out


def test_outside_a_git_repo_there_is_no_base(tmp_path: Path, monkeypatch) -> None:
    project = tmp_path / "loose"
    project.mkdir()
    (project / "pyproject.toml").write_text(PYPROJECT.format(10))
    monkeypatch.setattr(ratchet, "_project_root", lambda: str(project))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    assert ratchet.pyproject_at_ref("HEAD", project) is None
    assert ratchet.run_ratchet("HEAD") == 0
