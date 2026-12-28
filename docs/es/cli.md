# CLI de desarrollo `kibo`

`kibo` (paquete `kibo_fwk.kibodev`) centraliza las tareas de calidad de
cualquier proyecto que dependa del framework: tests, formato, tipos, secretos,
la tubería `verify`, el ratchet de cobertura, arranque y depuración. Todas las
herramientas se ejecutan con `uv run`, nunca con `uvx`: la versión que corre en
tu máquina es la que fija el lock y la misma que corre en CI.

## Instalación

El comando llega con el paquete. En el `pyproject.toml` del consumidor basta
con tener `kibo-fwk` como dependencia (o en el grupo `dev`) y las
herramientas subyacentes en el grupo `dev`:

```toml
[dependency-groups]
dev = ["pytest", "pytest-asyncio", "pytest-cov", "ruff", "ty", "import-linter", "detect-secrets"]
```

```bash
uv sync --group dev
uv run kibo --help
```

`kibo` busca el `pyproject.toml` subiendo desde el directorio actual y usa esa
carpeta como raíz del proyecto, así que funciona desde cualquier subdirectorio.

## Resumen de subcomandos

| Comando | Qué hace | Ejecuta |
|---|---|---|
| `kibo test` | Tests | `uv run pytest tests/` |
| `kibo format` | Formatea | `uv run ruff format .` |
| `kibo secrets [--audit]` | Detecta secretos | `uv run detect-secrets scan` (+ `audit`) |
| `kibo verify [--unsafe-fixes]` | Tubería de calidad de 10 pasos | todos los anteriores y más |
| `kibo compile` | Comprueba tipos | `uv run ty check` |
| `kibo start [path]` | Arranca un servidor | `uv run <path>` (`main.py` por defecto) |
| `kibo debug [path] [--listen] [--no-wait]` | Arranca bajo debugpy | `uv run --with debugpy python -m debugpy ...` |
| `kibo duplication [--update-baseline]` | Falla con código copiado nuevo | `bunx jscpd@5.4.3` |
| `kibo complexity [--update-baseline]` | Falla con funciones complejas nuevas | `uv run ruff check --select C901` |
| `kibo limits` | Falla si un fichero, función o línea supera `[tool.kibo.limits]` | — |
| `kibo security [--update-baseline]` | Falla con hallazgos de seguridad nuevos | ruff `S`, `uvx semgrep@1.186.0`, `uvx pip-audit@2.10.1` |
| `kibo ratchet [--base ref]` | El umbral de cobertura no puede bajar | `git show <ref>:pyproject.toml` |
| `kibo check-examples [nombres...]` | Arranca cada ejemplo y comprueba `/ping` | `uv run examples/<fichero>` |

Los argumentos extra tras el subcomando se reenvían a la herramienta
subyacente: `kibo test --tb=short` pasa `--tb=short` a pytest.

## Casos de uso

### `kibo test`

```bash
uv run kibo test                     # toda la carpeta tests/
uv run kibo test tests/unit          # un objetivo sustituye al valor por defecto
uv run kibo test -k test_invoke -v   # filtros y flags van a pytest
uv run kibo test -x --no-header -q
```

Un argumento que sea una ruta o un node id existente (`tests/unit`,
`tests/unit/test_x.py::test_y`) se toma como objetivo y **sustituye** a
`tests/`; el resto se trata como flags. Los flags de cobertura salen de
`[tool.pytest.ini_options].addopts`.

### `kibo format` y `kibo compile`

```bash
uv run kibo format             # in-place
uv run kibo format --check     # exit 1 si hay cambios pendientes
uv run kibo format --diff
uv run kibo compile            # ty check; excluye lo que diga [tool.ty.src].exclude
uv run kibo compile --warn-on error
```

### `kibo secrets`

Detecta secretos incrustados con detect-secrets. El fichero
`.secrets.baseline` se excluye siempre del escaneo y se normaliza a rutas
relativas para que no cambie entre máquinas.

Analiza todos los ficheros del proyecto que git no ignora, estén o no en un commit,
también cuando el proyecto es una subcarpeta del repositorio. Sin repositorio git lo
analiza todo salvo entornos virtuales, `node_modules` y cachés.

```bash
uv run kibo secrets            # no interactivo, apto para CI
uv run kibo secrets --audit    # abre la revisión interactiva si hay pendientes
```

Flujo interno:

1. Si no existe `.secrets.baseline`, lo crea y sigue en la misma ejecución.
2. Re-escanea contra el baseline (`--baseline`), que se actualiza en local.
3. Busca entradas con `is_secret: null`. Sin `--audit`: lista ubicaciones y
   sale con 1. Con `--audit`: lanza `detect-secrets audit` (`y` secreto real,
   `n` falso positivo, `q` salir) y vuelve a comprobar.

Excepción inline para falsos positivos:

```python
API_URL = "https://example.com"  # pragma: allowlist secret
```

### `kibo verify`

La tubería completa, la misma en local y en CI. Se detiene en el primer paso
que falla y devuelve su código de salida.

```bash
uv run kibo verify                  # 10 pasos
uv run kibo verify --unsafe-fixes   # ruff check --fix --unsafe-fixes
```

| Paso | Nombre | Comando | Falla si |
|---|---|---|---|
| 1 | `secrets` | `kibo secrets` | hay secretos sin revisar |
| 2 | `format` | `uv run ruff format .` | ruff no puede formatear |
| 3 | `type-check` | `uv run ty check` | hay errores de tipos |
| 4 | `lint-fix` | `uv run ruff check --fix .` | quedan violaciones no corregibles |
| 5 | `architecture` | `uv run lint-imports` | un contrato de `[tool.importlinter]` se rompe (se omite si no hay contratos) |
| 6 | `limits` | `kibo_fwk.kibodev.limits` | un fichero, función o línea supera `[tool.kibo.limits]` |
| 7 | `complexity` | `kibo complexity` | una función supera la complejidad máxima y no está en la línea base (se omite sin `[tool.kibo.complexity]`) |
| 8 | `duplication` | `kibo duplication` | aparece un clon que no está en `.jscpd-baseline.json` (se omite sin `[tool.kibo.duplication]`) |
| 9 | `security` | `kibo security` | aparece un hallazgo de seguridad que no está en la línea base (se omite sin `[tool.kibo.security]`) |
| 10 | `tests` | `uv run pytest tests/` | falla un test o la cobertura baja de `--cov-fail-under` |

Un paso sin su sección `[tool.*]` no se ejecuta ni cuenta como superado: el resumen
dice `6 passed · 4 skipped (…)` y el código de salida sigue siendo 0.

Los pasos 1, 2 y 4 modifican ficheros (baseline, formato, arreglos seguros);
revisa el diff antes del commit.

### `kibo duplication`

Detecta código copiado con [jscpd](https://github.com/kucherenko/jscpd) 5.4.3
(versión fijada, ejecutado con `bunx`: requiere `bun` en el PATH). Funciona
como trinquete: la duplicación heredada queda en `.jscpd-baseline.json` (solo
huellas, sin código) y el paso falla únicamente con clones nuevos, que lista
con fichero y líneas.

```bash
uv run kibo duplication                    # comprueba contra la línea base
uv run kibo duplication --update-baseline  # acepta la duplicación actual
```

Regenerar la línea base es la forma explícita de aceptar una duplicación: el
cambio de `.jscpd-baseline.json` queda en el diff del PR. Quitar duplicación
nunca falla.

```toml
[tool.kibo.duplication]
paths = ["src"]                       # qué se mide (por defecto el proyecto)
ignore = ["**/generated/**"]          # globs extra que no se miden
min_tokens = 70                       # tamaño mínimo de un clon
baseline = ".jscpd-baseline.json"     # por defecto
```

`.venv`, `node_modules`, `__pycache__` y las migraciones nunca se miden. Sin la
sección, el paso se omite.

### `kibo security` y `kibo complexity`

Mismo trinquete que `duplication`, sobre hallazgos en vez de clones:

- **`security`** junta tres fuentes: las reglas `S` de ruff (bandit:
  `subprocess` con shell, `pickle`, SQL por concatenación, hashes débiles,
  secretos en claro…), [Semgrep](https://semgrep.dev) 1.186.0 con las reglas
  indicadas (por defecto `p/python`; ejecutado con `uvx`, sin métricas) y
  [pip-audit](https://github.com/pypa/pip-audit) 2.10.1 sobre las
  dependencias por defecto de `uv.lock` (CVE y avisos de PyPI/OSV).
- **`complexity`** aplica la regla C901 de ruff (complejidad ciclomática de
  McCabe) con el máximo configurado.

Cada hallazgo se guarda como huella sin número de línea (herramienta, regla,
fichero y hash del texto de la línea): mover código no lo vuelve nuevo,
cambiar la línea afectada sí. Una vulnerabilidad de dependencia se identifica
por su ID y el paquete, así que subir la versión no la vuelve nueva.

```bash
uv run kibo security                       # comprueba contra la línea base
uv run kibo security --update-baseline     # acepta los hallazgos actuales
uv run kibo complexity --update-baseline
```

```toml
[tool.kibo.security]
paths = ["src"]                           # qué se analiza
semgrep = ["p/python"]                    # reglas de Semgrep; [] lo omite
audit_dependencies = true                 # pip-audit sobre uv.lock
baseline = ".kibo-security-baseline.json" # por defecto

[tool.kibo.complexity]
paths = ["src"]
max = 10                                  # complejidad ciclomática máxima
baseline = ".kibo-complexity-baseline.json"
```

Semgrep descarga sus reglas del registro, así que el paso `security` necesita
red. Las líneas base solo contienen huellas y detect-secrets no las escanea.

### `kibo ratchet`

El umbral `--cov-fail-under` de `addopts` solo puede subir. Compara el
`pyproject.toml` de trabajo con el de la referencia (`origin/main` por
defecto):

```bash
uv run kibo ratchet
uv run kibo ratchet --base origin/develop
```

- Sin umbral en la base: pasa avisando (`nada que proteger`).
- Umbral menor o eliminado: falla (`el umbral solo puede subir`).
- Igual o mayor: pasa. El framework está hoy en 63 % y sube con cada PR que
  añade cobertura.

### `kibo start` y `kibo debug`

```bash
uv run kibo start                                  # ./main.py
uv run kibo start src/server.py --host 0.0.0.0 --port 9000
uv run kibo start examples/rest_server_example.py

uv run kibo debug                                  # espera attach en 127.0.0.1:5678
uv run kibo debug src/server.py --listen 0.0.0.0:9000
uv run kibo debug --no-wait                        # arranca sin esperar al depurador
```

La ruta debe existir y estar dentro de la raíz del proyecto (se rechaza
cualquier ruta que escape de ella). Los argumentos extra van al script.

Configuración de VS Code para el attach:

```json
{ "name": "kibo debug", "type": "debugpy", "request": "attach",
  "connect": { "host": "127.0.0.1", "port": 5678 } }
```

### `kibo check-examples`

Descubre en `examples/` los ficheros con `app.run(`, arranca cada uno en el
puerto 18080 con `OPENAI_API_KEY` de relleno, espera hasta 15 s a que
responda `/ping` (o el `/.well-known/agent-card.json` del A2A, o simplemente que el
proceso siga vivo 5 s en MCP) y reporta:

```bash
uv run kibo check-examples                                   # todos
uv run kibo check-examples rest_server_example.py mcp_server_example.py
```

```
  ✓  rest_server_example.py
  SKIP (No module named 'nemoguardrails')  guardrails_example.py
  ✗  no response on /ping  stream_server_example.py

  12 passed · 1 failed · 3 skipped
```

Un `ModuleNotFoundError` cuenta como `SKIP`, no como fallo.

## `[tool.kibo.limits]`: carga cognitiva y deuda con ratchet

```toml
[tool.kibo.limits]
paths = ["src", "tests"]              # qué se mide (por defecto todo el proyecto)
exclude = ["**/migrations/**"]        # globs que no se miden (además de .venv, node_modules, alembic…)
max_file_lines = 300
max_function_lines = 50
max_line_length = 100
debt = [                              # legado por encima del límite, con fecha
    { path = "src/legacy/big.py", since = "2026-09-12" },
]
```

- Un fichero fuera de la lista que supere un límite falla el paso `limits`.
- La lista `debt` **solo puede decrecer**: si un fichero de la deuda vuelve a
  cumplir, el paso falla hasta que lo retires (`ya cumple los límites;
  retíralo de la deuda`); si un fichero de la deuda ya no existe, también.
- Ningún fichero nuevo puede entrar en la deuda por la puerta de atrás: el
  revisor del PR lo verá en el diff de `pyproject.toml`.

Los límites por defecto: ficheros de 100-200 líneas
(300 es el máximo duro), funciones de 50 líneas y líneas de 100 caracteres.

## Contratos de arquitectura (`[tool.importlinter]`)

El paso `architecture` ejecuta `lint-imports` si el `pyproject.toml` declara
contratos. Los del propio framework sirven de plantilla:

```toml
[tool.importlinter]
root_package = "kibo_fwk"

[[tool.importlinter.contracts]]
name = "Las capacidades de servicio no dependen de los protocolos de agentes ni del CLI"
type = "forbidden"
source_modules = ["kibo_fwk.settings", "kibo_fwk.security", "kibo_fwk.http.service",
                  "kibo_fwk.oauth"]
forbidden_modules = ["kibo_fwk.a2a", "kibo_fwk.mcp", "kibo_fwk.agui", "kibo_fwk.remote",
                     "kibo_fwk.eval", "kibo_fwk.guardrails", "kibo_fwk.memory",
                     "kibo_fwk.cache", "kibo_fwk.prompts", "kibo_fwk.instructor",
                     "kibo_fwk.observability", "kibo_fwk.kibodev"]

[[tool.importlinter.contracts]]
name = "El CLI de desarrollo no importa el framework en tiempo de ejecución"
type = "forbidden"
source_modules = ["kibo_fwk.kibodev"]
forbidden_modules = ["kibo_fwk.http", "kibo_fwk.security", "kibo_fwk.oauth",
                     "kibo_fwk.a2a", "kibo_fwk.mcp", "kibo_fwk.agui"]
```

Cada carpeta que nombre un contrato necesita su `__init__.py`; sin él,
`lint-imports` responde `Module '...' does not exist`.

En un producto con bounded contexts, un contrato `layers` por contexto
(`infrastructure` → `application` → `domain`) y uno `forbidden` entre
contextos mantienen la arquitectura que grita el negocio.

### Capas: el dominio no importa nada de fuera

Un contrato `layers` comprueba que las dependencias de cada contexto apuntan
hacia dentro. El orden de la lista es la regla: va de la capa más externa a la
más interna, y cada capa solo puede importar las que tiene después. Así,
`infrastructure` puede importar `application` y `domain`, `application` solo
`domain`, y `domain` ninguna de las dos.

```toml
[tool.importlinter]
root_package = "myapp"
include_external_packages = true     # necesario para prohibir paquetes de terceros

[[tool.importlinter.contracts]]
name = "Layers point inward"
type = "layers"
layers = ["infrastructure", "application", "domain"]   # la más externa primero
containers = ["myapp.billing", "myapp.identity"]       # un contexto cada uno

[[tool.importlinter.contracts]]
name = "The domain knows no framework"
type = "forbidden"
source_modules = ["myapp.billing.domain", "myapp.identity.domain"]
forbidden_modules = ["fastapi", "sqlalchemy", "httpx"]
```

El segundo contrato cubre lo que el primero no ve: un paquete de terceros no es
una capa, así que `forbidden` mantiene fuera del dominio los frameworks web,
los ORM y los clientes HTTP. Cada contexto nuevo se añade a `containers` y a
`source_modules`; un contexto que no está en la lista no se comprueba.

Para confirmar que el contrato protege un contexto, rómpelo a propósito:
importa `infrastructure` desde un fichero de `domain` y ejecuta
`uv run lint-imports` (o `uv run kibo verify`). Debe fallar así; si pasa, el
contrato no está mirando ese contexto.

```text
myapp.billing.domain is not allowed to import myapp.billing.infrastructure:
- myapp.billing.domain.invoice -> myapp.billing.infrastructure.routes (l.2)
Contracts: 1 kept, 1 broken.
```

## Flujo recomendado

```bash
uv run kibo verify              # antes de cada commit
uv run kibo secrets --audit     # si el paso 1 encontró algo
uv run kibo ratchet             # antes de abrir el PR
uv run kibo start src/app.py    # levantar el servicio
```

## Qué puede fallar

- **`command not found — uv`**: `uv` no está en el PATH del entorno de CI.
- **`lint-imports` no encuentra `root_package`**: el paquete no está
  instalado en el entorno (`uv sync`), o el nombre no coincide.
- **`type-check` se ejecuta dos veces**: no; `verify` lo cachea por proceso
  (`run_compile_once`).
- **`limits` falla en un fichero generado**: añádelo a `exclude`, no a
  `debt`.
- **`duplication` falla con `bunx no encontrado`**: instala bun
  (https://bun.sh) en el entorno; en CI, `oven-sh/setup-bun`.
- **`duplication` falla por `falta la línea base`**: ejecuta
  `uv run kibo duplication --update-baseline` y commitea el fichero.
- **`security` o `complexity` falla por `falta …-baseline.json`**: ejecuta
  `uv run kibo security --update-baseline` (o `complexity`) y commitea el fichero.
- **`ratchet` falla en CI aunque no tocaste el umbral**: el checkout no trae
  `origin/main`; usa `fetch-depth: 0` o `git fetch origin main`.

## `kibo docs`: la documentación en local

Sirve la carpeta `docs/` (portada de marca, capítulos y diagramas) con
`python -m http.server`, solo en `127.0.0.1`, sin dependencias ni build:

```bash
uv run kibo docs                 # http://127.0.0.1:8080/index.html
uv run kibo docs --port 9000 --open   # otro puerto y abre el navegador
```

En este repositorio `docs/` es un sitio de Jekyll: para verlo maquetado usa la vista
previa de [CONTRIBUTING.md](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/CONTRIBUTING.md).

`Ctrl+C` lo para. Si no existe `docs/index.html`, el comando falla con código 1.
