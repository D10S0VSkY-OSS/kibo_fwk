from __future__ import annotations

from pathlib import Path

from kibo_fwk.kibodev import commands


def test_run_debug_uses_debugpy(monkeypatch, tmp_path: Path) -> None:
    project_root = tmp_path / "proj"
    project_root.mkdir()
    target = project_root / "main.py"
    target.write_text("print('hello')\n")

    captured: dict[str, object] = {}

    class DummyResult:
        returncode = 0

    def fake_run(args, cwd):
        captured["args"] = args
        captured["cwd"] = cwd
        return DummyResult()

    monkeypatch.setattr(commands, "_project_root", lambda: str(project_root))
    monkeypatch.setattr(commands.subprocess, "run", fake_run)

    code = commands.run_debug("main.py", ["--port", "8080"])

    assert code == 0
    assert captured["cwd"] == str(project_root)
    assert captured["args"] == [
        "uv",
        "run",
        "--with",
        "debugpy",
        "python",
        "-m",
        "debugpy",
        "--listen",
        "127.0.0.1:5678",
        "--wait-for-client",
        str(target),
        "--port",
        "8080",
    ]


def test_run_debug_supports_no_wait(monkeypatch, tmp_path: Path) -> None:
    project_root = tmp_path / "proj"
    project_root.mkdir()
    target = project_root / "main.py"
    target.write_text("print('hello')\n")

    captured: dict[str, object] = {}

    class DummyResult:
        returncode = 0

    def fake_run(args, cwd):
        captured["args"] = args
        return DummyResult()

    monkeypatch.setattr(commands, "_project_root", lambda: str(project_root))
    monkeypatch.setattr(commands.subprocess, "run", fake_run)

    code = commands.run_debug("main.py", [], listen="0.0.0.0:9000", wait_for_client=False)

    assert code == 0
    assert captured["args"] == [
        "uv",
        "run",
        "--with",
        "debugpy",
        "python",
        "-m",
        "debugpy",
        "--listen",
        "0.0.0.0:9000",
        str(target),
    ]


def test_secret_exclude_patterns_reads_pyproject(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.kibo.secrets]\nexclude_files = ["^docs/arquitectura/", "fixtures/"]\n'
    )
    monkeypatch.setattr(commands, "_project_root", lambda: str(tmp_path))

    patterns = commands.secret_exclude_patterns()

    assert patterns == [
        r"\.secrets\.baseline",
        r"\.jscpd-baseline\.json",
        r"\.kibo-[a-z]+-baseline\.json",
        "^docs/arquitectura/",
        "fixtures/",
    ]


def test_secret_exclude_patterns_without_config(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    monkeypatch.setattr(commands, "_project_root", lambda: str(tmp_path))

    builtin = [
        r"\.secrets\.baseline",
        r"\.jscpd-baseline\.json",
        r"\.kibo-[a-z]+-baseline\.json",
    ]
    assert commands.secret_exclude_patterns() == builtin
    assert commands._secret_exclude_args() == [
        arg for pattern in builtin for arg in ("--exclude-files", pattern)
    ]
