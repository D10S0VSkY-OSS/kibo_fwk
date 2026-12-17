"""Pure functions that build and execute each dev command via subprocess."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

_COMPILE_RAN = False
# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _exec(args: list[str]) -> int:
    """Run *args* as a subprocess, inheriting stdio. Return the exit code."""
    try:
        result = subprocess.run(args, cwd=_project_root())
        return result.returncode
    except KeyboardInterrupt:
        # Gracefully handle Ctrl+C from child processes (e.g., servers started with uv run)
        return 130
    except FileNotFoundError:
        print(f"ERROR: command not found — {args[0]}", file=sys.stderr)
        return 127


def _project_root() -> str:
    """Return the project root (directory that contains pyproject.toml).

    Walks up from cwd so the CLI works correctly when installed in other
    packages (e.g. kibo blueprints). Falls back to the directory two levels
    above this file only when no pyproject.toml is found above cwd.
    """
    cwd = Path(os.getcwd()).resolve()
    for candidate in (cwd, *cwd.parents):
        if (candidate / "pyproject.toml").exists():
            return str(candidate)
    return str(Path(__file__).resolve().parent.parent)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def _names_a_test_target(arg: str) -> bool:
    """True when *arg* looks like a path or node id rather than a pytest flag.

    ``-q`` and ``--maxfail=3`` tune the run; ``tests/unit`` and
    ``tests/unit/test_x.py::test_y`` say *what* to run instead of everything.
    """
    if arg.startswith("-"):
        return False
    return Path(_project_root(), arg.split("::", 1)[0]).exists()


def run_test(extra: list[str]) -> int:
    """Run the test suite: ``uv run pytest [target|tests/] [extra...]``.

    Defaults to the whole ``tests/`` tree. A repository with more than one
    suite often needs less than that — a project whose integration tests want
    a live database cannot run them from a bare checkout — so an explicit
    target replaces the default rather than being appended to it:
    ``kibo test tests/unit`` runs the unit suite alone, not both.
    """
    targets = [arg for arg in extra if _names_a_test_target(arg)]
    flags = [arg for arg in extra if arg not in targets]
    return _exec(["uv", "run", "pytest", *(targets or ["tests/"]), *flags])


def run_format(extra: list[str]) -> int:
    """Auto-format the codebase: ``uv run ruff format . [extra...]``."""
    return _exec(["uv", "run", "ruff", "format", ".", *extra])


def _normalize_baseline_paths(data: dict, baseline_path: str) -> None:
    """Replace absolute paths in the baseline with relative ones.

    ``detect-secrets`` stores the caller's absolute path in
    ``filters_used[].filename`` — this causes noisy diffs when
    different developers regenerate the baseline from different
    machines.  Normalising to a relative ``.secrets.baseline``
    makes the file machine-independent.
    """
    for filt in data.get("filters_used", []):
        if filt.get("path") == "detect_secrets.filters.common.is_baseline_file":
            filt["filename"] = ".secrets.baseline"
    if "generated_at" not in data:
        return


def secret_exclude_patterns() -> list[str]:
    """Regex de ficheros que detect-secrets no escanea.

    El baseline y las huellas de jscpd (hexadecimales, no secretos) se excluyen
    siempre; el resto sale de ``[tool.kibo.secrets]
    exclude_files`` en ``pyproject.toml`` (p. ej. los HTML autocontenidos, cuyas
    fuentes en base64 parecen secretos de alta entropía).
    """
    pyproject = Path(_project_root(), "pyproject.toml")
    data = tomllib.loads(pyproject.read_text()) if pyproject.exists() else {}
    configured = data.get("tool", {}).get("kibo", {}).get("secrets", {})
    return [
        r"\.secrets\.baseline",
        r"\.jscpd-baseline\.json",
        r"\.kibo-[a-z]+-baseline\.json",
        *configured.get("exclude_files", []),
    ]


def _secret_exclude_args() -> list[str]:
    args: list[str] = []
    for pattern in secret_exclude_patterns():
        args.extend(["--exclude-files", pattern])
    return args


# detect-secrets, widened to untracked files and to projects inside a monorepo.
_SECRET_SCAN = ("uv", "run", "python", "-m", "kibo_fwk.kibodev.secret_scan", "scan")


def run_secrets(extra: list[str], *, audit: bool = False) -> int:
    """Scan for secrets and check against the baseline.

    1. If ``.secrets.baseline`` does not exist, create it with ``detect-secrets scan``.
    2. Re-scan against the existing baseline (``detect-secrets scan --baseline``),
       which updates the baseline in-place preserving known verdicts.
    3. If unreviewed secrets (``is_secret: null``) remain:
       - Without ``audit``: print locations and return 1.
       - With ``audit``: launch ``detect-secrets audit`` interactively, then re-check.

    Las herramientas salen del grupo ``dev`` del proyecto (``uv run``), nunca de
    ``uvx``: así la versión que corre en local y en CI es la que pina el lock.
    """
    baseline = os.path.join(_project_root(), ".secrets.baseline")
    _exclude = _secret_exclude_args()

    if not os.path.isfile(baseline):
        print("→ No .secrets.baseline found — creating one …", file=sys.stderr)
        # detect-secrets >=1.0 removed -o; redirect stdout to the baseline file
        with open(baseline, "w") as f:
            result = subprocess.run(
                [*_SECRET_SCAN, *_exclude, *extra],
                stdout=f,
                cwd=_project_root(),
            )
        if result.returncode != 0:
            return result.returncode
        print("✔ Baseline created — checking for unreviewed secrets …", file=sys.stderr)
        # Fall through to the unreviewed-secrets check below (no second run needed)
        code = 0
    else:
        # Re-scan against existing baseline: updates the file in-place, new secrets get is_secret=null
        code = _exec(
            [
                *_SECRET_SCAN,
                "--baseline",
                baseline,
                *_exclude,
                *extra,
            ]
        )
    if code != 0:
        return code

    try:
        with open(baseline) as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: could not read baseline — {exc}", file=sys.stderr)
        return 1

    _normalize_baseline_paths(data, baseline)
    with open(baseline, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")

    unreviewed = [
        (filename, secret["line_number"])
        for filename, secrets in data.get("results", {}).items()
        for secret in secrets
        if secret.get("is_secret") is None
    ]

    if not unreviewed:
        print("✔ No new secrets detected.", file=sys.stderr)
        return 0

    print(f"✖ {len(unreviewed)} unreviewed secret(s) found:", file=sys.stderr)
    for filename, lineno in unreviewed:
        print(f"  {filename}:{lineno}", file=sys.stderr)

    if audit:
        print("→ Launching interactive audit …", file=sys.stderr)
        code = _exec(["uv", "run", "detect-secrets", "audit", baseline])
        if code != 0:
            return code
        # Re-check after audit: return 1 if secrets remain unreviewed
        try:
            with open(baseline) as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"ERROR: could not read baseline after audit — {exc}", file=sys.stderr)
            return 1
        still_unreviewed = sum(
            1
            for secrets in data.get("results", {}).values()
            for secret in secrets
            if secret.get("is_secret") is None
        )
        if still_unreviewed:
            print(f"✖ {still_unreviewed} secret(s) still unreviewed.", file=sys.stderr)
            return 1
        print("✔ All secrets reviewed.", file=sys.stderr)
        return 0

    print("  → Run `kibo secrets --audit` to review interactively.", file=sys.stderr)
    return 1


def run_compile(extra: list[str]) -> int:
    """Type-check the project: ``uv run ty check [extra...]``."""
    return _exec(["uv", "run", "ty", "check", *extra])


def run_compile_once(extra: list[str]) -> int:
    """Type-check only once per process to avoid duplicate output."""
    global _COMPILE_RAN
    if _COMPILE_RAN:
        return 0
    code = run_compile(extra)
    if code == 0:
        _COMPILE_RAN = True
    return code


_VERIFY_WIDTH = 64


def _is_configured(section: str) -> bool:
    """True when ``pyproject.toml`` has the table ``[tool.<section>]``."""
    table = tomllib.loads(Path(_project_root(), "pyproject.toml").read_text()).get("tool", {})
    for key in section.split("."):
        table = table.get(key)
        if table is None:
            return False
    return True


def run_lint_imports() -> int:
    """``uv run lint-imports`` cuando el proyecto declara contratos ``[tool.importlinter]``."""
    if not _is_configured("importlinter"):
        print("  (sin contratos [tool.importlinter]; paso omitido)", file=sys.stderr)
        return 0
    return _exec(["uv", "run", "lint-imports"])


def _run_limits() -> int:
    from kibo_fwk.kibodev.limits import run_limits

    return run_limits()


def _run_duplication() -> int:
    from kibo_fwk.kibodev.duplication import run_duplication

    return run_duplication()


def _run_findings(name: str) -> int:
    from kibo_fwk.kibodev.findings import run_findings

    return run_findings(name)


@dataclass(frozen=True)
class _Step:
    name: str
    description: str
    run: Callable[[], int]
    failure: str
    success: str


_STEP_TEXTS: dict[str, tuple[str, str, str]] = {
    # nombre: (descripción, mensaje de fallo, mensaje de éxito)
    "secrets": (
        "Scan for hard-coded secrets with detect-secrets",
        "unreviewed secrets found — run `kibo secrets --audit`",
        "no secrets detected",
    ),
    "format": (
        "Auto-format source files with ruff",
        "ruff format failed",
        "all files formatted",
    ),
    "type-check": ("Static type analysis with ty", "ty check failed", "no type errors"),
    "lint-fix": (
        "Lint and apply safe fixes with ruff",
        "ruff check failed — unfixable violations remain",
        "no lint violations",
    ),
    "architecture": (
        "Layer contracts with import-linter",
        "import-linter found broken contracts",
        "layer contracts hold",
    ),
    "limits": (
        "File, function and line size limits",
        "code above the cognitive-load limits",
        "everything within limits",
    ),
    "complexity": (
        "Cyclomatic complexity with ruff C901 (baseline ratchet)",
        "new complex functions — split them or run `kibo complexity --update-baseline`",
        "no new complex functions",
    ),
    "duplication": (
        "New copy-pasted code with jscpd (baseline ratchet)",
        "new duplicated code — refactor it or run `kibo duplication --update-baseline`",
        "no new duplicated code",
    ),
    "security": (
        "Security: ruff S (bandit), Semgrep and pip-audit (baseline ratchet)",
        "new security findings — fix them or run `kibo security --update-baseline`",
        "no new security findings",
    ),
    "tests": (
        "Run the full test suite with pytest",
        "test suite failed",
        "all tests passed",
    ),
}


def _runners(extra: list[str], *, unsafe: bool) -> dict[str, Callable[[], int]]:
    lint = [
        "uv",
        "run",
        "ruff",
        "check",
        "--fix",
        *(["--unsafe-fixes"] if unsafe else []),
    ]
    return {
        "secrets": lambda: run_secrets([]),
        "format": lambda: run_format([]),
        "type-check": lambda: run_compile_once([]),
        "lint-fix": lambda: _exec([*lint, ".", *extra]),
        "architecture": run_lint_imports,
        "limits": _run_limits,
        "complexity": lambda: _run_findings("complexity"),
        "duplication": _run_duplication,
        "security": lambda: _run_findings("security"),
        "tests": lambda: _exec(["uv", "run", "pytest", "tests/"]),
    }


# Steps that do nothing until the project declares this [tool.*] table.
_STEP_SECTIONS = {
    "architecture": "importlinter",
    "complexity": "kibo.complexity",
    "duplication": "kibo.duplication",
    "security": "kibo.security",
}


def _pipeline(extra: list[str], *, unsafe: bool) -> tuple[_Step, ...]:
    runners = _runners(extra, unsafe=unsafe)
    return tuple(
        _Step(name, description, runners[name], failure, success)
        for name, (description, failure, success) in _STEP_TEXTS.items()
    )


def _print_step_header(n: int, total: int, name: str, description: str) -> None:
    label = f"[{n}/{total}]  {name}"
    fill = "─" * max(0, _VERIFY_WIDTH - len(label) - 4)
    print(f"\n  ── {label} {fill}", file=sys.stderr)
    print(f"  {description} …", file=sys.stderr, flush=True)


def _ok(label: str = "passed") -> None:
    print(f"  ✔  {label}", file=sys.stderr)


def _fail(reason: str) -> None:
    print(f"  ✖  {reason}", file=sys.stderr)


def _skipped(step: _Step) -> bool:
    """Report *step* as skipped when the project has not configured it."""
    section = _STEP_SECTIONS.get(step.name)
    if section is None or _is_configured(section):
        return False
    print(f"  –  skipped: no [tool.{section}] in pyproject.toml", file=sys.stderr)
    return True


def _summary(total: int, skipped: list[str]) -> str:
    if not skipped:
        return f"All {total} checks passed"
    return f"{total - len(skipped)} passed · {len(skipped)} skipped ({', '.join(skipped)})"


def _print_banner(steps: tuple[_Step, ...]) -> None:
    print(f"\n╔{'═' * (_VERIFY_WIDTH - 2)}╗", file=sys.stderr)
    print(
        f"║{'kibo verify  ·  quality pipeline':^{_VERIFY_WIDTH - 2}}║",
        file=sys.stderr,
    )
    print(f"╚{'═' * (_VERIFY_WIDTH - 2)}╝", file=sys.stderr)
    print("  " + " → ".join(step.name for step in steps), file=sys.stderr)
    print(f"  {'─' * _VERIFY_WIDTH}", file=sys.stderr)


def run_verify(extra: list[str], *, unsafe: bool = False) -> int:
    """Pipeline de calidad: secrets → format → type-check → lint-fix →
    architecture → limits → complexity → duplication → security → tests. Se detiene en el primer paso que falla y
    devuelve su código de salida."""
    steps = _pipeline(extra, unsafe=unsafe)
    _print_banner(steps)
    skipped: list[str] = []
    for number, step in enumerate(steps, start=1):
        _print_step_header(number, len(steps), step.name, step.description)
        if _skipped(step):
            skipped.append(step.name)
            continue
        code = step.run()
        if code != 0:
            _fail(step.failure)
            print(f"\n  {'─' * _VERIFY_WIDTH}\n", file=sys.stderr)
            return code
        _ok(step.success)
    print(f"\n  {'─' * _VERIFY_WIDTH}", file=sys.stderr)
    _ok(_summary(len(steps), skipped))
    print(f"  {'─' * _VERIFY_WIDTH}\n", file=sys.stderr)
    return 0


_CHECK_PORT = 18080
_PING_TIMEOUT_S = 15
_POLL_INTERVAL_S = 0.4

# Non-standard port env var or healthcheck path for specific servers.
_SPECIAL_CONFIG: dict[str, tuple[str, str | None]] = {
    "a2a_server_example.py": ("KIBO_A2A_PORT", "/.well-known/agent-card.json"),
    "agui_server_example.py": ("KIBO_AGUI_PORT", "/"),  # AG-UI has no /ping
    "mcp_server_example.py": ("KIBO_MCP_PORT", None),  # MCP has no HTTP healthcheck
    "mcp_server_stateful_sse_example.py": ("KIBO_MCP_PORT", "/health"),
    "mcp_server_stateless_json_example.py": ("KIBO_MCP_PORT", "/health"),
}

# Files that contain app.run() but are not directly startable without extra setup:
_SKIP_EXAMPLES: frozenset[str] = frozenset(
    {
        "guardrails_example.py",
        "mtls_example.py",
        "oauth_server_azure.py",
        "obo_server_azure.py",
        "prompts_example.py",  # a script; the server needs --server
        "remote_agent_example.py",  # one process per role, passed as an argument
    }
)


def _discover_server_examples(examples_dir: Path) -> list[tuple[str, str, str | None]]:
    """Return (filename, port_env, check_path) for every server example found."""
    targets: list[tuple[str, str, str | None]] = []
    for py_file in sorted(examples_dir.glob("*.py")):
        name = py_file.name
        if name in _SKIP_EXAMPLES:
            continue
        try:
            if "app.run(" not in py_file.read_text(encoding="utf-8", errors="ignore"):
                continue
        except OSError:
            continue
        port_env, check_path = _SPECIAL_CONFIG.get(name, ("PORT", "/ping"))
        targets.append((name, port_env, check_path))
    return targets


def _http_ok(port: int, path: str) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=2) as r:
            return r.status < 500
    except urllib.error.HTTPError as exc:
        return exc.code < 500
    except Exception:
        return False


def _wait_for_http(port: int, path: str, timeout: float = _PING_TIMEOUT_S) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _http_ok(port, path):
            return True
        time.sleep(_POLL_INTERVAL_S)
    return False


def _process_alive(proc: subprocess.Popen, seconds: float = 5.0) -> bool:
    """Return True if the process stays alive for *seconds* without crashing."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        time.sleep(0.3)
    return True


def run_check_examples(only: list[str] | None = None) -> int:
    """Start each server example, run a healthcheck, report pass/fail."""
    root = Path(_project_root()).resolve()
    examples_dir = root / "examples"

    discovered = _discover_server_examples(examples_dir)
    if only:
        config_map = {fn: (penv, path) for fn, penv, path in discovered}
        targets = [(fn, *config_map.get(fn, ("PORT", "/ping"))) for fn in only]
    else:
        targets = discovered

    results: list[tuple[str, str]] = []

    for filename, port_env, check_path in targets:
        path = examples_dir / filename
        if not path.exists():
            results.append((filename, "SKIP (file not found)"))
            continue

        env = {
            **os.environ,
            "HOST": "127.0.0.1",
            port_env: str(_CHECK_PORT),
            "OPENAI_API_KEY": os.environ.get("OPENAI_API_KEY", "sk-dummy-check-examples"),
            "RELOAD": "0",
        }

        print(f"  starting {filename} ...", flush=True)
        proc = subprocess.Popen(
            ["uv", "run", str(path)],
            cwd=str(root),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

        try:
            ok = (
                _process_alive(proc)
                if check_path is None
                else _wait_for_http(_CHECK_PORT, check_path)
            )
        except KeyboardInterrupt:
            proc.terminate()
            print("\ninterrupted", file=sys.stderr)
            return 130

        proc.terminate()
        try:
            _, stderr_bytes = proc.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            _, stderr_bytes = proc.communicate()

        if ok:
            results.append((filename, "✓"))
        else:
            stderr_text = (stderr_bytes or b"").decode(errors="replace")
            if "ModuleNotFoundError" in stderr_text or (
                "ImportError" in stderr_text and "Install with" in stderr_text
            ):
                for line in stderr_text.splitlines():
                    if "ModuleNotFoundError" in line or "No module named" in line:
                        reason = line.strip()
                        break
                else:
                    reason = "optional dependency not installed"
                results.append((filename, f"SKIP ({reason})"))
            else:
                error_lines = [
                    ln.strip()
                    for ln in stderr_text.splitlines()
                    if ln.strip() and not ln.startswith("INFO")
                ]
                reason = error_lines[0] if error_lines else "no response on /ping"
                results.append((filename, f"✗  {reason}"))

    print()
    passed = failed = skipped = 0
    for name, status in results:
        print(f"  {status}  {name}")
        if status == "✓":
            passed += 1
        elif status.startswith("SKIP"):
            skipped += 1
        else:
            failed += 1

    print(f"\n  {passed} passed · {failed} failed · {skipped} skipped")
    return 0 if failed == 0 else 1


def run_start(path: str, extra: list[str]) -> int:
    """Start a server: ``uv run <path> [extra...]``.

    *path* must point to an existing Python file. Defaults to ``main.py``
    in the current directory when called without arguments.
    """
    root = Path(_project_root()).resolve()
    candidate = Path(path)
    candidate = (root / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()

    try:
        candidate.relative_to(root)
    except ValueError:
        print(f"ERROR: path escapes project root — {candidate}", file=sys.stderr)
        return 1

    resolved = str(candidate)

    if not os.path.isfile(resolved):
        print(f"ERROR: file not found — {resolved}", file=sys.stderr)
        return 1

    return _exec(["uv", "run", resolved, *extra])


def run_debug(
    path: str,
    extra: list[str],
    *,
    listen: str = "127.0.0.1:5678",
    wait_for_client: bool = True,
) -> int:
    """Start a server under ``debugpy`` via ``uv run``."""
    root = Path(_project_root()).resolve()
    candidate = Path(path)
    candidate = (root / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()

    try:
        candidate.relative_to(root)
    except ValueError:
        print(f"ERROR: path escapes project root — {candidate}", file=sys.stderr)
        return 1

    resolved = str(candidate)

    if not os.path.isfile(resolved):
        print(f"ERROR: file not found — {resolved}", file=sys.stderr)
        return 1

    args = [
        "uv",
        "run",
        "--with",
        "debugpy",
        "python",
        "-m",
        "debugpy",
        "--listen",
        listen,
    ]
    if wait_for_client:
        args.append("--wait-for-client")
    args.extend([resolved, *extra])
    return _exec(args)
