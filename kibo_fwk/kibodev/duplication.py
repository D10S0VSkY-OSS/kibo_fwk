"""Duplicación de código con jscpd, como trinquete sobre una línea base.

Configuración en ``[tool.kibo.duplication]`` del ``pyproject.toml``::

    [tool.kibo.duplication]
    paths = ["src"]                       # qué se mide (por defecto el proyecto)
    ignore = ["**/alembic/versions/**"]   # globs que no se miden
    min_tokens = 70                       # tamaño mínimo de un clon
    baseline = ".jscpd-baseline.json"     # huellas de la duplicación aceptada

La duplicación registrada en la línea base no falla; un clon nuevo sí, y se
lista con fichero y líneas. ``kibo duplication --update-baseline`` regenera la
línea base (el cambio queda visible en la revisión del PR). Sin la sección el
paso se omite. jscpd se ejecuta con ``bunx`` y versión fijada.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from kibo_fwk.kibodev.commands import _project_root

JSCPD_VERSION = "5.4.3"
_DEFAULT_IGNORE = (
    "**/.venv/**",
    "**/node_modules/**",
    "**/__pycache__/**",
    "**/alembic/versions/**",
    "**/migrations/**",
)


@dataclass(frozen=True)
class DuplicationConfig:
    paths: tuple[str, ...] = (".",)
    ignore: tuple[str, ...] = ()
    min_tokens: int = 70
    baseline: str = ".jscpd-baseline.json"


def load_config(root: Path) -> DuplicationConfig | None:
    """La sección ``[tool.kibo.duplication]``, o ``None`` si no existe."""
    pyproject = root / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text()) if pyproject.exists() else {}
    section = data.get("tool", {}).get("kibo", {}).get("duplication")
    if section is None:
        return None
    defaults = DuplicationConfig()
    return DuplicationConfig(
        paths=tuple(section.get("paths", defaults.paths)),
        ignore=tuple(section.get("ignore", defaults.ignore)),
        min_tokens=int(section.get("min_tokens", defaults.min_tokens)),
        baseline=str(section.get("baseline", defaults.baseline)),
    )


def jscpd_args(cfg: DuplicationConfig, report_dir: str, *, update: bool) -> list[str]:
    """Línea de comandos de jscpd para comprobar o regenerar la línea base."""
    ignore = ",".join((*_DEFAULT_IGNORE, *cfg.ignore))
    mode = ["--update-baseline"] if update else ["--fail-on-new-clones"]
    return [
        "bunx",
        f"jscpd@{JSCPD_VERSION}",
        *cfg.paths,
        "--min-tokens",
        str(cfg.min_tokens),
        "--ignore",
        ignore,
        "--baseline",
        cfg.baseline,
        *mode,
        "--silent",
        "--reporters",
        "json",
        "--output",
        report_dir,
    ]


def _location(side: dict) -> str:
    return f"{side['name']}:{side['start']}-{side['end']}"


def new_clones(report: dict) -> list[str]:
    """Una línea por clon que no está en la línea base."""
    return [
        f"{_location(dup['firstFile'])}  ≈  {_location(dup['secondFile'])}  ({dup['lines']} líneas)"
        for dup in report.get("duplicates", [])
        if dup.get("isNew")
    ]


def _summary(report: dict) -> str:
    total = report.get("statistics", {}).get("total", {})
    return (
        f"{total.get('clones', 0)} clones, {total.get('percentage', 0):.2f} % duplicado"
        f" ({total.get('newClones', 0)} nuevos)"
    )


def _explain_failure(root: Path, cfg: DuplicationConfig, report_dir: str) -> None:
    if not (root / cfg.baseline).exists():
        print(
            f"  ✖ falta la línea base {cfg.baseline} — "
            "ejecuta `kibo duplication --update-baseline`",
            file=sys.stderr,
        )
        return
    report_file = Path(report_dir, "jscpd-report.json")
    if not report_file.exists():
        return
    report = json.loads(report_file.read_text())
    print(f"  {_summary(report)}", file=sys.stderr)
    for line in new_clones(report):
        print(f"    NUEVO  {line}", file=sys.stderr)


def run_duplication(*, update: bool = False) -> int:
    """Ejecuta jscpd según ``[tool.kibo.duplication]``; 0 si no hay clones nuevos."""
    root = Path(_project_root())
    cfg = load_config(root)
    if cfg is None:
        print("  (sin [tool.kibo.duplication]; paso omitido)", file=sys.stderr)
        return 0
    with tempfile.TemporaryDirectory(prefix="kibo-jscpd-") as report_dir:
        try:
            code = subprocess.run(jscpd_args(cfg, report_dir, update=update), cwd=root).returncode
        except FileNotFoundError:
            print("ERROR: bunx no encontrado — instala bun (https://bun.sh)", file=sys.stderr)
            return 127
        if code != 0:
            _explain_failure(root, cfg, report_dir)
    return code
