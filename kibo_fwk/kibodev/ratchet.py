"""Ratchet de cobertura: el umbral `--cov-fail-under` solo puede subir.

`kibo ratchet --base <ref>` compara el umbral del `pyproject.toml` de trabajo
con el de la misma ruta en `<ref>` (por defecto `origin/main`). Bajarlo es un
error; subirlo o mantenerlo, no. Sin umbral en la base no hay nada que
proteger y el comando pasa avisando.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from kibo_fwk.kibodev.commands import _project_root

_FAIL_UNDER = re.compile(r"--cov-fail-under[= ](\d+(?:\.\d+)?)")


def read_fail_under(pyproject_text: str) -> float | None:
    """Umbral declarado en `addopts`, o ``None`` si no hay ninguno."""
    match = _FAIL_UNDER.search(pyproject_text)
    return float(match.group(1)) if match else None


def pyproject_at_ref(ref: str, project_root: Path) -> str | None:
    """Contenido de `pyproject.toml` en *ref*, o ``None`` si no existe ahí."""
    toplevel = _git(["rev-parse", "--show-toplevel"], project_root)
    if toplevel is None:
        return None
    relative = (project_root / "pyproject.toml").relative_to(Path(toplevel))
    return _git(["show", f"{ref}:{relative.as_posix()}"], project_root)


def _git(args: list[str], cwd: Path) -> str | None:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def run_ratchet(base_ref: str = "origin/main") -> int:
    project_root = Path(_project_root())
    current = read_fail_under((project_root / "pyproject.toml").read_text())
    base_text = pyproject_at_ref(base_ref, project_root)
    base = read_fail_under(base_text) if base_text is not None else None
    return _report(current, base, base_ref)


def _report(current: float | None, base: float | None, base_ref: str) -> int:
    if base is None:
        print(f"ratchet: sin umbral de cobertura en {base_ref}; nada que proteger")
        return 0
    if current is None or current < base:
        shown = "ninguno" if current is None else f"{current:g}"
        print(
            f"ratchet: --cov-fail-under bajó de {base:g} ({base_ref}) a {shown}; "
            "el umbral solo puede subir",
            file=sys.stderr,
        )
        return 1
    print(f"ratchet: --cov-fail-under {current:g} ≥ {base:g} ({base_ref})")
    return 0
