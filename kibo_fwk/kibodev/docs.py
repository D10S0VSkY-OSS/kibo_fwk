"""``kibo docs``: sirve la documentación de ``docs/`` en local.

Sin dependencias: ``python -m http.server`` sobre ``docs/`` (portada de marca,
capítulos y diagramas Archify autocontenidos), solo en ``127.0.0.1``.
"""

from __future__ import annotations

import sys
import threading
import webbrowser
from pathlib import Path

from kibo_fwk.kibodev import commands

DEFAULT_PORT = 8080
_OPEN_DELAY_S = 0.8


def docs_command(port: int) -> list[str]:
    """Comando que sirve ``docs/`` en ``127.0.0.1:<port>``."""
    return [
        "uv", "run", "python", "-m", "http.server", str(port),
        "--bind", "127.0.0.1", "--directory", "docs",
    ]  # fmt: skip


def run_docs(port: int = DEFAULT_PORT, *, open_browser: bool = False) -> int:
    """Sirve ``docs/`` y, con ``open_browser``, abre la portada en el navegador."""
    docs = Path(commands._project_root(), "docs")
    if not (docs / "index.html").is_file():
        print(f"ERROR: no existe {docs / 'index.html'}", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{port}/index.html"
    print(f"Documentación en {url} (Ctrl+C para parar)", file=sys.stderr)
    if open_browser:
        threading.Timer(_OPEN_DELAY_S, webbrowser.open, args=(url,)).start()
    return commands._exec(docs_command(port))
