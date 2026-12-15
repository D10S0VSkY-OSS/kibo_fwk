"""Entry point for the ``kibo`` CLI.

Usage::

    kibo test              # uv run pytest tests/
    kibo format            # uv run ruff format .
    kibo verify            # secrets → format → type-check → lint-fix →
                           # architecture → limits → complexity →
                           # duplication → security → tests
    kibo duplication       # jscpd: falla con código duplicado nuevo
    kibo limits            # tamaño de fichero, función y línea
    kibo complexity        # ruff C901: falla con funciones complejas nuevas
    kibo security          # ruff S + Semgrep + pip-audit: falla con hallazgos nuevos
    kibo secrets           # detect-secrets scan (non-interactive, CI-safe)
    kibo secrets --audit   # detect-secrets scan + interactive audit
    kibo compile           # uv run ty check
    kibo ratchet           # --cov-fail-under no puede bajar respecto a origin/main
    kibo start             # uv run main.py (default)
    kibo start <path>      # uv run <path>
    kibo debug             # uv run --with debugpy python -m debugpy main.py
    kibo docs              # sirve docs/ en http://127.0.0.1:8080 (--open abre el navegador)

Any extra arguments after the subcommand are forwarded to the underlying tool.
For example::

    kibo test -k test_invoke -v
    kibo format --check
    kibo compile --warn-on error
    kibo start examples/rest_server_example.py --host 0.0.0.0
    kibo debug --listen 5679 --no-wait
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from kibo_fwk.kibodev import commands, docs, ratchet


@dataclass(frozen=True)
class _Argument:
    flags: tuple[str, ...]
    options: dict[str, Any]


@dataclass(frozen=True)
class _Command:
    name: str
    help: str
    handler: Callable[[argparse.Namespace, list[str]], int]
    arguments: tuple[_Argument, ...] = ()


def _flag(*flags: str, **options: Any) -> _Argument:
    return _Argument(flags, options)


def _build_parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="kibo", description="kibo development CLI")
    sub = root.add_subparsers(dest="command", required=True)
    for command in COMMANDS:
        _register(sub, command)
    return root


def _register(sub: argparse._SubParsersAction, command: _Command) -> None:
    parser = sub.add_parser(command.name, help=command.help)
    for argument in command.arguments:
        parser.add_argument(*argument.flags, **argument.options)
    parser.set_defaults(func=command.handler)


# ── Command handlers ───────────────────────────────────────────────────────────


def _cmd_test(args: argparse.Namespace, extra: list[str]) -> int:
    return commands.run_test(extra)


def _cmd_format(args: argparse.Namespace, extra: list[str]) -> int:
    return commands.run_format(extra)


def _cmd_verify(args: argparse.Namespace, extra: list[str]) -> int:
    return commands.run_verify(extra, unsafe=args.unsafe_fixes)


def _cmd_secrets(args: argparse.Namespace, extra: list[str]) -> int:
    return commands.run_secrets(extra, audit=args.audit)


def _cmd_compile(args: argparse.Namespace, extra: list[str]) -> int:
    return commands.run_compile(extra)


def _cmd_start(args: argparse.Namespace, extra: list[str]) -> int:
    return commands.run_start(args.path, extra)


def _cmd_debug(args: argparse.Namespace, extra: list[str]) -> int:
    return commands.run_debug(
        args.path,
        extra,
        listen=args.listen,
        wait_for_client=not args.no_wait,
    )


def _cmd_docs(args: argparse.Namespace, extra: list[str]) -> int:
    return docs.run_docs(args.port, open_browser=args.open)


def _cmd_duplication(args: argparse.Namespace, extra: list[str]) -> int:
    from kibo_fwk.kibodev.duplication import run_duplication

    return run_duplication(update=args.update_baseline)


def _cmd_limits(args: argparse.Namespace, extra: list[str]) -> int:
    from kibo_fwk.kibodev.limits import run_limits

    return run_limits()


def _cmd_findings(args: argparse.Namespace, extra: list[str]) -> int:
    from kibo_fwk.kibodev.findings import run_findings

    return run_findings(args.command, update=args.update_baseline)


def _cmd_ratchet(args: argparse.Namespace, extra: list[str]) -> int:
    return ratchet.run_ratchet(args.base)


def _cmd_check_examples(args: argparse.Namespace, extra: list[str]) -> int:
    only = args.examples if args.examples else None
    return commands.run_check_examples(only)


# ── Command table ──────────────────────────────────────────────────────────────

_SERVER_PATH = _flag(
    "path",
    nargs="?",
    default="main.py",
    help="Path to the server script (default: main.py in current directory)",
)

COMMANDS: tuple[_Command, ...] = (
    _Command("test", "Run pytest (uv run pytest tests/)", _cmd_test),
    _Command("format", "Auto-format with ruff (uv run ruff format .)", _cmd_format),
    _Command(
        "secrets",
        "Scan & detect secrets (detect-secrets)",
        _cmd_secrets,
        (
            _flag(
                "--audit",
                action="store_true",
                default=False,
                help="After detecting unreviewed secrets, open interactive audit",
            ),
        ),
    ),
    _Command(
        "verify",
        "Full quality pipeline: secrets → format → type-check → lint-fix → "
        "architecture → limits → complexity → duplication → security → tests",
        _cmd_verify,
        (
            _flag(
                "--unsafe-fixes",
                action="store_true",
                default=False,
                help="Pass --unsafe-fixes to ruff check",
            ),
        ),
    ),
    _Command("limits", "Fail on files, functions or lines over the size limits", _cmd_limits),
    _Command(
        "duplication",
        "Fail on new copy-pasted code (jscpd over a baseline)",
        _cmd_duplication,
        (
            _flag(
                "--update-baseline",
                action="store_true",
                default=False,
                help="Accept the current duplication as the new baseline",
            ),
        ),
    ),
    *(
        _Command(
            name,
            help_text,
            _cmd_findings,
            (
                _flag(
                    "--update-baseline",
                    action="store_true",
                    default=False,
                    help="Accept the current findings as the new baseline",
                ),
            ),
        )
        for name, help_text in (
            ("complexity", "Fail on new complex functions (ruff C901 over a baseline)"),
            ("security", "Fail on new security findings (ruff S, Semgrep, pip-audit)"),
        )
    ),
    _Command("compile", "Type-check with ty (uv run ty check)", _cmd_compile),
    _Command("start", "Start a server (uv run <path>)", _cmd_start, (_SERVER_PATH,)),
    _Command(
        "debug",
        "Start a server under debugpy via uv run",
        _cmd_debug,
        (
            _SERVER_PATH,
            _flag(
                "--listen",
                default="127.0.0.1:5678",
                help="Host:port for debugpy to listen on (default: 127.0.0.1:5678)",
            ),
            _flag(
                "--no-wait",
                action="store_true",
                default=False,
                help="Start the app immediately instead of waiting for a debugger",
            ),
        ),
    ),
    _Command(
        "docs",
        "Serve docs/ locally (python -m http.server)",
        _cmd_docs,
        (
            _flag("--port", type=int, default=docs.DEFAULT_PORT, help="Port (default: 8080)"),
            _flag("--open", action="store_true", default=False, help="Open the browser"),
        ),
    ),
    _Command(
        "ratchet",
        "Fail if --cov-fail-under is lower than in the base ref",
        _cmd_ratchet,
        (
            _flag(
                "--base",
                default="origin/main",
                help="Git ref to compare against (default: origin/main)",
            ),
        ),
    ),
    _Command(
        "check-examples",
        "Start each server example, hit /ping, report pass/fail",
        _cmd_check_examples,
        (
            _flag(
                "examples",
                nargs="*",
                metavar="EXAMPLE",
                help="Specific example filenames to check (default: all)",
            ),
        ),
    ),
)


# ── Main ───────────────────────────────────────────────────────────────────────


def main() -> None:
    parser = _build_parser()
    args, extra = parser.parse_known_args()
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        sys.exit(1)
    sys.exit(func(args, extra))


if __name__ == "__main__":
    main()
