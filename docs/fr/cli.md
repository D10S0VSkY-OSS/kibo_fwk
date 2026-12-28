# CLI de développement `kibo`

`kibo` (paquet `kibo_fwk.kibodev`) centralise les tâches de qualité de tout
projet qui dépend du framework : tests, formatage, types, secrets, la chaîne
`verify`, le ratchet de couverture, le démarrage et le débogage. Tous les
outils s'exécutent avec `uv run`, jamais avec `uvx` : la version qui tourne sur
votre machine est celle que fixe le lock, et c'est la même qui tourne en CI.

## Installation

La commande arrive avec le paquet. Dans le `pyproject.toml` du projet
consommateur, il suffit d'avoir `kibo-fwk` en dépendance (ou dans le groupe
`dev`) et les outils sous-jacents dans le groupe `dev` :

```toml
[dependency-groups]
dev = ["pytest", "pytest-asyncio", "pytest-cov", "ruff", "ty", "import-linter", "detect-secrets"]
```

```bash
uv sync --group dev
uv run kibo --help
```

`kibo` cherche le `pyproject.toml` en remontant depuis le répertoire courant et
utilise ce dossier comme racine du projet ; la commande fonctionne donc depuis
n'importe quel sous-répertoire.

## Résumé des sous-commandes

| Commande | Ce qu'elle fait | Exécute |
|---|---|---|
| `kibo test` | Tests | `uv run pytest tests/` |
| `kibo format` | Formate | `uv run ruff format .` |
| `kibo secrets [--audit]` | Détecte les secrets | `uv run detect-secrets scan` (+ `audit`) |
| `kibo verify [--unsafe-fixes]` | Chaîne qualité en 10 étapes | toutes les précédentes et plus |
| `kibo compile` | Vérifie les types | `uv run ty check` |
| `kibo start [path]` | Démarre un serveur | `uv run <path>` (`main.py` par défaut) |
| `kibo debug [path] [--listen] [--no-wait]` | Démarre sous debugpy | `uv run --with debugpy python -m debugpy ...` |
| `kibo duplication [--update-baseline]` | Échoue sur du nouveau code copié | `bunx jscpd@5.4.3` |
| `kibo complexity [--update-baseline]` | Échoue sur de nouvelles fonctions complexes | `uv run ruff check --select C901` |
| `kibo limits` | Échoue si un fichier, une fonction ou une ligne dépasse `[tool.kibo.limits]` | — |
| `kibo security [--update-baseline]` | Échoue sur de nouveaux problèmes de sécurité | ruff `S`, `uvx semgrep@1.186.0`, `uvx pip-audit@2.10.1` |
| `kibo ratchet [--base ref]` | Le seuil de couverture ne peut pas baisser | `git show <ref>:pyproject.toml` |
| `kibo check-examples [noms...]` | Démarre chaque exemple et vérifie `/ping` | `uv run examples/<fichier>` |

Les arguments supplémentaires après la sous-commande sont transmis à l'outil
sous-jacent : `kibo test --tb=short` passe `--tb=short` à pytest.

## Cas d'usage

### `kibo test`

```bash
uv run kibo test                     # tout le dossier tests/
uv run kibo test tests/unit          # une cible remplace la valeur par défaut
uv run kibo test -k test_invoke -v   # filtres et flags vont à pytest
uv run kibo test -x --no-header -q
```

Un argument qui est un chemin ou un node id existant (`tests/unit`,
`tests/unit/test_x.py::test_y`) est pris comme cible et **remplace** `tests/` ;
le reste est traité comme des flags. Les flags de couverture viennent de
`[tool.pytest.ini_options].addopts`.

### `kibo format` et `kibo compile`

```bash
uv run kibo format             # sur place
uv run kibo format --check     # exit 1 s'il reste des changements à appliquer
uv run kibo format --diff
uv run kibo compile            # ty check ; exclut ce que dit [tool.ty.src].exclude
uv run kibo compile --warn-on error
```

### `kibo secrets`

Détecte les secrets intégrés au code avec detect-secrets. Le fichier
`.secrets.baseline` est toujours exclu de l'analyse et normalisé en chemins
relatifs pour qu'il ne change pas d'une machine à l'autre.

Analyse tous les fichiers du projet que git n'ignore pas, commités ou non, y compris
quand le projet est un sous-dossier du dépôt. Sans dépôt git, tout est analysé sauf les
environnements virtuels, `node_modules` et les caches.

```bash
uv run kibo secrets            # non interactif, adapté à la CI
uv run kibo secrets --audit    # ouvre la revue interactive s'il reste des cas en attente
```

Déroulement interne :

1. Si `.secrets.baseline` n'existe pas, la commande le crée et continue dans la
   même exécution.
2. Elle réanalyse par rapport au baseline (`--baseline`), qui est mis à jour en
   local.
3. Elle cherche les entrées avec `is_secret: null`. Sans `--audit` : elle liste
   les emplacements et sort avec 1. Avec `--audit` : elle lance
   `detect-secrets audit` (`y` vrai secret, `n` faux positif, `q` quitter) puis
   revérifie.

Exception inline pour les faux positifs :

```python
API_URL = "https://example.com"  # pragma: allowlist secret
```

### `kibo verify`

La chaîne complète, la même en local et en CI. Elle s'arrête à la première
étape qui échoue et renvoie son code de sortie.

```bash
uv run kibo verify                  # 10 étapes
uv run kibo verify --unsafe-fixes   # ruff check --fix --unsafe-fixes
```

| Étape | Nom | Commande | Échoue si |
|---|---|---|---|
| 1 | `secrets` | `kibo secrets` | des secrets n'ont pas été examinés |
| 2 | `format` | `uv run ruff format .` | ruff ne peut pas formater |
| 3 | `type-check` | `uv run ty check` | il y a des erreurs de types |
| 4 | `lint-fix` | `uv run ruff check --fix .` | il reste des violations non corrigeables |
| 5 | `architecture` | `uv run lint-imports` | un contrat de `[tool.importlinter]` est rompu (ignorée s'il n'y a pas de contrats) |
| 6 | `limits` | `kibo_fwk.kibodev.limits` | un fichier, une fonction ou une ligne dépasse `[tool.kibo.limits]` |
| 7 | `complexity` | `kibo complexity` | une fonction dépasse la complexité maximale et n'est pas dans la ligne de base (ignorée sans `[tool.kibo.complexity]`) |
| 8 | `duplication` | `kibo duplication` | un clone apparaît qui n'est pas dans `.jscpd-baseline.json` (ignorée sans `[tool.kibo.duplication]`) |
| 9 | `security` | `kibo security` | un problème de sécurité apparaît qui n'est pas dans la ligne de base (ignorée sans `[tool.kibo.security]`) |
| 10 | `tests` | `uv run pytest tests/` | un test échoue ou la couverture passe sous `--cov-fail-under` |

Une étape sans sa section `[tool.*]` ne s'exécute pas et ne compte pas comme réussie :
le résumé indique `6 passed · 4 skipped (…)` et le code de sortie reste 0.

Les étapes 1, 2 et 4 modifient des fichiers (baseline, formatage, corrections
sûres) ; relisez le diff avant le commit.

### `kibo duplication`

Détecte le code copié avec [jscpd](https://github.com/kucherenko/jscpd) 5.4.3
(version figée, exécutée avec `bunx` : `bun` doit être dans le PATH). Il
fonctionne comme un cliquet : la duplication héritée reste dans
`.jscpd-baseline.json` (uniquement des empreintes, pas de code) et l'étape
n'échoue que sur les nouveaux clones, qu'elle liste avec le fichier et les
lignes.

```bash
uv run kibo duplication                    # vérifie par rapport à la ligne de base
uv run kibo duplication --update-baseline  # accepte la duplication actuelle
```

Régénérer la ligne de base est la manière explicite d'accepter une duplication :
la modification de `.jscpd-baseline.json` apparaît dans le diff de la PR.
Supprimer de la duplication n'échoue jamais.

```toml
[tool.kibo.duplication]
paths = ["src"]                       # ce qui est mesuré (par défaut, le projet)
ignore = ["**/generated/**"]          # globs supplémentaires non mesurés
min_tokens = 70                       # taille minimale d'un clone
baseline = ".jscpd-baseline.json"     # par défaut
```

`.venv`, `node_modules`, `__pycache__` et les migrations ne sont jamais
mesurés. Sans la section, l'étape est ignorée.

### `kibo security` et `kibo complexity`

Même cliquet que `duplication`, appliqué à des constats plutôt qu'à des clones :

- **`security`** réunit trois sources : les règles `S` de ruff (bandit :
  `subprocess` avec shell, `pickle`, SQL par concaténation, hashs faibles,
  secrets en clair…), [Semgrep](https://semgrep.dev) 1.186.0 avec les règles
  indiquées (`p/python` par défaut ; exécuté avec `uvx`, sans métriques) et
  [pip-audit](https://github.com/pypa/pip-audit) 2.10.1 sur les dépendances par
  défaut de `uv.lock` (CVE et avis PyPI/OSV).
- **`complexity`** applique la règle C901 de ruff (complexité cyclomatique de
  McCabe) avec le maximum configuré.

Chaque constat est enregistré sous forme d'empreinte sans numéro de ligne (outil,
règle, fichier et hash du texte de la ligne) : déplacer du code ne le rend pas
nouveau, modifier la ligne concernée oui. Une vulnérabilité de dépendance est
identifiée par son ID et le paquet, donc monter la version ne la rend pas
nouvelle.

```bash
uv run kibo security                       # vérifie par rapport à la ligne de base
uv run kibo security --update-baseline     # accepte les constats actuels
uv run kibo complexity --update-baseline
```

```toml
[tool.kibo.security]
paths = ["src"]                           # ce qui est analysé
semgrep = ["p/python"]                    # règles Semgrep ; [] l'ignore
audit_dependencies = true                 # pip-audit sur uv.lock
baseline = ".kibo-security-baseline.json" # par défaut

[tool.kibo.complexity]
paths = ["src"]
max = 10                                  # complexité cyclomatique maximale
baseline = ".kibo-complexity-baseline.json"
```

Semgrep télécharge ses règles depuis le registre, donc l'étape `security` a
besoin du réseau. Les lignes de base ne contiennent que des empreintes et
detect-secrets ne les analyse pas.

### `kibo ratchet`

Le seuil `--cov-fail-under` de `addopts` ne peut que monter. La commande compare
le `pyproject.toml` de travail à celui de la référence (`origin/main` par
défaut) :

```bash
uv run kibo ratchet
uv run kibo ratchet --base origin/develop
```

- Pas de seuil dans la base : réussit en avertissant (`nada que proteger`).
- Seuil plus bas ou supprimé : échoue (`el umbral solo puede subir`).
- Égal ou plus haut : réussit. Le framework est aujourd'hui à 63 % et monte à
  chaque PR qui ajoute de la couverture.

### `kibo start` et `kibo debug`

```bash
uv run kibo start                                  # ./main.py
uv run kibo start src/server.py --host 0.0.0.0 --port 9000
uv run kibo start examples/rest_server_example.py

uv run kibo debug                                  # attend un attach sur 127.0.0.1:5678
uv run kibo debug src/server.py --listen 0.0.0.0:9000
uv run kibo debug --no-wait                        # démarre sans attendre le débogueur
```

Le chemin doit exister et se trouver dans la racine du projet (tout chemin qui
en sort est rejeté). Les arguments supplémentaires vont au script.

Configuration VS Code pour l'attach :

```json
{ "name": "kibo debug", "type": "debugpy", "request": "attach",
  "connect": { "host": "127.0.0.1", "port": 5678 } }
```

### `kibo check-examples`

Il découvre dans `examples/` les fichiers contenant `app.run(`, démarre chacun
sur le port 18080 avec un `OPENAI_API_KEY` factice, attend jusqu'à 15 s que
`/ping` réponde (ou le `/.well-known/agent-card.json` pour A2A, ou, pour MCP,
simplement que le processus reste en vie 5 s) et rapporte :

```bash
uv run kibo check-examples                                   # tous
uv run kibo check-examples rest_server_example.py mcp_server_example.py
```

```
  ✓  rest_server_example.py
  SKIP (No module named 'nemoguardrails')  guardrails_example.py
  ✗  no response on /ping  stream_server_example.py

  12 passed · 1 failed · 3 skipped
```

Une `ModuleNotFoundError` compte comme `SKIP`, pas comme un échec.

## `[tool.kibo.limits]` : charge cognitive et dette avec ratchet

```toml
[tool.kibo.limits]
paths = ["src", "tests"]              # ce qui est mesuré (par défaut, tout le projet)
exclude = ["**/migrations/**"]        # globs non mesurés (en plus de .venv, node_modules, alembic…)
max_file_lines = 300
max_function_lines = 50
max_line_length = 100
debt = [                              # héritage au-dessus de la limite, avec date
    { path = "src/legacy/big.py", since = "2026-09-12" },
]
```

- Un fichier absent de la liste qui dépasse une limite fait échouer l'étape
  `limits`.
- La liste `debt` **ne peut que diminuer** : si un fichier de la dette respecte
  de nouveau les limites, l'étape échoue tant que vous ne l'avez pas retiré
  (`ya cumple los límites; retíralo de la deuda`) ; si un fichier de la dette
  n'existe plus, elle échoue aussi.
- Aucun nouveau fichier ne peut entrer dans la dette par la petite porte : le
  relecteur de la PR le verra dans le diff de `pyproject.toml`.

Les limites par défaut : des fichiers de 100 à 200 lignes (300 est le maximum
strict), des fonctions de 50 lignes et des lignes de 100 caractères.

## Contrats d'architecture (`[tool.importlinter]`)

L'étape `architecture` exécute `lint-imports` si le `pyproject.toml` déclare des
contrats. Ceux du framework lui-même servent de modèle :

```toml
[tool.importlinter]
root_package = "kibo_fwk"

[[tool.importlinter.contracts]]
name = "Les capacités de service ne dépendent ni des protocoles d'agents ni du CLI"
type = "forbidden"
source_modules = ["kibo_fwk.settings", "kibo_fwk.security", "kibo_fwk.http.service",
                  "kibo_fwk.oauth"]
forbidden_modules = ["kibo_fwk.a2a", "kibo_fwk.mcp", "kibo_fwk.agui", "kibo_fwk.remote",
                     "kibo_fwk.eval", "kibo_fwk.guardrails", "kibo_fwk.memory",
                     "kibo_fwk.cache", "kibo_fwk.prompts", "kibo_fwk.instructor",
                     "kibo_fwk.observability", "kibo_fwk.kibodev"]

[[tool.importlinter.contracts]]
name = "Le CLI de développement n'importe pas le framework à l'exécution"
type = "forbidden"
source_modules = ["kibo_fwk.kibodev"]
forbidden_modules = ["kibo_fwk.http", "kibo_fwk.security", "kibo_fwk.oauth",
                     "kibo_fwk.a2a", "kibo_fwk.mcp", "kibo_fwk.agui"]
```

Chaque dossier cité dans un contrat a besoin de son `__init__.py` ; sinon
`lint-imports` répond `Module '...' does not exist`.

Dans un produit organisé en bounded contexts, un contrat `layers` par contexte
(`infrastructure` → `application` → `domain`) et un contrat `forbidden` entre
contextes maintiennent une architecture qui exprime le métier.

### Couches : le domaine n'importe rien de l'extérieur

Un contrat `layers` vérifie que les dépendances de chaque contexte pointent
vers l'intérieur. L'ordre de la liste est la règle : elle va de la couche la
plus externe à la plus interne, et chaque couche ne peut importer que celles
qui la suivent. Ainsi, `infrastructure` peut importer `application` et
`domain`, `application` seulement `domain`, et `domain` aucune des deux.

```toml
[tool.importlinter]
root_package = "myapp"
include_external_packages = true     # nécessaire pour interdire des paquets tiers

[[tool.importlinter.contracts]]
name = "Layers point inward"
type = "layers"
layers = ["infrastructure", "application", "domain"]   # la plus externe d'abord
containers = ["myapp.billing", "myapp.identity"]       # un contexte chacun

[[tool.importlinter.contracts]]
name = "The domain knows no framework"
type = "forbidden"
source_modules = ["myapp.billing.domain", "myapp.identity.domain"]
forbidden_modules = ["fastapi", "sqlalchemy", "httpx"]
```

Le second contrat couvre ce que le premier ne voit pas : un paquet tiers n'est
pas une couche, donc `forbidden` garde hors du domaine les frameworks web, les
ORM et les clients HTTP. Ajoutez chaque nouveau contexte à `containers` et à
`source_modules` ; un contexte absent de la liste n'est pas vérifié.

Pour confirmer que le contrat protège un contexte, cassez-le exprès : importez
`infrastructure` depuis un fichier de `domain` et lancez `uv run lint-imports`
(ou `uv run kibo verify`). Il doit échouer ainsi ; s'il passe, le contrat ne
regarde pas ce contexte.

```text
myapp.billing.domain is not allowed to import myapp.billing.infrastructure:
- myapp.billing.domain.invoice -> myapp.billing.infrastructure.routes (l.2)
Contracts: 1 kept, 1 broken.
```

## Flux recommandé

```bash
uv run kibo verify              # avant chaque commit
uv run kibo secrets --audit     # si l'étape 1 a trouvé quelque chose
uv run kibo ratchet             # avant d'ouvrir la PR
uv run kibo start src/app.py    # lancer le service
```

## Ce qui peut échouer

- **`command not found — uv`** : `uv` n'est pas dans le PATH de l'environnement
  de CI.
- **`lint-imports` ne trouve pas `root_package`** : le paquet n'est pas
  installé dans l'environnement (`uv sync`), ou le nom ne correspond pas.
- **`type-check` s'exécute deux fois** : non ; `verify` le met en cache par
  processus (`run_compile_once`).
- **`limits` échoue sur un fichier généré** : ajoutez-le à `exclude`, pas à
  `debt`.
- **`duplication` échoue avec `bunx no encontrado`** : installez bun
  (https://bun.sh) dans l'environnement ; en CI, `oven-sh/setup-bun`.
- **`duplication` échoue avec `falta la línea base`** : exécutez
  `uv run kibo duplication --update-baseline` et commitez le fichier.
- **`security` ou `complexity` échoue avec `falta …-baseline.json`** : exécutez
  `uv run kibo security --update-baseline` (ou `complexity`) et commitez le
  fichier.
- **`ratchet` échoue en CI alors que vous n'avez pas touché au seuil** : le
  checkout ne contient pas `origin/main` ; utilisez `fetch-depth: 0` ou
  `git fetch origin main`.

## `kibo docs` : la documentation en local

Il sert le dossier `docs/` (page d'accueil de la marque, chapitres et
diagrammes) avec `python -m http.server`, uniquement sur `127.0.0.1`, sans
dépendances ni build :

```bash
uv run kibo docs                 # http://127.0.0.1:8080/index.html
uv run kibo docs --port 9000 --open   # un autre port, et ouvre le navigateur
```

Dans ce dépôt, `docs/` est un site Jekyll : pour le voir mis en page, utilisez
l'aperçu de [CONTRIBUTING.md](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/CONTRIBUTING.md).

`Ctrl+C` l'arrête. Si `docs/index.html` n'existe pas, la commande échoue avec le
code 1.
