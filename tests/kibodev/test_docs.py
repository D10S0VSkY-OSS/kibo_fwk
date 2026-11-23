from __future__ import annotations

from pathlib import Path

from kibo_fwk.kibodev import commands, docs


def _project_with_docs(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "index.html").write_text("<html></html>")
    return root


def test_run_docs_serves_docs_on_localhost(monkeypatch, tmp_path: Path) -> None:
    root = _project_with_docs(tmp_path)
    executed: list[list[str]] = []
    monkeypatch.setattr(commands, "_project_root", lambda: str(root))
    monkeypatch.setattr(commands, "_exec", lambda args: executed.append(args) or 0)

    assert docs.run_docs(9000) == 0
    assert executed == [docs.docs_command(9000)]
    assert "--bind" in executed[0] and "127.0.0.1" in executed[0]
    assert executed[0][-2:] == ["--directory", "docs"]


def test_run_docs_fails_without_index(monkeypatch, tmp_path: Path) -> None:
    root = tmp_path / "empty"
    root.mkdir()
    monkeypatch.setattr(commands, "_project_root", lambda: str(root))
    monkeypatch.setattr(commands, "_exec", lambda args: 0)

    assert docs.run_docs() == 1


def test_run_docs_opens_browser_when_asked(monkeypatch, tmp_path: Path) -> None:
    root = _project_with_docs(tmp_path)
    opened: list[str] = []
    monkeypatch.setattr(commands, "_project_root", lambda: str(root))
    monkeypatch.setattr(commands, "_exec", lambda args: 0)
    monkeypatch.setattr(docs.webbrowser, "open", lambda url: opened.append(url))

    class ImmediateTimer:
        def __init__(self, delay, function, args=()):
            self._call = lambda: function(*args)

        def start(self) -> None:
            self._call()

    monkeypatch.setattr(docs.threading, "Timer", ImmediateTimer)

    assert docs.run_docs(8081, open_browser=True) == 0
    assert opened == ["http://127.0.0.1:8081/index.html"]
