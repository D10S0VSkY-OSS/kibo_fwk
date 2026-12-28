# Entwicklungs-CLI `kibo`

`kibo` (Paket `kibo_fwk.kibodev`) bündelt die Qualitätsaufgaben jedes Projekts,
das vom Framework abhängt: Tests, Formatierung, Typen, Secrets, die
`verify`-Pipeline, den Coverage-Ratchet, Start und Debugging. Alle Werkzeuge
laufen über `uv run`, nie über `uvx`: Die Version, die auf deinem Rechner
läuft, ist die vom Lock festgelegte und dieselbe, die in der CI läuft.

## Installation

Der Befehl kommt mit dem Paket. In der `pyproject.toml` des Konsumenten genügt
es, `kibo-fwk` als Abhängigkeit (oder in der Gruppe `dev`) zu haben und die
zugrunde liegenden Werkzeuge in der Gruppe `dev`:

```toml
[dependency-groups]
dev = ["pytest", "pytest-asyncio", "pytest-cov", "ruff", "ty", "import-linter", "detect-secrets"]
```

```bash
uv sync --group dev
uv run kibo --help
```

`kibo` sucht die `pyproject.toml`, indem es vom aktuellen Verzeichnis aus
aufwärts geht, und nutzt diesen Ordner als Projektwurzel; es funktioniert also
aus jedem Unterverzeichnis.

## Übersicht der Subcommands

| Befehl | Was er tut | Führt aus |
|---|---|---|
| `kibo test` | Tests | `uv run pytest tests/` |
| `kibo format` | Formatiert | `uv run ruff format .` |
| `kibo secrets [--audit]` | Erkennt Secrets | `uv run detect-secrets scan` (+ `audit`) |
| `kibo verify [--unsafe-fixes]` | Qualitäts-Pipeline mit 10 Schritten | alle vorherigen und mehr |
| `kibo compile` | Prüft Typen | `uv run ty check` |
| `kibo start [path]` | Startet einen Server | `uv run <path>` (standardmäßig `main.py`) |
| `kibo debug [path] [--listen] [--no-wait]` | Startet unter debugpy | `uv run --with debugpy python -m debugpy ...` |
| `kibo duplication [--update-baseline]` | Schlägt bei neu kopiertem Code fehl | `bunx jscpd@5.4.3` |
| `kibo complexity [--update-baseline]` | Schlägt bei neuen komplexen Funktionen fehl | `uv run ruff check --select C901` |
| `kibo limits` | Schlägt fehl, wenn eine Datei, Funktion oder Zeile `[tool.kibo.limits]` überschreitet | — |
| `kibo security [--update-baseline]` | Schlägt bei neuen Sicherheitsfunden fehl | ruff `S`, `uvx semgrep@1.186.0`, `uvx pip-audit@2.10.1` |
| `kibo ratchet [--base ref]` | Der Schwellwert der Abdeckung darf nicht sinken | `git show <ref>:pyproject.toml` |
| `kibo check-examples [Namen...]` | Startet jedes Beispiel und prüft `/ping` | `uv run examples/<Datei>` |

Zusätzliche Argumente nach dem Subcommand werden an das zugrunde liegende
Werkzeug weitergereicht: `kibo test --tb=short` übergibt `--tb=short` an pytest.

## Anwendungsfälle

### `kibo test`

```bash
uv run kibo test                     # der gesamte Ordner tests/
uv run kibo test tests/unit          # ein Ziel ersetzt den Standardwert
uv run kibo test -k test_invoke -v   # Filter und Flags gehen an pytest
uv run kibo test -x --no-header -q
```

Ein Argument, das ein vorhandener Pfad oder eine vorhandene Node-ID ist
(`tests/unit`, `tests/unit/test_x.py::test_y`), gilt als Ziel und **ersetzt**
`tests/`; der Rest wird als Flags behandelt. Die Coverage-Flags stammen aus
`[tool.pytest.ini_options].addopts`.

### `kibo format` und `kibo compile`

```bash
uv run kibo format             # in-place
uv run kibo format --check     # exit 1, wenn Änderungen ausstehen
uv run kibo format --diff
uv run kibo compile            # ty check; schließt aus, was [tool.ty.src].exclude sagt
uv run kibo compile --warn-on error
```

### `kibo secrets`

Erkennt eingebettete Secrets mit detect-secrets. Die Datei `.secrets.baseline`
wird immer vom Scan ausgeschlossen und auf relative Pfade normalisiert, damit
sie sich zwischen Rechnern nicht ändert.

Geprüft werden alle Dateien des Projekts, die git nicht ignoriert, ob committet oder
nicht, auch wenn das Projekt ein Unterordner des Repositorys ist. Ohne git-Repository
wird alles außer virtuellen Umgebungen, `node_modules` und Caches geprüft.

```bash
uv run kibo secrets            # nicht interaktiv, CI-tauglich
uv run kibo secrets --audit    # öffnet das interaktive Review, wenn etwas offen ist
```

Interner Ablauf:

1. Existiert `.secrets.baseline` nicht, wird sie angelegt und der Lauf geht
   weiter.
2. Scannt erneut gegen die Baseline (`--baseline`), die lokal aktualisiert
   wird.
3. Sucht Einträge mit `is_secret: null`. Ohne `--audit`: listet die Fundstellen
   auf und beendet sich mit 1. Mit `--audit`: startet `detect-secrets audit`
   (`y` echtes Secret, `n` False Positive, `q` beenden) und prüft erneut.

Inline-Ausnahme für False Positives:

```python
API_URL = "https://example.com"  # pragma: allowlist secret
```

### `kibo verify`

Die vollständige Pipeline, lokal und in der CI dieselbe. Sie stoppt beim ersten
fehlschlagenden Schritt und gibt dessen Exit-Code zurück.

```bash
uv run kibo verify                  # 10 Schritte
uv run kibo verify --unsafe-fixes   # ruff check --fix --unsafe-fixes
```

| Schritt | Name | Befehl | Schlägt fehl, wenn |
|---|---|---|---|
| 1 | `secrets` | `kibo secrets` | es nicht geprüfte Secrets gibt |
| 2 | `format` | `uv run ruff format .` | ruff nicht formatieren kann |
| 3 | `type-check` | `uv run ty check` | es Typfehler gibt |
| 4 | `lint-fix` | `uv run ruff check --fix .` | nicht korrigierbare Verstöße übrig bleiben |
| 5 | `architecture` | `uv run lint-imports` | ein Vertrag aus `[tool.importlinter]` gebrochen wird (entfällt, wenn es keine Verträge gibt) |
| 6 | `limits` | `kibo_fwk.kibodev.limits` | eine Datei, Funktion oder Zeile `[tool.kibo.limits]` überschreitet |
| 7 | `complexity` | `kibo complexity` | eine Funktion die maximale Komplexität überschreitet und nicht in der Baseline steht (entfällt ohne `[tool.kibo.complexity]`) |
| 8 | `duplication` | `kibo duplication` | ein Klon auftaucht, der nicht in `.jscpd-baseline.json` steht (entfällt ohne `[tool.kibo.duplication]`) |
| 9 | `security` | `kibo security` | ein Sicherheitsfund auftaucht, der nicht in der Baseline steht (entfällt ohne `[tool.kibo.security]`) |
| 10 | `tests` | `uv run pytest tests/` | ein Test fehlschlägt oder die Abdeckung unter `--cov-fail-under` fällt |

Ein Schritt ohne seinen Abschnitt `[tool.*]` läuft nicht und zählt nicht als bestanden:
Die Zusammenfassung lautet `6 passed · 4 skipped (…)`, der Exit-Code bleibt 0.

Die Schritte 1, 2 und 4 verändern Dateien (Baseline, Format, sichere Fixes);
prüfe den Diff vor dem Commit.

### `kibo duplication`

Erkennt kopierten Code mit [jscpd](https://github.com/kucherenko/jscpd) 5.4.3
(feste Version, mit `bunx` ausgeführt: erfordert `bun` im PATH). Es arbeitet
als Ratchet: Die geerbte Duplikation steht in `.jscpd-baseline.json` (nur
Fingerprints, kein Code), und der Schritt schlägt nur bei neuen Klonen fehl, die
er mit Datei und Zeilen auflistet.

```bash
uv run kibo duplication                    # prüft gegen die Baseline
uv run kibo duplication --update-baseline  # akzeptiert die aktuelle Duplikation
```

Die Baseline neu zu erzeugen ist der explizite Weg, eine Duplikation zu
akzeptieren: Die Änderung an `.jscpd-baseline.json` steht im Diff des PR.
Duplikation zu entfernen schlägt nie fehl.

```toml
[tool.kibo.duplication]
paths = ["src"]                       # was gemessen wird (standardmäßig das Projekt)
ignore = ["**/generated/**"]          # zusätzliche Globs, die nicht gemessen werden
min_tokens = 70                       # Mindestgröße eines Klons
baseline = ".jscpd-baseline.json"     # Standard
```

`.venv`, `node_modules`, `__pycache__` und die Migrationen werden nie
gemessen. Ohne den Abschnitt entfällt der Schritt.

### `kibo security` und `kibo complexity`

Derselbe Ratchet wie bei `duplication`, nur über Funde statt über Klone:

- **`security`** vereint drei Quellen: die `S`-Regeln von ruff (bandit:
  `subprocess` mit Shell, `pickle`, SQL per Konkatenation, schwache Hashes,
  Secrets im Klartext…), [Semgrep](https://semgrep.dev) 1.186.0 mit den
  angegebenen Regeln (standardmäßig `p/python`; mit `uvx` ausgeführt, ohne
  Telemetrie) und [pip-audit](https://github.com/pypa/pip-audit) 2.10.1 über die
  Standardabhängigkeiten aus `uv.lock` (CVEs und Hinweise von PyPI/OSV).
- **`complexity`** wendet die Regel C901 von ruff (zyklomatische Komplexität
  nach McCabe) mit dem konfigurierten Maximum an.

Jeder Fund wird als Fingerprint ohne Zeilennummer gespeichert (Werkzeug, Regel,
Datei und Hash des Zeilentexts): Code zu verschieben macht ihn nicht neu, die
betroffene Zeile zu ändern schon. Eine Schwachstelle in einer Abhängigkeit wird
über ihre ID und das Paket identifiziert, ein Versions-Upgrade macht sie also
nicht neu.

```bash
uv run kibo security                       # prüft gegen die Baseline
uv run kibo security --update-baseline     # akzeptiert die aktuellen Funde
uv run kibo complexity --update-baseline
```

```toml
[tool.kibo.security]
paths = ["src"]                           # was analysiert wird
semgrep = ["p/python"]                    # Semgrep-Regeln; [] lässt es aus
audit_dependencies = true                 # pip-audit über uv.lock
baseline = ".kibo-security-baseline.json" # Standard

[tool.kibo.complexity]
paths = ["src"]
max = 10                                  # maximale zyklomatische Komplexität
baseline = ".kibo-complexity-baseline.json"
```

Semgrep lädt seine Regeln aus der Registry, der Schritt `security` braucht also
Netzwerk. Die Baselines enthalten nur Fingerprints, und detect-secrets scannt
sie nicht.

### `kibo ratchet`

Der Schwellwert `--cov-fail-under` in `addopts` darf nur steigen. Es vergleicht
die `pyproject.toml` im Working Tree mit der der Referenz (standardmäßig
`origin/main`):

```bash
uv run kibo ratchet
uv run kibo ratchet --base origin/develop
```

- Kein Schwellwert in der Basis: besteht mit einem Hinweis (`nada que proteger`).
- Kleinerer oder entfernter Schwellwert: schlägt fehl (`el umbral solo puede subir`).
- Gleich oder größer: besteht. Das Framework steht heute bei 63 % und steigt mit
  jedem PR, der Abdeckung hinzufügt.

### `kibo start` und `kibo debug`

```bash
uv run kibo start                                  # ./main.py
uv run kibo start src/server.py --host 0.0.0.0 --port 9000
uv run kibo start examples/rest_server_example.py

uv run kibo debug                                  # wartet auf Attach auf 127.0.0.1:5678
uv run kibo debug src/server.py --listen 0.0.0.0:9000
uv run kibo debug --no-wait                        # startet, ohne auf den Debugger zu warten
```

Der Pfad muss existieren und innerhalb der Projektwurzel liegen (jeder Pfad, der
daraus ausbricht, wird abgelehnt). Zusätzliche Argumente gehen an das Skript.

VS-Code-Konfiguration für den Attach:

```json
{ "name": "kibo debug", "type": "debugpy", "request": "attach",
  "connect": { "host": "127.0.0.1", "port": 5678 } }
```

### `kibo check-examples`

Findet in `examples/` die Dateien mit `app.run(`, startet jede auf Port 18080
mit einem Platzhalter-`OPENAI_API_KEY`, wartet bis zu 15 s darauf, dass `/ping`
antwortet (oder die `/.well-known/agent-card.json` bei A2A, oder bei MCP
einfach, dass der Prozess 5 s lang am Leben bleibt), und berichtet:

```bash
uv run kibo check-examples                                   # alle
uv run kibo check-examples rest_server_example.py mcp_server_example.py
```

```
  ✓  rest_server_example.py
  SKIP (No module named 'nemoguardrails')  guardrails_example.py
  ✗  no response on /ping  stream_server_example.py

  12 passed · 1 failed · 3 skipped
```

Ein `ModuleNotFoundError` zählt als `SKIP`, nicht als Fehler.

## `[tool.kibo.limits]`: kognitive Last und Schulden mit Ratchet

```toml
[tool.kibo.limits]
paths = ["src", "tests"]              # was gemessen wird (standardmäßig das ganze Projekt)
exclude = ["**/migrations/**"]        # Globs, die nicht gemessen werden (zusätzlich zu .venv, node_modules, alembic…)
max_file_lines = 300
max_function_lines = 50
max_line_length = 100
debt = [                              # Altlast über dem Limit, mit Datum
    { path = "src/legacy/big.py", since = "2026-09-12" },
]
```

- Eine Datei, die nicht in der Liste steht und ein Limit überschreitet, lässt
  den Schritt `limits` fehlschlagen.
- Die Liste `debt` **darf nur schrumpfen**: Erfüllt eine Datei aus der
  Schuldenliste die Limits wieder, schlägt der Schritt fehl, bis du sie
  entfernst (`ya cumple los límites;
  retíralo de la deuda`); existiert eine Datei aus der Schuldenliste nicht mehr,
  ebenfalls.
- Keine neue Datei kann durch die Hintertür in die Schulden gelangen: Der
  Reviewer des PR sieht es im Diff von `pyproject.toml`.

Die Standardlimits: Dateien mit 100-200 Zeilen (300 ist das harte Maximum),
Funktionen mit 50 Zeilen und Zeilen mit 100 Zeichen.

## Architekturverträge (`[tool.importlinter]`)

Der Schritt `architecture` führt `lint-imports` aus, wenn die `pyproject.toml`
Verträge deklariert. Die des Frameworks selbst dienen als Vorlage:

```toml
[tool.importlinter]
root_package = "kibo_fwk"

[[tool.importlinter.contracts]]
name = "Service-Fähigkeiten hängen nicht von Agentenprotokollen oder der CLI ab"
type = "forbidden"
source_modules = ["kibo_fwk.settings", "kibo_fwk.security", "kibo_fwk.http.service",
                  "kibo_fwk.oauth"]
forbidden_modules = ["kibo_fwk.a2a", "kibo_fwk.mcp", "kibo_fwk.agui", "kibo_fwk.remote",
                     "kibo_fwk.eval", "kibo_fwk.guardrails", "kibo_fwk.memory",
                     "kibo_fwk.cache", "kibo_fwk.prompts", "kibo_fwk.instructor",
                     "kibo_fwk.observability", "kibo_fwk.kibodev"]

[[tool.importlinter.contracts]]
name = "Die Entwicklungs-CLI importiert das Framework nicht zur Laufzeit"
type = "forbidden"
source_modules = ["kibo_fwk.kibodev"]
forbidden_modules = ["kibo_fwk.http", "kibo_fwk.security", "kibo_fwk.oauth",
                     "kibo_fwk.a2a", "kibo_fwk.mcp", "kibo_fwk.agui"]
```

Jeder in einem Vertrag genannte Ordner braucht seine `__init__.py`; sonst antwortet
`lint-imports` mit `Module '...' does not exist`.

In einem Produkt mit Bounded Contexts halten ein `layers`-Vertrag pro Context
(`infrastructure` → `application` → `domain`) und ein `forbidden`-Vertrag
zwischen den Contexts die Architektur aufrecht, die das Business ausruft
(screaming architecture).

### Schichten: Die Domäne importiert nichts von außen

Ein `layers`-Vertrag prüft, dass die Abhängigkeiten jedes Kontexts nach innen
zeigen. Die Reihenfolge der Liste ist die Regel: Sie geht von der äußersten zur
innersten Schicht, und jede Schicht darf nur die nachfolgenden importieren.
`infrastructure` darf also `application` und `domain` importieren,
`application` nur `domain`, und `domain` keine von beiden.

```toml
[tool.importlinter]
root_package = "myapp"
include_external_packages = true     # nötig, um Fremdpakete zu verbieten

[[tool.importlinter.contracts]]
name = "Layers point inward"
type = "layers"
layers = ["infrastructure", "application", "domain"]   # die äußerste zuerst
containers = ["myapp.billing", "myapp.identity"]       # je ein Kontext

[[tool.importlinter.contracts]]
name = "The domain knows no framework"
type = "forbidden"
source_modules = ["myapp.billing.domain", "myapp.identity.domain"]
forbidden_modules = ["fastapi", "sqlalchemy", "httpx"]
```

Der zweite Vertrag deckt ab, was der erste nicht sieht: Ein Fremdpaket ist keine
Schicht, daher hält `forbidden` Web-Frameworks, ORMs und HTTP-Clients aus der
Domäne heraus. Trage jeden neuen Kontext in `containers` und `source_modules`
ein; ein Kontext, der nicht in der Liste steht, wird nicht geprüft.

Um zu bestätigen, dass der Vertrag einen Kontext schützt, brich ihn absichtlich:
Importiere `infrastructure` aus einer Datei in `domain` und führe
`uv run lint-imports` (oder `uv run kibo verify`) aus. Es muss so fehlschlagen;
läuft es durch, betrachtet der Vertrag diesen Kontext nicht.

```text
myapp.billing.domain is not allowed to import myapp.billing.infrastructure:
- myapp.billing.domain.invoice -> myapp.billing.infrastructure.routes (l.2)
Contracts: 1 kept, 1 broken.
```

## Empfohlener Ablauf

```bash
uv run kibo verify              # vor jedem Commit
uv run kibo secrets --audit     # wenn Schritt 1 etwas gefunden hat
uv run kibo ratchet             # bevor du den PR öffnest
uv run kibo start src/app.py    # den Service hochfahren
```

## Was schiefgehen kann

- **`command not found — uv`**: `uv` ist nicht im PATH der CI-Umgebung.
- **`lint-imports` findet `root_package` nicht**: Das Paket ist in der Umgebung
  nicht installiert (`uv sync`), oder der Name stimmt nicht überein.
- **`type-check` läuft zweimal**: nein; `verify` cacht es pro Prozess
  (`run_compile_once`).
- **`limits` schlägt bei einer generierten Datei fehl**: Füge sie zu `exclude`
  hinzu, nicht zu `debt`.
- **`duplication` schlägt mit `bunx no encontrado` fehl**: Installiere bun
  (https://bun.sh) in der Umgebung; in der CI `oven-sh/setup-bun`.
- **`duplication` schlägt mit `falta la línea base` fehl**: Führe
  `uv run kibo duplication --update-baseline` aus und committe die Datei.
- **`security` oder `complexity` schlägt mit `falta …-baseline.json` fehl**:
  Führe `uv run kibo security --update-baseline` (oder `complexity`) aus und
  committe die Datei.
- **`ratchet` schlägt in der CI fehl, obwohl du den Schwellwert nicht angefasst
  hast**: Der Checkout bringt `origin/main` nicht mit; nutze `fetch-depth: 0`
  oder `git fetch origin main`.

## `kibo docs`: die Dokumentation lokal

Liefert den Ordner `docs/` (Markenstartseite, Kapitel und Diagramme) mit
`python -m http.server` aus, nur auf `127.0.0.1`, ohne Abhängigkeiten und ohne
Build:

```bash
uv run kibo docs                 # http://127.0.0.1:8080/index.html
uv run kibo docs --port 9000 --open   # anderer Port und öffnet den Browser
```

In diesem Repository ist `docs/` eine Jekyll-Site: Um sie im fertigen Layout zu
sehen, nutze die Vorschau aus
[CONTRIBUTING.md](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/CONTRIBUTING.md).

`Ctrl+C` beendet es. Existiert `docs/index.html` nicht, schlägt der Befehl mit
Code 1 fehl.
