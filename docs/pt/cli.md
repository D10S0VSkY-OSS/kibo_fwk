# CLI de desenvolvimento `kibo`

O `kibo` (pacote `kibo_fwk.kibodev`) centraliza as tarefas de qualidade de
qualquer projeto que dependa do framework: testes, formatação, tipos, segredos,
o pipeline `verify`, o ratchet de cobertura, inicialização e depuração. Todas as
ferramentas são executadas com `uv run`, nunca com `uvx`: a versão que roda na
sua máquina é a que o lock fixa e a mesma que roda no CI.

## Instalação

O comando vem com o pacote. No `pyproject.toml` do consumidor, basta
ter o `kibo-fwk` como dependência (ou no grupo `dev`) e as
ferramentas subjacentes no grupo `dev`:

```toml
[dependency-groups]
dev = ["pytest", "pytest-asyncio", "pytest-cov", "ruff", "ty", "import-linter", "detect-secrets"]
```

```bash
uv sync --group dev
uv run kibo --help
```

O `kibo` procura o `pyproject.toml` subindo a partir do diretório atual e usa essa
pasta como raiz do projeto, então funciona a partir de qualquer subdiretório.

## Resumo dos subcomandos

| Comando | O que faz | Executa |
|---|---|---|
| `kibo test` | Testes | `uv run pytest tests/` |
| `kibo format` | Formata | `uv run ruff format .` |
| `kibo secrets [--audit]` | Detecta segredos | `uv run detect-secrets scan` (+ `audit`) |
| `kibo verify [--unsafe-fixes]` | Pipeline de qualidade de 10 passos | todos os anteriores e mais alguns |
| `kibo compile` | Verifica tipos | `uv run ty check` |
| `kibo start [path]` | Inicia um servidor | `uv run <path>` (`main.py` por padrão) |
| `kibo debug [path] [--listen] [--no-wait]` | Inicia sob o debugpy | `uv run --with debugpy python -m debugpy ...` |
| `kibo duplication [--update-baseline]` | Falha com código copiado novo | `bunx jscpd@5.4.3` |
| `kibo complexity [--update-baseline]` | Falha com funções complexas novas | `uv run ruff check --select C901` |
| `kibo limits` | Falha se um arquivo, função ou linha ultrapassar `[tool.kibo.limits]` | — |
| `kibo security [--update-baseline]` | Falha com achados de segurança novos | ruff `S`, `uvx semgrep@1.186.0`, `uvx pip-audit@2.10.1` |
| `kibo ratchet [--base ref]` | O limite de cobertura não pode diminuir | `git show <ref>:pyproject.toml` |
| `kibo check-examples [nomes...]` | Inicia cada exemplo e verifica o `/ping` | `uv run examples/<arquivo>` |

Os argumentos extras depois do subcomando são repassados à ferramenta
subjacente: `kibo test --tb=short` passa `--tb=short` ao pytest.

## Casos de uso

### `kibo test`

```bash
uv run kibo test                     # toda a pasta tests/
uv run kibo test tests/unit          # um alvo substitui o valor padrão
uv run kibo test -k test_invoke -v   # filtros e flags vão para o pytest
uv run kibo test -x --no-header -q
```

Um argumento que seja um caminho ou um node id existente (`tests/unit`,
`tests/unit/test_x.py::test_y`) é tomado como alvo e **substitui** o
`tests/`; o restante é tratado como flags. As flags de cobertura vêm de
`[tool.pytest.ini_options].addopts`.

### `kibo format` e `kibo compile`

```bash
uv run kibo format             # in-place
uv run kibo format --check     # exit 1 se houver mudanças pendentes
uv run kibo format --diff
uv run kibo compile            # ty check; exclui o que [tool.ty.src].exclude disser
uv run kibo compile --warn-on error
```

### `kibo secrets`

Detecta segredos embutidos no código com o detect-secrets. O arquivo
`.secrets.baseline` é sempre excluído da varredura e é normalizado para caminhos
relativos para que não mude entre máquinas.

Analisa todos os ficheiros do projeto que o git não ignora, estejam ou não num commit,
também quando o projeto é uma subpasta do repositório. Sem repositório git, analisa
tudo exceto ambientes virtuais, `node_modules` e caches.

```bash
uv run kibo secrets            # não interativo, adequado para CI
uv run kibo secrets --audit    # abre a revisão interativa se houver pendências
```

Fluxo interno:

1. Se o `.secrets.baseline` não existir, ele o cria e segue na mesma execução.
2. Refaz a varredura contra o baseline (`--baseline`), que é atualizado localmente.
3. Procura entradas com `is_secret: null`. Sem `--audit`: lista os locais e
   sai com 1. Com `--audit`: executa `detect-secrets audit` (`y` segredo real,
   `n` falso positivo, `q` sair) e verifica de novo.

Exceção inline para falsos positivos:

```python
API_URL = "https://example.com"  # pragma: allowlist secret
```

### `kibo verify`

O pipeline completo, o mesmo no local e no CI. Ele para no primeiro passo
que falha e devolve o código de saída dele.

```bash
uv run kibo verify                  # 10 passos
uv run kibo verify --unsafe-fixes   # ruff check --fix --unsafe-fixes
```

| Passo | Nome | Comando | Falha se |
|---|---|---|---|
| 1 | `secrets` | `kibo secrets` | houver segredos sem revisão |
| 2 | `format` | `uv run ruff format .` | o ruff não conseguir formatar |
| 3 | `type-check` | `uv run ty check` | houver erros de tipos |
| 4 | `lint-fix` | `uv run ruff check --fix .` | restarem violações não corrigíveis |
| 5 | `architecture` | `uv run lint-imports` | um contrato de `[tool.importlinter]` for quebrado (é ignorado se não houver contratos) |
| 6 | `limits` | `kibo_fwk.kibodev.limits` | um arquivo, função ou linha ultrapassar `[tool.kibo.limits]` |
| 7 | `complexity` | `kibo complexity` | uma função ultrapassar a complexidade máxima e não estiver na linha de base (é ignorado sem `[tool.kibo.complexity]`) |
| 8 | `duplication` | `kibo duplication` | aparecer um clone que não está em `.jscpd-baseline.json` (é ignorado sem `[tool.kibo.duplication]`) |
| 9 | `security` | `kibo security` | aparecer um achado de segurança que não está na linha de base (é ignorado sem `[tool.kibo.security]`) |
| 10 | `tests` | `uv run pytest tests/` | um teste falhar ou a cobertura ficar abaixo de `--cov-fail-under` |

Uma etapa sem a sua seção `[tool.*]` não é executada nem conta como aprovada: o resumo
diz `6 passed · 4 skipped (…)` e o código de saída continua sendo 0.

Os passos 1, 2 e 4 modificam arquivos (baseline, formatação, correções seguras);
revise o diff antes do commit.

### `kibo duplication`

Detecta código copiado com o [jscpd](https://github.com/kucherenko/jscpd) 5.4.3
(versão fixada, executado com `bunx`: exige o `bun` no PATH). Funciona
como um ratchet: a duplicação herdada fica em `.jscpd-baseline.json` (apenas
fingerprints, sem código) e o passo falha somente com clones novos, que ele lista
com arquivo e linhas.

```bash
uv run kibo duplication                    # verifica contra a linha de base
uv run kibo duplication --update-baseline  # aceita a duplicação atual
```

Regenerar a linha de base é a forma explícita de aceitar uma duplicação: a
mudança em `.jscpd-baseline.json` aparece no diff do PR. Remover duplicação
nunca falha.

```toml
[tool.kibo.duplication]
paths = ["src"]                       # o que é medido (por padrão, o projeto)
ignore = ["**/generated/**"]          # globs extras que não são medidos
min_tokens = 70                       # tamanho mínimo de um clone
baseline = ".jscpd-baseline.json"     # padrão
```

`.venv`, `node_modules`, `__pycache__` e as migrations nunca são medidos. Sem a
seção, o passo é ignorado.

### `kibo security` e `kibo complexity`

O mesmo ratchet do `duplication`, sobre achados em vez de clones:

- **`security`** reúne três fontes: as regras `S` do ruff (bandit:
  `subprocess` com shell, `pickle`, SQL por concatenação, hashes fracos,
  segredos em texto claro…), o [Semgrep](https://semgrep.dev) 1.186.0 com as regras
  indicadas (por padrão `p/python`; executado com `uvx`, sem métricas) e o
  [pip-audit](https://github.com/pypa/pip-audit) 2.10.1 sobre as
  dependências padrão do `uv.lock` (CVEs e avisos do PyPI/OSV).
- **`complexity`** aplica a regra C901 do ruff (complexidade ciclomática de
  McCabe) com o máximo configurado.

Cada achado é guardado como um fingerprint sem número de linha (ferramenta, regra,
arquivo e hash do texto da linha): mover código não o torna novo,
mudar a linha afetada, sim. Uma vulnerabilidade de dependência é identificada
pelo seu ID e pelo pacote, então atualizar a versão não a torna nova.

```bash
uv run kibo security                       # verifica contra a linha de base
uv run kibo security --update-baseline     # aceita os achados atuais
uv run kibo complexity --update-baseline
```

```toml
[tool.kibo.security]
paths = ["src"]                           # o que é analisado
semgrep = ["p/python"]                    # regras do Semgrep; [] o ignora
audit_dependencies = true                 # pip-audit sobre o uv.lock
baseline = ".kibo-security-baseline.json" # padrão

[tool.kibo.complexity]
paths = ["src"]
max = 10                                  # complexidade ciclomática máxima
baseline = ".kibo-complexity-baseline.json"
```

O Semgrep baixa suas regras do registry, então o passo `security` precisa de
rede. As linhas de base contêm apenas fingerprints e o detect-secrets não as varre.

### `kibo ratchet`

O limite `--cov-fail-under` do `addopts` só pode subir. Ele compara o
`pyproject.toml` de trabalho com o da referência (`origin/main` por
padrão):

```bash
uv run kibo ratchet
uv run kibo ratchet --base origin/develop
```

- Sem limite na base: passa com um aviso (`nada que proteger`).
- Limite menor ou removido: falha (`el umbral solo puede subir`).
- Igual ou maior: passa. Hoje o framework está em 63 % e sobe a cada PR que
  adiciona cobertura.

### `kibo start` e `kibo debug`

```bash
uv run kibo start                                  # ./main.py
uv run kibo start src/server.py --host 0.0.0.0 --port 9000
uv run kibo start examples/rest_server_example.py

uv run kibo debug                                  # espera o attach em 127.0.0.1:5678
uv run kibo debug src/server.py --listen 0.0.0.0:9000
uv run kibo debug --no-wait                        # inicia sem esperar o depurador
```

O caminho deve existir e estar dentro da raiz do projeto (qualquer caminho
que escape dela é rejeitado). Os argumentos extras vão para o script.

Configuração do VS Code para o attach:

```json
{ "name": "kibo debug", "type": "debugpy", "request": "attach",
  "connect": { "host": "127.0.0.1", "port": 5678 } }
```

### `kibo check-examples`

Descobre em `examples/` os arquivos com `app.run(`, inicia cada um na
porta 18080 com um `OPENAI_API_KEY` de mentira, espera até 15 s para que
o `/ping` responda (ou o `/.well-known/agent-card.json` do A2A, ou, no MCP, apenas que o
processo continue vivo por 5 s) e reporta:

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

Um `ModuleNotFoundError` conta como `SKIP`, não como falha.

## `[tool.kibo.limits]`: carga cognitiva e dívida com ratchet

```toml
[tool.kibo.limits]
paths = ["src", "tests"]              # o que é medido (por padrão, todo o projeto)
exclude = ["**/migrations/**"]        # globs que não são medidos (além de .venv, node_modules, alembic…)
max_file_lines = 300
max_function_lines = 50
max_line_length = 100
debt = [                              # legado acima do limite, com data
    { path = "src/legacy/big.py", since = "2026-09-12" },
]
```

- Um arquivo fora da lista que ultrapasse um limite faz o passo `limits` falhar.
- A lista `debt` **só pode diminuir**: se um arquivo da dívida voltar a
  cumprir os limites, o passo falha até você removê-lo (`ya cumple los límites;
  retíralo de la deuda`); se um arquivo da dívida deixar de existir, também.
- Nenhum arquivo novo pode entrar na dívida pela porta dos fundos: quem revisa
  o PR verá isso no diff do `pyproject.toml`.

Os limites padrão: arquivos de 100-200 linhas
(300 é o máximo rígido), funções de 50 linhas e linhas de 100 caracteres.

## Contratos de arquitetura (`[tool.importlinter]`)

O passo `architecture` executa o `lint-imports` se o `pyproject.toml` declarar
contratos. Os do próprio framework servem de modelo:

```toml
[tool.importlinter]
root_package = "kibo_fwk"

[[tool.importlinter.contracts]]
name = "As capacidades de serviço não dependem dos protocolos de agentes nem do CLI"
type = "forbidden"
source_modules = ["kibo_fwk.settings", "kibo_fwk.security", "kibo_fwk.http.service",
                  "kibo_fwk.oauth"]
forbidden_modules = ["kibo_fwk.a2a", "kibo_fwk.mcp", "kibo_fwk.agui", "kibo_fwk.remote",
                     "kibo_fwk.eval", "kibo_fwk.guardrails", "kibo_fwk.memory",
                     "kibo_fwk.cache", "kibo_fwk.prompts", "kibo_fwk.instructor",
                     "kibo_fwk.observability", "kibo_fwk.kibodev"]

[[tool.importlinter.contracts]]
name = "O CLI de desenvolvimento não importa o framework em tempo de execução"
type = "forbidden"
source_modules = ["kibo_fwk.kibodev"]
forbidden_modules = ["kibo_fwk.http", "kibo_fwk.security", "kibo_fwk.oauth",
                     "kibo_fwk.a2a", "kibo_fwk.mcp", "kibo_fwk.agui"]
```

Cada pasta citada num contrato precisa do seu `__init__.py`; sem ele, o
`lint-imports` responde `Module '...' does not exist`.

Em um produto com bounded contexts, um contrato `layers` por contexto
(`infrastructure` → `application` → `domain`) e um `forbidden` entre
contextos mantêm a arquitetura que grita o negócio.

### Camadas: o domínio não importa nada de fora

Um contrato `layers` verifica que as dependências de cada contexto apontam para
dentro. A ordem da lista é a regra: vai da camada mais externa à mais interna, e
cada camada só pode importar as que vêm depois. Assim, `infrastructure` pode
importar `application` e `domain`, `application` só `domain`, e `domain`
nenhuma das duas.

```toml
[tool.importlinter]
root_package = "myapp"
include_external_packages = true     # necessário para proibir pacotes de terceiros

[[tool.importlinter.contracts]]
name = "Layers point inward"
type = "layers"
layers = ["infrastructure", "application", "domain"]   # a mais externa primeiro
containers = ["myapp.billing", "myapp.identity"]       # um contexto cada

[[tool.importlinter.contracts]]
name = "The domain knows no framework"
type = "forbidden"
source_modules = ["myapp.billing.domain", "myapp.identity.domain"]
forbidden_modules = ["fastapi", "sqlalchemy", "httpx"]
```

O segundo contrato cobre o que o primeiro não vê: um pacote de terceiros não é
uma camada, então `forbidden` mantém fora do domínio os frameworks web, os ORMs
e os clientes HTTP. Adicione cada contexto novo a `containers` e a
`source_modules`; um contexto que não está na lista não é verificado.

Para confirmar que o contrato protege um contexto, quebre-o de propósito:
importe `infrastructure` a partir de um arquivo de `domain` e execute
`uv run lint-imports` (ou `uv run kibo verify`). Deve falhar assim; se passar, o
contrato não está olhando para esse contexto.

```text
myapp.billing.domain is not allowed to import myapp.billing.infrastructure:
- myapp.billing.domain.invoice -> myapp.billing.infrastructure.routes (l.2)
Contracts: 1 kept, 1 broken.
```

## Fluxo recomendado

```bash
uv run kibo verify              # antes de cada commit
uv run kibo secrets --audit     # se o passo 1 encontrou algo
uv run kibo ratchet             # antes de abrir o PR
uv run kibo start src/app.py    # subir o serviço
```

## O que pode dar errado

- **`command not found — uv`**: o `uv` não está no PATH do ambiente de CI.
- **O `lint-imports` não encontra o `root_package`**: o pacote não está
  instalado no ambiente (`uv sync`), ou o nome não confere.
- **O `type-check` roda duas vezes**: não; o `verify` o armazena em cache por processo
  (`run_compile_once`).
- **O `limits` falha em um arquivo gerado**: adicione-o ao `exclude`, não ao
  `debt`.
- **O `duplication` falha com `bunx no encontrado`**: instale o bun
  (https://bun.sh) no ambiente; no CI, `oven-sh/setup-bun`.
- **O `duplication` falha com `falta la línea base`**: execute
  `uv run kibo duplication --update-baseline` e faça o commit do arquivo.
- **O `security` ou o `complexity` falha com `falta …-baseline.json`**: execute
  `uv run kibo security --update-baseline` (ou `complexity`) e faça o commit do arquivo.
- **O `ratchet` falha no CI mesmo sem você ter mexido no limite**: o checkout não traz
  o `origin/main`; use `fetch-depth: 0` ou `git fetch origin main`.

## `kibo docs`: a documentação local

Serve a pasta `docs/` (capa da marca, capítulos e diagramas) com
`python -m http.server`, apenas em `127.0.0.1`, sem dependências nem build:

```bash
uv run kibo docs                 # http://127.0.0.1:8080/index.html
uv run kibo docs --port 9000 --open   # outra porta e abre o navegador
```

Neste repositório, `docs/` é um site Jekyll: para vê-lo renderizado, use a visualização
prévia do [CONTRIBUTING.md](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/CONTRIBUTING.md).

`Ctrl+C` o encerra. Se `docs/index.html` não existir, o comando falha com código 1.
