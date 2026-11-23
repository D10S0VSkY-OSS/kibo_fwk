"""Límites de carga cognitiva: tamaño de fichero, de función y de línea.

Configuración en ``[tool.kibo.limits]`` del ``pyproject.toml``::

    [tool.kibo.limits]
    paths = ["src", "tests"]          # qué se mide (por defecto el proyecto)
    exclude = ["**/migrations/**"]    # globs que no se miden (generado, migraciones)
    max_file_lines = 300
    max_function_lines = 50
    max_line_length = 100
    debt = [                          # legado por encima del límite, con fecha
        { path = "src/legacy/big.py", since = "2026-09-12" },
    ]

La lista de deuda solo puede decrecer: un fichero que vuelve a estar dentro de
los límites debe salir de ella, y ningún fichero nuevo puede entrar.
"""

from __future__ import annotations

import ast
import fnmatch
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from kibo_fwk.kibodev.commands import _project_root

_DEFAULT_EXCLUDES = (
    ".venv/**",
    "**/.venv/**",
    "**/node_modules/**",
    "**/__pycache__/**",
    "**/alembic/versions/**",
    "**/migrations/**",
    "build/**",
    "dist/**",
)


@dataclass(frozen=True)
class Limits:
    paths: tuple[str, ...] = (".",)
    exclude: tuple[str, ...] = ()
    max_file_lines: int = 300
    max_function_lines: int = 50
    max_line_length: int = 100
    debt: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def from_pyproject(cls, pyproject: Path) -> Limits:
        section = _limits_section(pyproject)
        return cls(
            paths=tuple(section.get("paths", (".",))),
            exclude=tuple(section.get("exclude", ())),
            max_file_lines=int(section.get("max_file_lines", 300)),
            max_function_lines=int(section.get("max_function_lines", 50)),
            max_line_length=int(section.get("max_line_length", 100)),
            debt=frozenset(entry["path"] for entry in section.get("debt", ())),
        )


def _limits_section(pyproject: Path) -> dict:
    if not pyproject.exists():
        return {}
    data = tomllib.loads(pyproject.read_text())
    tool = data.get("tool", {})
    return tool.get("kibo", {}).get("limits", {})


def python_files(root: Path, limits: Limits) -> list[Path]:
    patterns = (*_DEFAULT_EXCLUDES, *limits.exclude)
    files = (
        path
        for base in limits.paths
        for path in sorted((root / base).rglob("*.py"))
        if path.is_file()
    )
    return [f for f in files if not _excluded(f.relative_to(root).as_posix(), patterns)]


def _excluded(relative: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(relative, pattern) for pattern in patterns)


def file_findings(path: Path, limits: Limits) -> list[str]:
    source = path.read_text(encoding="utf-8", errors="replace")
    lines = source.splitlines()
    findings = []
    if len(lines) > limits.max_file_lines:
        findings.append(f"{len(lines)} líneas (> {limits.max_file_lines})")
    findings.extend(_long_lines(lines, limits.max_line_length))
    findings.extend(_long_functions(source, limits.max_function_lines))
    return findings


def _long_lines(lines: list[str], max_length: int) -> list[str]:
    long = [i for i, line in enumerate(lines, start=1) if len(line) > max_length]
    if not long:
        return []
    return [f"{len(long)} líneas > {max_length} caracteres (primera: {long[0]})"]


def _long_functions(source: str, max_lines: int) -> list[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [f"no se pudo analizar: {error}"]
    return [
        f"función {node.name} de {length} líneas (> {max_lines}) en la línea {node.lineno}"
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        if (length := (node.end_lineno or node.lineno) - node.lineno + 1) > max_lines
    ]


def check(root: Path, limits: Limits) -> list[str]:
    """Violaciones nuevas más deuda obsoleta; vacío cuando todo está en orden."""
    problems = []
    seen_debt = set()
    for path in python_files(root, limits):
        relative = path.relative_to(root).as_posix()
        findings = file_findings(path, limits)
        if relative in limits.debt:
            seen_debt.add(relative)
            if not findings:
                problems.append(f"{relative}: ya cumple los límites; retíralo de la deuda")
            continue
        problems.extend(f"{relative}: {finding}" for finding in findings)
    problems.extend(f"{path}: en la deuda pero no existe" for path in limits.debt - seen_debt)
    return problems


def run_limits() -> int:
    root = Path(_project_root())
    problems = check(root, Limits.from_pyproject(root / "pyproject.toml"))
    for problem in problems:
        print(f"  {problem}", file=sys.stderr)
    return 1 if problems else 0
