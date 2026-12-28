# Configuración y logging

Toda la configuración del framework es tipada con `pydantic-settings`: cada
módulo tiene su clase, cada campo su variable de entorno con prefijo `KIBO_*`,
y todo se puede fijar por constructor, entorno, `.env` o valor por defecto.
Este capítulo lista las variables y explica cómo controlar el logging.

Cabeceras HTTP que usa el framework: `X-Kibo-Api-Key`, `X-Kibo-Internal-Key`,
`X-Kibo-Service-Key`, `X-Kibo-On-Behalf-Of`, `X-Session-Id` y `X-Request-ID`.

## Prioridad de fuentes

1. **Argumento del constructor**: `ServerLimits(invoke_timeout_s=60)`.
2. **Variable de entorno**: `KIBO_INVOKE_TIMEOUT_S=60`.
3. **Fichero `.env`** en el directorio de trabajo.
4. **Valor por defecto** de la clase.

Un límite a `0` lo desactiva (por ejemplo `KIBO_MAX_UPLOAD_TOTAL_MB=0`).

## Casos de uso

### Settings de un servicio

```python
from pydantic import Field

from kibo_fwk.settings import KiboSettings


class Settings(KiboSettings):
    port: int = Field(default=8000, validation_alias="ORDERS_PORT")
    bucket: str = Field(default="", validation_alias="ORDERS_BUCKET")
```

`KiboSettings` lee `.env`, ignora variables vacías y claves desconocidas y
exige alias explícitos: el nombre de la variable es parte del contrato. En
tests, `settings_for(Settings, port=9000)` (de `kibo_fwk.settings.testing`)
ignora `.env` y recibe valores por nombre de campo.

### Servidor HTTP: `ServerLimits` (`KIBO_*`)

```python
from kibo_fwk import KiboFwkRestApp, ServerLimits

app = KiboFwkRestApp()                                          # lee entorno y .env
app = KiboFwkRestApp(limits=ServerLimits(invoke_timeout_s=60, batch_max_concurrency=4))
```

| Parámetro | Por defecto | Variable | Descripción |
|---|---|---|---|
| `max_json_body_mb` | 4 | `KIBO_MAX_JSON_BODY_MB` | Tamaño máximo del body JSON en `/invoke`, `/stream`, `/batch` |
| `max_upload_file_mb` | 16 | `KIBO_MAX_UPLOAD_FILE_MB` | Tamaño máximo por fichero en `/upload/{name}` |
| `max_upload_total_mb` | 64 | `KIBO_MAX_UPLOAD_TOTAL_MB` | Tamaño total por petición multipart |
| `max_upload_files` | 8 | `KIBO_MAX_UPLOAD_FILES` | Ficheros por petición |
| `batch_inputs_limit` | 64 | `KIBO_BATCH_INPUTS_LIMIT` | Entradas máximas en `/batch` |
| `batch_max_concurrency` | 8 | `KIBO_BATCH_MAX_CONCURRENCY` | Concurrencia por batch (semáforo) |
| `upload_b64` | `True` | `KIBO_UPLOAD_B64` | Incluir `data_b64` en los uploads |
| `upload_b64_max_mb` | 4 | `KIBO_UPLOAD_B64_MAX_MB` | Generar base64 si el fichero no supera este tamaño |
| `upload_b64_small_max_mb` | 2 | `KIBO_UPLOAD_B64_SMALL_MAX_MB` | Base64 solo para ficheros pequeños |
| `upload_strategy` | `tempfile` | `KIBO_UPLOAD_STRATEGY` | `memory` / `tempfile` / `stream` |
| `upload_chunk_size_kb` | 256 | `KIBO_UPLOAD_CHUNK_SIZE_KB` | Tamaño de lectura por chunk |
| `upload_temp_dir` | `""` | `KIBO_UPLOAD_TEMP_DIR` | Directorio temporal (estrategia `tempfile`) |
| `upload_spool_threshold_mb` | 8 | `KIBO_UPLOAD_SPOOL_THRESHOLD_MB` | Umbral de spooling (reservado) |
| `invoke_timeout_s` | 120 | `KIBO_INVOKE_TIMEOUT_S` | Timeout blando por invocación |
| `stream_timeout_s` | 300 | `KIBO_STREAM_TIMEOUT_S` | Timeout blando de los streams |
| `log_payload_sizes` | `True` | `KIBO_LOG_PAYLOAD_SIZES` | Registrar tamaños de payload |
| `reject_on_limit` | `True` | `KIBO_REJECT_ON_LIMIT` | Rechazar con 413/422 al superar un límite |

### Cliente HTTP: `HttpClientConfig` (`KIBO_CLIENT_*`)

| Parámetro | Por defecto | Variable |
|---|---|---|
| `base_url` | `http://localhost:8080` | `KIBO_CLIENT_BASE_URL` |
| `api_key` | `""` | `KIBO_CLIENT_API_KEY` |
| `timeout` | `120.0` | `KIBO_CLIENT_TIMEOUT` |

```python
from kibo_fwk import KiboFwkRestClient, HttpClientConfig

async with KiboFwkRestClient(config=HttpClientConfig()) as client:
    result = await client.invoke({"prompt": "Hola"})
```

### OAuth (`KIBO_OAUTH_*`)

`OAuthConfig` lee `KIBO_OAUTH_ENABLED`, `KIBO_OAUTH_MODE` (`azure`/`local`),
`KIBO_OAUTH_TENANT_ID`, `KIBO_OAUTH_AUTHORITY`, `KIBO_OAUTH_AUDIENCE`,
`KIBO_OAUTH_CLIENT_ID`, `KIBO_OAUTH_CLIENT_SECRET`, `KIBO_OAUTH_JWKS_TTL`,
`KIBO_OAUTH_SKEW`, `KIBO_OAUTH_REQUIRED` y `KIBO_OAUTH_LOCAL_ALLOW_EXPIRED`.

### Protocolos

| Clase | Prefijo | Campos principales |
|---|---|---|
| `A2AServerConfig` | `KIBO_A2A_` | `HOST` (127.0.0.1), `PORT` (8000), `RELOAD`, `SERVER`, `RUN_URL` |
| `A2AClientConfig` | `KIBO_A2A_CLIENT_` | `BASE_URL` (http://localhost:8000) |
| `McpServerConfig` | `KIBO_MCP_` | `TRANSPORT`, `HOST`, `PORT`, `SSE_PATH`, `MESSAGE_PATH`, `JSON_RESPONSE`, `STATELESS_HTTP`, `DEBUG`, `LOG_LEVEL`, `RELOAD`… |
| `McpClientConfig` | `KIBO_MCP_CLIENT_` | `URL`, `API_KEY` |
| `AguiServerConfig` | `KIBO_AGUI_` | `HOST`, `PORT`, `RELOAD`, `SERVER` |

Los campos de `McpServerConfig` aceptan también sus equivalentes
`FASTMCP_*` (`FASTMCP_PORT`, `FASTMCP_TRANSPORT`…) para convivir con
herramientas del ecosistema FastMCP.

### Extras

| Clase | Prefijo | Campos |
|---|---|---|
| `CacheConfig` | `KIBO_CACHE_` | `BACKEND` (`memory`/`redis`), `URL`, `NAMESPACE` (`kibo`), `TTL` |
| `ShortMemoryConfig` | `KIBO_MEMORY_` | `MAX_MESSAGES` (100), `TTL_SECONDS` |
| `PromptsConfig` | `LANGFUSE_*` / `KIBO_PROMPTS_` | `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `KIBO_PROMPTS_CACHE_TTL` (300), `KIBO_PROMPTS_DEFAULT_LABEL` (`production`) |
| `GuardrailsConfig` | `KIBO_GUARDRAILS_` | `MODEL` (`openai/gpt-4o-mini`), `BLOCKED_RESPONSE` |
| `ObservabilityConfig` | `LANGFUSE_*` | las tres de Langfuse |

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

### `.env` de ejemplo

```env
# Servidor HTTP
KIBO_MAX_UPLOAD_FILE_MB=32
KIBO_INVOKE_TIMEOUT_S=60
KIBO_BATCH_MAX_CONCURRENCY=4

# Cliente HTTP
KIBO_CLIENT_BASE_URL=http://my-server:8080
KIBO_CLIENT_API_KEY=sk-abc

# Caché y memoria
KIBO_CACHE_BACKEND=redis
KIBO_CACHE_URL=redis://redis:6379/0
KIBO_CACHE_TTL=600
KIBO_MEMORY_MAX_MESSAGES=200
KIBO_MEMORY_TTL_SECONDS=3600

# Langfuse (observabilidad y prompts)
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

Recomendaciones: en desarrollo, valores por defecto y un `.env` con las claves;
en producción `KIBO_INVOKE_TIMEOUT_S=60..120` y `KIBO_BATCH_MAX_CONCURRENCY=4..8`;
con cargas grandes (imágenes, documentos) sube `KIBO_MAX_UPLOAD_*` y pon
`KIBO_UPLOAD_B64=false`; para móvil o HTTP/2 usa `server="hypercorn"` y un
`KIBO_STREAM_TIMEOUT_S` mayor.

## Migrar desde otro prefijo de variables

Un despliegue que ya tenía sus variables con otro prefijo no tiene que
renombrarlas de golpe. Declara los prefijos heredados, separados por comas y en
orden de preferencia:

```bash
KIBO_LEGACY_ENV_PREFIXES=OLD_,LEGACY_
```

Cada `KIBO_X` se busca primero con su nombre y después como `OLD_X` y
`LEGACY_X`. Vale para los campos con `env_choices(...)`, para `getenv_compat` y
para las configuraciones con `env_prefix` (`KIBO_MCP_PORT` cae a
`OLD_MCP_PORT`). La variable se lee al importar cada módulo de configuración:
defínela en el entorno del proceso, no en código.

## Logging

El framework emite logs estructurados en JSON con `package` (siempre
`kibo_fwk`), `timestamp`, `level`, `message`, `logger`, origen del código
(`module`, `filename`, `func`, `lineno`, `pathname`), contexto de petición
(`request_id`, `session_id`, `client_id`), `llm_usage` si se adjunta y
`error_type`, `error_message`, `stack_trace` en excepciones.

### Desde código

```python
from kibo_fwk.shared.logger import configure_kibo_logging, get_kibo_logger

configure_kibo_logging("WARNING")     # global para kibo_fwk.*
logger = get_kibo_logger("http")
logger.info("HTTP server starting")
```

Para integrarlo con el `logging` estándar de tu aplicación (sin handlers
propios del framework):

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

Formato humano para desarrollo (líneas tipo access-log, trazas compactas):

```python
from kibo_fwk.shared.logger import configure_human_logging
configure_human_logging(level="INFO")
```

```text
AUTH POST /invoke user=user@example.com ip=127.0.0.1
POST /invoke -> 200 (0.123s) client=web-app ip=127.0.0.1
```

### Desde el entorno (recomendado)

```bash
export KIBO_LOGGING_STANDARD=1     # el framework no añade handlers; usa los de tu app
export KIBO_LOGGING_HUMAN=1        # formato humano
export KIBO_LOGGING_JSON=1         # formato JSON explícito
export KIBO_LOG_LEVEL=ERROR        # DEBUG | INFO | WARNING | ERROR | CRITICAL
uv run python examples/rest_server_example.py
```

Fija estas variables **antes** de importar o crear la app. Para afinar por
submódulo combina con `logging.getLogger("kibo_fwk.http.client").setLevel(...)`.

## Qué puede fallar

- **Una variable no surte efecto**: comprueba el prefijo exacto de la clase
  (tabla arriba) y que no hay un argumento de constructor que la pise.
- **`.env` no se lee**: se busca en el directorio de trabajo, no junto al
  fichero Python. En tests usa `settings_for(...)` para no depender de él.
- **`validation_alias` sin definir en un campo propio**: `KiboSettings`
  exige alias explícito; sin él el campo solo se puede fijar por constructor.
- **Los logs salen duplicados**: tu app y el framework tienen handlers;
  activa `KIBO_LOGGING_STANDARD=1` o llama a `use_standard_logging()`.
