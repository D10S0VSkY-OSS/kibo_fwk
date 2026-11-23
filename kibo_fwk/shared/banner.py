"""Startup banner and host/import utilities for kibo_fwk."""

import os
import sys
from typing import Any, List, Optional


def detect_host() -> str:
    """Detect host: 0.0.0.0 for Docker, 127.0.0.1 otherwise."""
    if os.path.exists("/.dockerenv") or os.environ.get("DOCKER_CONTAINER"):
        return "0.0.0.0"
    return "127.0.0.1"


def resolve_import_string(app_instance: Any) -> Optional[str]:
    """Resolve the import string for an app instance (e.g. 'examples.my_app:app').

    Required by uvicorn when using ``workers > 1`` or ``reload=True``,
    since the application must be importable by each subprocess.

    Returns None if the import string cannot be determined.
    """
    main = sys.modules.get("__main__")
    if not main or not getattr(main, "__file__", None):
        return None

    var_name = None
    for name, obj in vars(main).items():
        if obj is app_instance and not name.startswith("_"):
            var_name = name
            break
    if not var_name:
        return None

    file_path = os.path.abspath(str(main.__file__))
    cwd = os.getcwd()
    # Ensure cwd ends with separator for proper containment check
    if not file_path.startswith(cwd + os.sep) and file_path != cwd:
        return None

    rel = os.path.relpath(file_path, cwd)
    module = rel.replace(os.sep, ".").removesuffix(".py")
    return f"{module}:{var_name}"


# ---------------------------------------------------------------------------
# Startup banner
# ---------------------------------------------------------------------------

_BANNER_WIDTH = 58

_GRADIENT_RGB: List[tuple[int, int, int]] = [
    (155, 89, 182),
    (180, 70, 160),
    (210, 60, 130),
    (230, 90, 80),
    (240, 140, 40),
    (243, 180, 18),
]

_BORDER_RGB = (100, 100, 120)


def _load_banner_art() -> List[str]:
    """Load banner ASCII art from banner.txt, with a safe minimal fallback."""
    banner_path = os.path.join(os.path.dirname(__file__), "banner.txt")
    try:
        with open(banner_path, "r", encoding="utf-8") as fh:
            lines = [line.rstrip("\n") for line in fh.readlines()]
        if any(line.strip() for line in lines):
            return lines
    except OSError:
        pass
    return ["K I B O"]


def _rgb(r: int, g: int, b: int, text: str) -> str:
    return f"\033[38;2;{r};{g};{b}m{text}\033[0m"


def _border(text: str, is_tty: bool) -> str:
    if is_tty:
        return _rgb(*_BORDER_RGB, text)
    return text


def _center_line(content: str, width: int) -> str:
    padding = max(width - len(content), 0)
    left = padding // 2
    right = padding - left
    return " " * left + content + " " * right


def _terminal_width() -> int:
    """Detect terminal width with fallback to 80."""
    try:
        return os.get_terminal_size(sys.stderr.fileno()).columns
    except (OSError, ValueError, AttributeError):
        return 80


def print_banner(mode: str, host: str, port: int, mtls_info: str = ""):
    """Print the kibo_fwk ASCII banner centered on the terminal."""
    is_tty = hasattr(sys.stderr, "isatty") and sys.stderr.isatty()
    banner_art = _load_banner_art()
    content_width = max((len(line) for line in banner_art), default=0)
    w = max(_BANNER_WIDTH, content_width + 4)
    inner = w - 4
    term_w = _terminal_width()
    margin = " " * max((term_w - w) // 2, 0)

    top = _border("+" + "-" * (w - 2) + "+", is_tty)
    bot = top
    pipe_l = _border("| ", is_tty)
    pipe_r = _border(" |", is_tty)
    empty = _border("|", is_tty) + " " * (w - 2) + _border("|", is_tty)

    out = sys.stderr.write

    out("\n")
    out(margin + top + "\n")
    out(margin + empty + "\n")

    for i, line in enumerate(banner_art):
        padded = _center_line(line, inner)
        color = _GRADIENT_RGB[i % len(_GRADIENT_RGB)]
        if is_tty:
            out(margin + pipe_l + _rgb(*color, padded) + pipe_r + "\n")
        else:
            out(margin + pipe_l + padded + pipe_r + "\n")

    out(margin + empty + "\n")

    dim = "\033[2m" if is_tty else ""
    cyan = "\033[36m" if is_tty else ""
    reset = "\033[0m" if is_tty else ""

    info_lines = [
        ("Mode", mode),
        ("Host", f"{host}:{port}"),
    ]
    if mtls_info:
        info_lines.append(("mTLS", mtls_info))

    for label, value in info_lines:
        colored_text = f"{dim}{label}:{reset} {cyan}{value}{reset}"
        raw_text = f"{label}: {value}"

        if is_tty:
            left_space = (inner - len(raw_text)) // 2
            right_space = inner - len(raw_text) - left_space
            padded = " " * left_space + colored_text + " " * right_space
            out(margin + pipe_l + padded + pipe_r + "\n")
        else:
            pad = _center_line(raw_text, inner)
            out(margin + pipe_l + pad + pipe_r + "\n")

    out(margin + empty + "\n")
    out(margin + bot + "\n")
    out("\n")
