"""Seguridad y complejidad como trinquete sobre una línea base.

Configuración en el ``pyproject.toml``::

    [tool.kibo.security]
    paths = ["src"]                           # qué se analiza
    semgrep = ["p/python"]                    # reglas de Semgrep; [] lo omite
    audit_dependencies = true                 # pip-audit sobre uv.lock
    baseline = ".kibo-security-baseline.json"

    [tool.kibo.complexity]
    paths = ["src"]
    max = 10                                  # complejidad ciclomática (ruff C901)
    baseline = ".kibo-complexity-baseline.json"

``security`` junta las reglas ``S`` de ruff (bandit), Semgrep y pip-audit;
``complexity``, la regla C901 de ruff. Cada hallazgo se reduce a una huella
sin número de línea (herramienta, regla, fichero y texto de la línea), así que
mover código no lo vuelve nuevo. Lo que ya está en la línea base no falla; un
hallazgo nuevo sí. ``kibo security|complexity --update-baseline`` la regenera y
el cambio queda visible en la revisión del PR. Sin la sección, el paso se omite.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kibo_fwk.kibodev.commands import _project_root

SEMGREP_VERSION = "1.186.0"
PIP_AUDIT_VERSION = "2.10.1"


@dataclass(frozen=True)
class Finding:
    tool: str
    rule: str
    path: str
    line: int
    text: str
    message: str

    @property
    def fingerprint(self) -> str:
        digest = hashlib.sha1(self.text.strip().encode()).hexdigest()[:12]
        return f"{self.tool}:{self.rule}:{self.path}:{digest}"

    def describe(self) -> str:
        where = f"{self.path}:{self.line}" if self.line else self.path
        return f"{where}  [{self.tool} {self.rule}] {self.message}"


@dataclass(frozen=True)
class Config:
    name: str
    paths: tuple[str, ...]
    baseline: str
    semgrep: tuple[str, ...] = ()
    audit_dependencies: bool = False
    max_complexity: int = 10


def load_config(root: Path, name: str) -> Config | None:
    """La sección ``[tool.kibo.<name>]``, o ``None`` si no existe."""
    pyproject = root / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text()) if pyproject.exists() else {}
    section = data.get("tool", {}).get("kibo", {}).get(name)
    if section is None:
        return None
    return Config(
        name=name,
        paths=tuple(section.get("paths", ["."])),
        baseline=str(section.get("baseline", f".kibo-{name}-baseline.json")),
        semgrep=tuple(section.get("semgrep", ["p/python"])),
        audit_dependencies=bool(section.get("audit_dependencies", True)),
        max_complexity=int(section.get("max", 10)),
    )


def _source_line(root: Path, path: str, line: int) -> str:
    try:
        return (root / path).read_text(errors="replace").splitlines()[line - 1]
    except (OSError, IndexError):
        return ""


def _relative(root: Path, filename: str) -> str:
    path = Path(filename)
    return str(path.resolve().relative_to(root)) if path.is_absolute() else filename


def _run_json(args: list[str], root: Path) -> Any:
    """Ejecuta una herramienta que escribe JSON en stdout (sale ≠0 si encuentra algo)."""
    proc = subprocess.run(args, cwd=root, capture_output=True, text=True)
    failure = f"{args[0]} {args[1]} {args[2]} falló:\n{proc.stderr.strip()}"
    # Sin informe no hay "0 hallazgos": la herramienta falta o no ha podido analizar.
    if proc.returncode not in (0, 1):
        raise RuntimeError(failure)
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(failure) from exc


def ruff_findings(root: Path, cfg: Config, rules: str) -> list[Finding]:
    args = ["uv", "run", "ruff", "check", "--no-fix", "--output-format", "json"]
    args += ["--select", rules, "--config", f"lint.mccabe.max-complexity={cfg.max_complexity}"]
    report = _run_json([*args, *cfg.paths], root)
    found = []
    for item in report:
        path, line = _relative(root, item["filename"]), item["location"]["row"]
        text = _source_line(root, path, line)
        found.append(Finding("ruff", item["code"], path, line, text, item["message"]))
    return found


def semgrep_findings(root: Path, cfg: Config) -> list[Finding]:
    if not cfg.semgrep:
        return []
    configs = [arg for rule in cfg.semgrep for arg in ("--config", rule)]
    args = ["uvx", f"semgrep@{SEMGREP_VERSION}", "scan", "--json", "--quiet", "--metrics=off"]
    report = _run_json([*args, *configs, *cfg.paths], root)
    found = []
    for item in report.get("results", []):
        path, line = item["path"], item["start"]["line"]
        rule = item["check_id"].rsplit(".", 1)[-1]
        message = item["extra"].get("message", "").splitlines()[0][:160]
        found.append(Finding("semgrep", rule, path, line, _source_line(root, path, line), message))
    return found


def dependency_findings(root: Path, cfg: Config) -> list[Finding]:
    if not cfg.audit_dependencies or not (root / "uv.lock").exists():
        return []
    with tempfile.NamedTemporaryFile("w+", suffix=".txt") as reqs:
        # Dependencias por defecto: los extras pueden ser excluyentes (cpu/cu126).
        export = ["uv", "export", "--frozen", "--no-hashes", "--no-header"]
        export += ["--no-emit-project", "--no-emit-local", "-o", reqs.name]
        done = subprocess.run(export, cwd=root, capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError(f"uv export falló:\n{done.stderr.strip()}")
        audit = ["uvx", f"pip-audit@{PIP_AUDIT_VERSION}", "-r", reqs.name]
        report = _run_json([*audit, "--no-deps", "--disable-pip", "-f", "json"], root)
    return [
        Finding("pip-audit", vuln["id"], dep["name"], 0, dep["name"], _fix_hint(dep, vuln))
        for dep in report.get("dependencies", [])
        for vuln in dep.get("vulns", [])
    ]


def _fix_hint(dep: dict, vuln: dict) -> str:
    fixes = ", ".join(vuln.get("fix_versions", [])) or "sin versión corregida"
    return f"{dep['name']} {dep['version']} vulnerable (corregido en: {fixes})"


def _collectors(name: str) -> tuple[Callable[[Path, Config], list[Finding]], ...]:
    if name == "complexity":
        return (lambda root, cfg: ruff_findings(root, cfg, "C901"),)
    return (lambda root, cfg: ruff_findings(root, cfg, "S"), semgrep_findings, dependency_findings)


def new_findings(found: Iterable[Finding], baseline: Iterable[str]) -> list[Finding]:
    """Los hallazgos que la línea base no cubre (cuenta repeticiones de una huella)."""
    allowed = Counter(baseline)
    fresh = []
    for finding in found:
        if allowed[finding.fingerprint] > 0:
            allowed[finding.fingerprint] -= 1
        else:
            fresh.append(finding)
    return fresh


def run_findings(name: str, *, update: bool = False) -> int:
    """Paso ``security`` o ``complexity``; 0 si no hay hallazgos nuevos."""
    root = Path(_project_root()).resolve()
    cfg = load_config(root, name)
    if cfg is None:
        print(f"  (sin [tool.kibo.{name}]; paso omitido)", file=sys.stderr)
        return 0
    try:
        found = [f for collect in _collectors(name) for f in collect(root, cfg)]
    except (RuntimeError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    baseline_file = root / cfg.baseline
    if update:
        prints = sorted(f.fingerprint for f in found)
        baseline_file.write_text(json.dumps(prints, indent=2) + "\n")
        print(f"  línea base {cfg.baseline}: {len(prints)} hallazgos aceptados", file=sys.stderr)
        return 0
    if not baseline_file.exists():
        print(
            f"  ✖ falta {cfg.baseline} — ejecuta `kibo {name} --update-baseline`", file=sys.stderr
        )
        return 1
    fresh = new_findings(found, json.loads(baseline_file.read_text()))
    print(f"  {len(found)} hallazgos, {len(fresh)} nuevos", file=sys.stderr)
    for finding in fresh:
        print(f"    NUEVO  {finding.describe()}", file=sys.stderr)
    return 1 if fresh else 0
