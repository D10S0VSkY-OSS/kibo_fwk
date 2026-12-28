# Configuração e logging

Toda a configuração do framework é tipada com `pydantic-settings`: cada
módulo tem sua classe, cada campo tem sua variável de ambiente com prefixo `KIBO_*`,
e tudo pode ser definido por construtor, ambiente, `.env` ou valor padrão.
Este capítulo lista as variáveis e explica como controlar o logging.

Headers HTTP que o framework usa: `X-Kibo-Api-Key`, `X-Kibo-Internal-Key`,
`X-Kibo-Service-Key`, `X-Kibo-On-Behalf-Of`, `X-Session-Id` e `X-Request-ID`.

## Prioridade das fontes

1. **Argumento do construtor**: `ServerLimits(invoke_timeout_s=60)`.
2. **Variável de ambiente**: `KIBO_INVOKE_TIMEOUT_S=60`.
3. **Arquivo `.env`** no diretório de trabalho.
4. **Valor padrão** da classe.

Um limite igual a `0` o desativa (por exemplo `KIBO_MAX_UPLOAD_TOTAL_MB=0`).

## Casos de uso

### Settings de um serviço

```python
from pydantic import Field

from kibo_fwk.settings import KiboSettings


class Settings(KiboSettings):
    port: int = Field(default=8000, validation_alias="ORDERS_PORT")
    bucket: str = Field(default="", validation_alias="ORDERS_BUCKET")
```

O `KiboSettings` lê o `.env`, ignora variáveis vazias e chaves desconhecidas e
exige aliases explícitos: o nome da variável faz parte do contrato. Nos
testes, `settings_for(Settings, port=9000)` (de `kibo_fwk.settings.testing`)
ignora o `.env` e recebe valores pelo nome do campo.

### Servidor HTTP: `ServerLimits` (`KIBO_*`)

```python
from kibo_fwk import KiboFwkRestApp, ServerLimits

app = KiboFwkRestApp()                                          # lê ambiente e .env
app = KiboFwkRestApp(limits=ServerLimits(invoke_timeout_s=60, batch_max_concurrency=4))
```

| Parâmetro | Padrão | Variável | Descrição |
|---|---|---|---|
| `max_json_body_mb` | 4 | `KIBO_MAX_JSON_BODY_MB` | Tamanho máximo do body JSON em `/invoke`, `/stream`, `/batch` |
| `max_upload_file_mb` | 16 | `KIBO_MAX_UPLOAD_FILE_MB` | Tamanho máximo por arquivo em `/upload/{name}` |
| `max_upload_total_mb` | 64 | `KIBO_MAX_UPLOAD_TOTAL_MB` | Tamanho total por requisição multipart |
| `max_upload_files` | 8 | `KIBO_MAX_UPLOAD_FILES` | Arquivos por requisição |
| `batch_inputs_limit` | 64 | `KIBO_BATCH_INPUTS_LIMIT` | Máximo de entradas em `/batch` |
| `batch_max_concurrency` | 8 | `KIBO_BATCH_MAX_CONCURRENCY` | Concorrência por batch (semáforo) |
| `upload_b64` | `True` | `KIBO_UPLOAD_B64` | Incluir `data_b64` nos uploads |
| `upload_b64_max_mb` | 4 | `KIBO_UPLOAD_B64_MAX_MB` | Gerar base64 se o arquivo não ultrapassar este tamanho |
| `upload_b64_small_max_mb` | 2 | `KIBO_UPLOAD_B64_SMALL_MAX_MB` | Base64 apenas para arquivos pequenos |
| `upload_strategy` | `tempfile` | `KIBO_UPLOAD_STRATEGY` | `memory` / `tempfile` / `stream` |
| `upload_chunk_size_kb` | 256 | `KIBO_UPLOAD_CHUNK_SIZE_KB` | Tamanho de leitura por chunk |
| `upload_temp_dir` | `""` | `KIBO_UPLOAD_TEMP_DIR` | Diretório temporário (estratégia `tempfile`) |
| `upload_spool_threshold_mb` | 8 | `KIBO_UPLOAD_SPOOL_THRESHOLD_MB` | Limite de spooling (reservado) |
| `invoke_timeout_s` | 120 | `KIBO_INVOKE_TIMEOUT_S` | Timeout flexível por invocação |
| `stream_timeout_s` | 300 | `KIBO_STREAM_TIMEOUT_S` | Timeout flexível dos streams |
| `log_payload_sizes` | `True` | `KIBO_LOG_PAYLOAD_SIZES` | Registrar tamanhos de payload |
| `reject_on_limit` | `True` | `KIBO_REJECT_ON_LIMIT` | Rejeitar com 413/422 ao exceder um limite |

### Cliente HTTP: `HttpClientConfig` (`KIBO_CLIENT_*`)

| Parâmetro | Padrão | Variável |
|---|---|---|
| `base_url` | `http://localhost:8080` | `KIBO_CLIENT_BASE_URL` |
| `api_key` | `""` | `KIBO_CLIENT_API_KEY` |
| `timeout` | `120.0` | `KIBO_CLIENT_TIMEOUT` |

```python
from kibo_fwk import KiboFwkRestClient, HttpClientConfig

async with KiboFwkRestClient(config=HttpClientConfig()) as client:
    result = await client.invoke({"prompt": "Olá"})
```

### OAuth (`KIBO_OAUTH_*`)

O `OAuthConfig` lê `KIBO_OAUTH_ENABLED`, `KIBO_OAUTH_MODE` (`azure`/`local`),
`KIBO_OAUTH_TENANT_ID`, `KIBO_OAUTH_AUTHORITY`, `KIBO_OAUTH_AUDIENCE`,
`KIBO_OAUTH_CLIENT_ID`, `KIBO_OAUTH_CLIENT_SECRET`, `KIBO_OAUTH_JWKS_TTL`,
`KIBO_OAUTH_SKEW`, `KIBO_OAUTH_REQUIRED` e `KIBO_OAUTH_LOCAL_ALLOW_EXPIRED`.

### Protocolos

| Classe | Prefixo | Campos principais |
|---|---|---|
| `A2AServerConfig` | `KIBO_A2A_` | `HOST` (127.0.0.1), `PORT` (8000), `RELOAD`, `SERVER`, `RUN_URL` |
| `A2AClientConfig` | `KIBO_A2A_CLIENT_` | `BASE_URL` (http://localhost:8000) |
| `McpServerConfig` | `KIBO_MCP_` | `TRANSPORT`, `HOST`, `PORT`, `SSE_PATH`, `MESSAGE_PATH`, `JSON_RESPONSE`, `STATELESS_HTTP`, `DEBUG`, `LOG_LEVEL`, `RELOAD`… |
| `McpClientConfig` | `KIBO_MCP_CLIENT_` | `URL`, `API_KEY` |
| `AguiServerConfig` | `KIBO_AGUI_` | `HOST`, `PORT`, `RELOAD`, `SERVER` |

Os campos do `McpServerConfig` aceitam também seus equivalentes
`FASTMCP_*` (`FASTMCP_PORT`, `FASTMCP_TRANSPORT`…) para conviver com
ferramentas do ecossistema FastMCP.

### Extras

| Classe | Prefixo | Campos |
|---|---|---|
| `CacheConfig` | `KIBO_CACHE_` | `BACKEND` (`memory`/`redis`), `URL`, `NAMESPACE` (`kibo`), `TTL` |
| `ShortMemoryConfig` | `KIBO_MEMORY_` | `MAX_MESSAGES` (100), `TTL_SECONDS` |
| `PromptsConfig` | `LANGFUSE_*` / `KIBO_PROMPTS_` | `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `KIBO_PROMPTS_CACHE_TTL` (300), `KIBO_PROMPTS_DEFAULT_LABEL` (`production`) |
| `GuardrailsConfig` | `KIBO_GUARDRAILS_` | `MODEL` (`openai/gpt-4o-mini`), `BLOCKED_RESPONSE` |
| `ObservabilityConfig` | `LANGFUSE_*` | as três do Langfuse |

```python
from kibo_fwk.cache import CacheConfig, create_cache
from kibo_fwk import ShortMemory, ShortMemoryConfig
from kibo_fwk.prompts import PromptManager, PromptsConfig
from kibo_fwk.guardrails import GuardrailsConfig, create_rails

cache = create_cache(config=CacheConfig())
memory = ShortMemory(config=ShortMemoryConfig(max_messages=200))
pm = PromptManager(config=PromptsConfig(cache_ttl=600))
rails = create_rails(config=GuardrailsConfig(model="openai/gpt-4o"))
```

### `.env` de exemplo

```env
# Servidor HTTP
KIBO_MAX_UPLOAD_FILE_MB=32
KIBO_INVOKE_TIMEOUT_S=60
KIBO_BATCH_MAX_CONCURRENCY=4

# Cliente HTTP
KIBO_CLIENT_BASE_URL=http://my-server:8080
KIBO_CLIENT_API_KEY=sk-abc

# Cache e memória
KIBO_CACHE_BACKEND=redis
KIBO_CACHE_URL=redis://redis:6379/0
KIBO_CACHE_TTL=600
KIBO_MEMORY_MAX_MESSAGES=200
KIBO_MEMORY_TTL_SECONDS=3600

# Langfuse (observabilidade e prompts)
LANGFUSE_HOST=https://langfuse.example.com
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
KIBO_PROMPTS_CACHE_TTL=600

# Guardrails
KIBO_GUARDRAILS_MODEL=openai/gpt-4o-mini

# Logging
KIBO_LOG_LEVEL=INFO
KIBO_LOGGING_HUMAN=1
```

Recomendações: em desenvolvimento, valores padrão e um `.env` com as chaves;
em produção, `KIBO_INVOKE_TIMEOUT_S=60..120` e `KIBO_BATCH_MAX_CONCURRENCY=4..8`;
com cargas grandes (imagens, documentos), aumente `KIBO_MAX_UPLOAD_*` e defina
`KIBO_UPLOAD_B64=false`; para mobile ou HTTP/2, use `server="hypercorn"` e um
`KIBO_STREAM_TIMEOUT_S` maior.

## Migrar de outro prefixo de variáveis

Um deploy que já tinha suas variáveis com outro prefixo não precisa
renomeá-las de uma vez. Declare os prefixos legados, separados por vírgula e em
ordem de preferência:

```bash
KIBO_LEGACY_ENV_PREFIXES=OLD_,LEGACY_
```

Cada `KIBO_X` é buscada primeiro pelo próprio nome e depois como `OLD_X` e
`LEGACY_X`. Isso vale para os campos com `env_choices(...)`, para o `getenv_compat` e
para as configurações com `env_prefix` (`KIBO_MCP_PORT` recorre a
`OLD_MCP_PORT`). A variável é lida na importação de cada módulo de configuração:
defina-a no ambiente do processo, não no código.

## Logging

O framework emite logs estruturados em JSON com `package` (sempre
`kibo_fwk`), `timestamp`, `level`, `message`, `logger`, origem do código
(`module`, `filename`, `func`, `lineno`, `pathname`), contexto da requisição
(`request_id`, `session_id`, `client_id`), `llm_usage` se for anexado e
`error_type`, `error_message`, `stack_trace` em exceções.

### Pelo código

```python
from kibo_fwk.shared.logger import configure_kibo_logging, get_kibo_logger

configure_kibo_logging("WARNING")     # global para kibo_fwk.*
logger = get_kibo_logger("http")
logger.info("HTTP server starting")
```

Para integrá-lo ao `logging` padrão da sua aplicação (sem handlers
próprios do framework):

```python
from logging.config import dictConfig
from kibo_fwk.shared.logger import use_standard_logging

use_standard_logging(propagate=True)
dictConfig({
    "version": 1,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s:%(lineno)d - %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain", "level": "INFO"}},
    "loggers": {"kibo_fwk": {"level": "INFO", "handlers": ["console"], "propagate": False}},
    "root": {"level": "WARNING", "handlers": ["console"]},
})
```

Formato legível para desenvolvimento (linhas no estilo access-log, traces compactos):

```python
from kibo_fwk.shared.logger import configure_human_logging
configure_human_logging(level="INFO")
```

```text
AUTH POST /invoke user=user@example.com ip=127.0.0.1
POST /invoke -> 200 (0.123s) client=web-app ip=127.0.0.1
```

### Pelo ambiente (recomendado)

```bash
export KIBO_LOGGING_STANDARD=1     # o framework não adiciona handlers; usa os da sua app
export KIBO_LOGGING_HUMAN=1        # formato legível
export KIBO_LOGGING_JSON=1         # formato JSON explícito
export KIBO_LOG_LEVEL=ERROR        # DEBUG | INFO | WARNING | ERROR | CRITICAL
uv run python examples/rest_server_example.py
```

Defina essas variáveis **antes** de importar ou criar a app. Para ajustar por
submódulo, combine com `logging.getLogger("kibo_fwk.http.client").setLevel(...)`.

## O que pode dar errado

- **Uma variável não surte efeito**: confira o prefixo exato da classe
  (tabela acima) e se não há um argumento de construtor sobrescrevendo-a.
- **O `.env` não é lido**: ele é procurado no diretório de trabalho, não ao lado
  do arquivo Python. Nos testes, use `settings_for(...)` para não depender dele.
- **`validation_alias` sem definir em um campo próprio**: o `KiboSettings`
  exige alias explícito; sem ele, o campo só pode ser definido pelo construtor.
- **Os logs saem duplicados**: sua app e o framework têm handlers;
  ative `KIBO_LOGGING_STANDARD=1` ou chame `use_standard_logging()`.
