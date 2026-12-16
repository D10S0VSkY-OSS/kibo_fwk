# Contribuir a kibo_fwk

Este documento resume cómo se trabaja en el repositorio: ramas, commits, la
tubería de calidad y cómo se versiona y publica. El detalle de releases está en
[docs/es/releases.md](docs/es/releases.md).

## Flujo trunk-based

- `main` es la única rama de larga vida y siempre es publicable.
- Cada cambio nace en una rama corta (`feat/http-upload-limits`,
  `fix/mcp-lifespan`) y llega a `main` por pull request.
- Los PR se integran con **squash merge**. El título del PR es el mensaje del
  commit resultante, así que debe seguir el formato de conventional commits
  (CI lo comprueba).
- No hay ramas `develop` ni `release/*`: las versiones se etiquetan en `main`.

## Conventional commits

Formato: `tipo(scope): descripción en imperativo`.

| Tipo | Cuándo | Efecto en la versión |
|---|---|---|
| `feat` | funcionalidad nueva | minor |
| `fix` | corrección de un defecto | patch |
| `perf` | mejora de rendimiento | patch |
| `revert` | deshacer un commit | patch |
| `docs` | solo documentación | ninguno |
| `refactor`, `test`, `chore`, `ci`, `build` | sin cambio de comportamiento | ninguno |

Un pie `BREAKING CHANGE:` (o `!` tras el tipo) sube la versión mayor.

Scopes admitidos: `http`, `security`, `mcp`, `a2a`, `settings`, `cli`,
`verify`, `ci`, `deps`, `release`, `docs`, `repo`.

Reglas del mensaje:

- Imperativo y en presente: `añade`, `corrige`, `elimina` (o su equivalente en
  inglés si el equipo lo prefiere, pero uniforme dentro del repositorio).
- Describe **qué** cambia y, si no es obvio, **por qué**; no cómo.

Ejemplos válidos:

```
feat(security): añade require_kinds para acotar principales por endpoint
fix(mcp): fusiona el lifespan del session-manager al hacer attach_mcp
docs(cli): documenta kibo ratchet y los contratos de import-linter
chore(deps): fija fastmcp 3.2.0
```

## Antes de cada commit: `kibo verify`

```bash
uv sync --group dev
uv run kibo verify
```

La tubería se detiene en el primero que falla:
`secrets → format → type-check → lint-fix → architecture → limits → complexity → duplication → security → tests`.
Los dos primeros y `lint-fix` modifican ficheros (formateo, arreglos seguros de
ruff, actualización de `.secrets.baseline`); revisa el diff que dejan antes de
hacer commit. Si aparece un secreto sin revisar, `uv run kibo secrets --audit`.

Las herramientas se ejecutan siempre con `uv run` (nunca `uvx`) para que la
versión que corre en tu máquina sea la misma que fija el lock y la que corre
en CI.

## Estándares de código

Los comprueba en parte `kibo verify` (paso `limits` y `architecture`); el resto
se revisa en el PR.

- **Ficheros de 100-200 líneas**; más de 300 es un olor y el paso `limits`
  lo rechaza salvo que esté en la lista de deuda de `[tool.kibo.limits]`, que
  solo puede decrecer.
- **Funciones de 50 líneas como máximo**, líneas de 100 caracteres como máximo.
- **Sin `if/else` anidados** ni bucles anidados: extrae funciones, usa tablas
  de despacho o polimorfismo.
- **Configuración con pydantic-settings**: nada de `os.environ` suelto; cada
  variable tiene alias explícito y valor por defecto.
- **DTO en `application`**: los schemas de la API viven en la capa de
  aplicación, nunca en routers ni mezclados con modelos ORM.
- **Todo endpoint detrás de `Security()`**: `Security(current_principal,
  scopes=[...])` y la superficie pública declarada como lista cerrada y
  verificada con `assert_public_surface` en un test.
- **Fail-closed**: sin credencial no hay router (401); si la infraestructura
  de seguridad falla (autorizador caído, clave interna sin configurar) la respuesta
  es 503, nunca un permiso concedido por defecto.
- **Contratos de arquitectura** en `[tool.importlinter]`: las capacidades de
  servicio (`settings`, `security`, `http.service`, `oauth`) no importan
  protocolos de agentes ni la CLI.
- Nombres que dicen lo que hacen; nada de abreviaturas crípticas.
- Cobertura: el umbral `--cov-fail-under` de `pyproject.toml` solo puede subir
  (`kibo ratchet` lo comprueba contra `origin/main`).

## Pull requests

1. Rama corta desde `main`, commits pequeños y coherentes.
2. `uv run kibo verify` en verde en local.
3. Abre el PR con título en formato conventional commit y una descripción que
   explique el cambio y cómo probarlo.
4. `scripts/ci.sh` en verde en local (formato, lint, tipos, contratos, límites,
   seguridad, tests y gitleaks).
5. Revisión por otra persona; squash merge.

## Versionado y publicación

Semver. `scripts/release.sh` decide la versión por los commits (`feat:`, `fix:`, `!`),
escribe `CHANGELOG.md`, comprueba y sube la etiqueta; GitHub la publica en PyPI. Detalle en [docs/es/releases.md](docs/es/releases.md).

## Documentación

`docs/` es el sitio que publica GitHub Pages: inglés en la raíz y `es`, `fr`, `de` y
`pt` en sus carpetas, con los mismos nombres de fichero. Si cambias un capítulo,
cámbialo en los cinco idiomas. Para verlo como quedará:

```bash
docker run --rm -v "$PWD:/github/workspace" -e GITHUB_WORKSPACE=/github/workspace \
  -e GITHUB_REPOSITORY=D10S0VSkY-OSS/kibo_fwk \
  -e INPUT_SOURCE=docs -e INPUT_DESTINATION=_site \
  ghcr.io/actions/jekyll-build-pages:v1.0.13
python3 -m http.server -d _site 4000   # http://localhost:4000/
```
