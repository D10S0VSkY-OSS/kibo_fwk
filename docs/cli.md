# The `kibo` development CLI

`kibo` (package `kibo_fwk.kibodev`) centralizes the quality tasks of any
project that depends on the framework: tests, formatting, types, secrets, the
`verify` pipeline, the coverage ratchet, startup and debugging. All the tools
run through `uv run`, never `uvx`: the version that runs on your machine is the
one pinned by the lock file and the same one that runs in CI.

## Installation

The command comes with the package. In the consumer's `pyproject.toml` it is
enough to have `kibo-fwk` as a dependency (or in the `dev` group) and the
underlying tools in the `dev` group:

```toml
[dependency-groups]
dev = ["pytest", "pytest-asyncio", "pytest-cov", "ruff", "ty", "import-linter", "detect-secrets"]
```

```bash
uv sync --group dev
uv run kibo --help
```

`kibo` finds `pyproject.toml` by walking up from the current directory and uses
that folder as the project root, so it works from any subdirectory.

## Subcommand summary

| Command | What it does | Runs |
|---|---|---|
| `kibo test` | Tests | `uv run pytest tests/` |
| `kibo format` | Formats | `uv run ruff format .` |
| `kibo secrets [--audit]` | Detects secrets | `uv run detect-secrets scan` (+ `audit`) |
| `kibo verify [--unsafe-fixes]` | 10-step quality pipeline | all of the above and more |
| `kibo compile` | Checks types | `uv run ty check` |
| `kibo start [path]` | Starts a server | `uv run <path>` (`main.py` by default) |
| `kibo debug [path] [--listen] [--no-wait]` | Starts under debugpy | `uv run --with debugpy python -m debugpy ...` |
| `kibo duplication [--update-baseline]` | Fails on new copied code | `bunx jscpd@5.4.3` |
| `kibo complexity [--update-baseline]` | Fails on new complex functions | `uv run ruff check --select C901` |
| `kibo limits` | Fails if a file, function or line exceeds `[tool.kibo.limits]` | — |
| `kibo security [--update-baseline]` | Fails on new security findings | ruff `S`, `uvx semgrep@1.186.0`, `uvx pip-audit@2.10.1` |
| `kibo ratchet [--base ref]` | The coverage threshold cannot go down | `git show <ref>:pyproject.toml` |
| `kibo check-examples [nombres...]` | Starts each example and checks `/ping` | `uv run examples/<fichero>` |

Extra arguments after the subcommand are forwarded to the underlying tool:
`kibo test --tb=short` passes `--tb=short` to pytest.

## Use cases

### `kibo test`

```bash
uv run kibo test                     # the whole tests/ folder
uv run kibo test tests/unit          # a target replaces the default
uv run kibo test -k test_invoke -v   # filters and flags go to pytest
uv run kibo test -x --no-header -q
```

An argument that is an existing path or node id (`tests/unit`,
`tests/unit/test_x.py::test_y`) is taken as the target and **replaces**
`tests/`; the rest are treated as flags. Coverage flags come from
`[tool.pytest.ini_options].addopts`.

### `kibo format` and `kibo compile`

```bash
uv run kibo format             # in-place
uv run kibo format --check     # exit 1 if there are pending changes
uv run kibo format --diff
uv run kibo compile            # ty check; excludes whatever [tool.ty.src].exclude says
uv run kibo compile --warn-on error
```

### `kibo secrets`

Detects embedded secrets with detect-secrets. The `.secrets.baseline` file is
always excluded from the scan and normalized to relative paths so that it does
not change between machines.

It scans every file of the project that git does not ignore, committed or not, also
when the project is a subfolder of the repository. Without a git repository it scans
everything except virtual environments, `node_modules` and caches.

```bash
uv run kibo secrets            # non-interactive, suitable for CI
uv run kibo secrets --audit    # opens the interactive review if anything is pending
```

Internal flow:

1. If `.secrets.baseline` does not exist, it creates it and carries on in the
   same run.
2. It re-scans against the baseline (`--baseline`), which is updated locally.
3. It looks for entries with `is_secret: null`. Without `--audit`: it lists the
   locations and exits with 1. With `--audit`: it launches `detect-secrets audit`
   (`y` real secret, `n` false positive, `q` quit) and checks again.

Inline exception for false positives:

```python
API_URL = "https://example.com"  # pragma: allowlist secret
```

### `kibo verify`

The full pipeline, the same locally and in CI. It stops at the first step that
fails and returns its exit code.

```bash
uv run kibo verify                  # 10 steps
uv run kibo verify --unsafe-fixes   # ruff check --fix --unsafe-fixes
```

| Step | Name | Command | Fails if |
|---|---|---|---|
| 1 | `secrets` | `kibo secrets` | there are unreviewed secrets |
| 2 | `format` | `uv run ruff format .` | ruff cannot format |
| 3 | `type-check` | `uv run ty check` | there are type errors |
| 4 | `lint-fix` | `uv run ruff check --fix .` | uncorrectable violations remain |
| 5 | `architecture` | `uv run lint-imports` | a `[tool.importlinter]` contract is broken (skipped if there are no contracts) |
| 6 | `limits` | `kibo_fwk.kibodev.limits` | a file, function or line exceeds `[tool.kibo.limits]` |
| 7 | `complexity` | `kibo complexity` | a function exceeds the maximum complexity and is not in the baseline (skipped without `[tool.kibo.complexity]`) |
| 8 | `duplication` | `kibo duplication` | a clone appears that is not in `.jscpd-baseline.json` (skipped without `[tool.kibo.duplication]`) |
| 9 | `security` | `kibo security` | a security finding appears that is not in the baseline (skipped without `[tool.kibo.security]`) |
| 10 | `tests` | `uv run pytest tests/` | a test fails or coverage drops below `--cov-fail-under` |

A step without its `[tool.*]` section does not run and is not counted as passed: the
summary reads `6 passed · 4 skipped (…)` and the exit code is still 0.

Steps 1, 2 and 4 modify files (baseline, formatting, safe fixes); review the
diff before committing.

### `kibo duplication`

Detects copied code with [jscpd](https://github.com/kucherenko/jscpd) 5.4.3
(pinned version, run with `bunx`: it requires `bun` on the PATH). It works as a
ratchet: inherited duplication stays in `.jscpd-baseline.json` (fingerprints
only, no code) and the step fails only on new clones, which it lists with file
and lines.

```bash
uv run kibo duplication                    # checks against the baseline
uv run kibo duplication --update-baseline  # accepts the current duplication
```

Regenerating the baseline is the explicit way to accept duplication: the
change to `.jscpd-baseline.json` shows up in the PR diff. Removing duplication
never fails.

```toml
[tool.kibo.duplication]
paths = ["src"]                       # what is measured (the whole project by default)
ignore = ["**/generated/**"]          # extra globs that are not measured
min_tokens = 70                       # minimum size of a clone
baseline = ".jscpd-baseline.json"     # default
```

`.venv`, `node_modules`, `__pycache__` and migrations are never measured.
Without the section, the step is skipped.

### `kibo security` and `kibo complexity`

The same ratchet as `duplication`, over findings instead of clones:

- **`security`** combines three sources: ruff's `S` rules (bandit:
  `subprocess` with shell, `pickle`, SQL built by concatenation, weak hashes,
  plaintext secrets…), [Semgrep](https://semgrep.dev) 1.186.0 with the rules
  you specify (`p/python` by default; run with `uvx`, no metrics) and
  [pip-audit](https://github.com/pypa/pip-audit) 2.10.1 over the default
  dependencies in `uv.lock` (CVEs and PyPI/OSV advisories).
- **`complexity`** applies ruff's C901 rule (McCabe cyclomatic complexity) with
  the configured maximum.

Each finding is stored as a fingerprint without a line number (tool, rule, file
and a hash of the line's text): moving code does not make it new, changing the
affected line does. A dependency vulnerability is identified by its ID and the
package, so bumping the version does not make it new.

```bash
uv run kibo security                       # checks against the baseline
uv run kibo security --update-baseline     # accepts the current findings
uv run kibo complexity --update-baseline
```

```toml
[tool.kibo.security]
paths = ["src"]                           # what is analyzed
semgrep = ["p/python"]                    # Semgrep rules; [] skips it
audit_dependencies = true                 # pip-audit over uv.lock
baseline = ".kibo-security-baseline.json" # default

[tool.kibo.complexity]
paths = ["src"]
max = 10                                  # maximum cyclomatic complexity
baseline = ".kibo-complexity-baseline.json"
```

Semgrep downloads its rules from the registry, so the `security` step needs
network access. The baselines contain only fingerprints and detect-secrets does
not scan them.

### `kibo ratchet`

The `--cov-fail-under` threshold in `addopts` can only go up. It compares the
working `pyproject.toml` with the one at the reference (`origin/main` by
default):

```bash
uv run kibo ratchet
uv run kibo ratchet --base origin/develop
```

- No threshold in the base: it passes with a notice (`nada que proteger`).
- Lower or removed threshold: it fails (`el umbral solo puede subir`).
- Equal or higher: it passes. The framework is currently at 63 % and rises with
  every PR that adds coverage.

### `kibo start` and `kibo debug`

```bash
uv run kibo start                                  # ./main.py
uv run kibo start src/server.py --host 0.0.0.0 --port 9000
uv run kibo start examples/rest_server_example.py

uv run kibo debug                                  # waits for attach on 127.0.0.1:5678
uv run kibo debug src/server.py --listen 0.0.0.0:9000
uv run kibo debug --no-wait                        # starts without waiting for the debugger
```

The path must exist and be inside the project root (any path that escapes it
is rejected). Extra arguments go to the script.

VS Code configuration for attaching:

```json
{ "name": "kibo debug", "type": "debugpy", "request": "attach",
  "connect": { "host": "127.0.0.1", "port": 5678 } }
```

### `kibo check-examples`

It discovers the files in `examples/` that contain `app.run(`, starts each one
on port 18080 with a placeholder `OPENAI_API_KEY`, waits up to 15 s for `/ping`
to respond (or `/.well-known/agent-card.json` for A2A, or simply for the
process to stay alive for 5 s for MCP) and reports:

```bash
uv run kibo check-examples                                   # all of them
uv run kibo check-examples rest_server_example.py mcp_server_example.py
```

```
  ✓  rest_server_example.py
  SKIP (No module named 'nemoguardrails')  guardrails_example.py
  ✗  no response on /ping  stream_server_example.py

  12 passed · 1 failed · 3 skipped
```

A `ModuleNotFoundError` counts as `SKIP`, not as a failure.

## `[tool.kibo.limits]`: cognitive load and ratcheted debt

```toml
[tool.kibo.limits]
paths = ["src", "tests"]              # what is measured (the whole project by default)
exclude = ["**/migrations/**"]        # globs that are not measured (besides .venv, node_modules, alembic…)
max_file_lines = 300
max_function_lines = 50
max_line_length = 100
debt = [                              # legacy above the limit, with a date
    { path = "src/legacy/big.py", since = "2026-09-12" },
]
```

- A file outside the list that exceeds a limit fails the `limits` step.
- The `debt` list **can only shrink**: if a file in the debt meets the limits
  again, the step fails until you remove it (`ya cumple los límites;
  retíralo de la deuda`); if a file in the debt no longer exists, it fails too.
- No new file can slip into the debt through the back door: the PR reviewer
  will see it in the `pyproject.toml` diff.

The default limits: files of 100-200 lines (300 is the hard maximum),
functions of 50 lines and lines of 100 characters.

## Architecture contracts (`[tool.importlinter]`)

The `architecture` step runs `lint-imports` if `pyproject.toml` declares
contracts. The framework's own contracts serve as a template:

```toml
[tool.importlinter]
root_package = "kibo_fwk"

[[tool.importlinter.contracts]]
name = "Service capabilities do not depend on the agent protocols or the CLI"
type = "forbidden"
source_modules = ["kibo_fwk.settings", "kibo_fwk.security", "kibo_fwk.http.service",
                  "kibo_fwk.oauth"]
forbidden_modules = ["kibo_fwk.a2a", "kibo_fwk.mcp", "kibo_fwk.agui", "kibo_fwk.remote",
                     "kibo_fwk.eval", "kibo_fwk.guardrails", "kibo_fwk.memory",
                     "kibo_fwk.cache", "kibo_fwk.prompts", "kibo_fwk.instructor",
                     "kibo_fwk.observability", "kibo_fwk.kibodev"]

[[tool.importlinter.contracts]]
name = "The development CLI does not import the framework at runtime"
type = "forbidden"
source_modules = ["kibo_fwk.kibodev"]
forbidden_modules = ["kibo_fwk.http", "kibo_fwk.security", "kibo_fwk.oauth",
                     "kibo_fwk.a2a", "kibo_fwk.mcp", "kibo_fwk.agui"]
```

Every folder named in a contract needs its `__init__.py`; without it `lint-imports`
answers `Module '...' does not exist`.

In a product with bounded contexts, one `layers` contract per context
(`infrastructure` → `application` → `domain`) and one `forbidden` contract
between contexts keep the architecture that screams the business.

### Layers: the domain imports nothing from outside

A `layers` contract checks that the dependencies of each bounded context point
inward. The order of the list is the rule: it goes from the outermost layer to
the innermost, and each layer may import only the ones after it. So
`infrastructure` may import `application` and `domain`, `application` only
`domain`, and `domain` neither of them.

```toml
[tool.importlinter]
root_package = "myapp"
include_external_packages = true     # needed to forbid third-party packages

[[tool.importlinter.contracts]]
name = "Layers point inward"
type = "layers"
layers = ["infrastructure", "application", "domain"]   # outermost first
containers = ["myapp.billing", "myapp.identity"]       # one bounded context each

[[tool.importlinter.contracts]]
name = "The domain knows no framework"
type = "forbidden"
source_modules = ["myapp.billing.domain", "myapp.identity.domain"]
forbidden_modules = ["fastapi", "sqlalchemy", "httpx"]
```

The second contract covers what the first cannot see: a third-party package is
not a layer, so `forbidden` keeps web frameworks, ORMs and HTTP clients out of
the domain. Add every new context to `containers` and to `source_modules`; a
context that is not listed is not checked.

To confirm that the contract protects a context, break it on purpose: import
`infrastructure` from a file in `domain` and run `uv run lint-imports` (or
`uv run kibo verify`). It must fail like this; if it passes, the contract is
not looking at that context.

```text
myapp.billing.domain is not allowed to import myapp.billing.infrastructure:
- myapp.billing.domain.invoice -> myapp.billing.infrastructure.routes (l.2)
Contracts: 1 kept, 1 broken.
```

## Recommended workflow

```bash
uv run kibo verify              # before every commit
uv run kibo secrets --audit     # if step 1 found something
uv run kibo ratchet             # before opening the PR
uv run kibo start src/app.py    # bring the service up
```

## What can go wrong

- **`command not found — uv`**: `uv` is not on the PATH of the CI environment.
- **`lint-imports` does not find `root_package`**: the package is not
  installed in the environment (`uv sync`), or the name does not match.
- **`type-check` runs twice**: it does not; `verify` caches it per process
  (`run_compile_once`).
- **`limits` fails on a generated file**: add it to `exclude`, not to
  `debt`.
- **`duplication` fails with `bunx no encontrado`**: install bun
  (https://bun.sh) in the environment; in CI, `oven-sh/setup-bun`.
- **`duplication` fails with `falta la línea base`**: run
  `uv run kibo duplication --update-baseline` and commit the file.
- **`security` or `complexity` fails with `falta …-baseline.json`**: run
  `uv run kibo security --update-baseline` (or `complexity`) and commit the file.
- **`ratchet` fails in CI even though you did not touch the threshold**: the
  checkout does not include `origin/main`; use `fetch-depth: 0` or
  `git fetch origin main`.

## `kibo docs`: the documentation locally

It serves the `docs/` folder (branded landing page, chapters and diagrams) with
`python -m http.server`, on `127.0.0.1` only, with no dependencies and no build:

```bash
uv run kibo docs                 # http://127.0.0.1:8080/index.html
uv run kibo docs --port 9000 --open   # another port, and opens the browser
```

In this repository `docs/` is a Jekyll site: to see it fully rendered, use the
preview described in [CONTRIBUTING.md](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/CONTRIBUTING.md).

`Ctrl+C` stops it. If `docs/index.html` does not exist, the command fails with
exit code 1.
