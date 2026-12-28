# Configuration and logging

All framework configuration is typed with `pydantic-settings`: each module has
its own class, each field has its own environment variable with the `KIBO_*`
prefix, and everything can be set through the constructor, the environment, a
`.env` file or the default value. This chapter lists the variables and explains
how to control logging.

HTTP headers the framework uses: `X-Kibo-Api-Key`, `X-Kibo-Internal-Key`,
`X-Kibo-Service-Key`, `X-Kibo-On-Behalf-Of`, `X-Session-Id` and `X-Request-ID`.

## Source priority

1. **Constructor argument**: `ServerLimits(invoke_timeout_s=60)`.
2. **Environment variable**: `KIBO_INVOKE_TIMEOUT_S=60`.
3. **`.env` file** in the working directory.
4. **Default value** of the class.

A limit set to `0` disables it (for example `KIBO_MAX_UPLOAD_TOTAL_MB=0`).

## Use cases

### Settings for a service

```python
from pydantic import Field

from kibo_fwk.settings import KiboSettings


class Settings(KiboSettings):
    port: int = Field(default=8000, validation_alias="ORDERS_PORT")
    bucket: str = Field(default="", validation_alias="ORDERS_BUCKET")
```

`KiboSettings` reads `.env`, ignores empty variables and unknown keys, and
requires explicit aliases: the variable name is part of the contract. In
tests, `settings_for(Settings, port=9000)` (from `kibo_fwk.settings.testing`)
ignores `.env` and takes values by field name.

### HTTP server: `ServerLimits` (`KIBO_*`)

```python
from kibo_fwk import KiboFwkRestApp, ServerLimits

app = KiboFwkRestApp()                                          # reads environment and .env
app = KiboFwkRestApp(limits=ServerLimits(invoke_timeout_s=60, batch_max_concurrency=4))
```

| Parameter | Default | Variable | Description |
|---|---|---|---|
| `max_json_body_mb` | 4 | `KIBO_MAX_JSON_BODY_MB` | Maximum JSON body size on `/invoke`, `/stream`, `/batch` |
| `max_upload_file_mb` | 16 | `KIBO_MAX_UPLOAD_FILE_MB` | Maximum size per file on `/upload/{name}` |
| `max_upload_total_mb` | 64 | `KIBO_MAX_UPLOAD_TOTAL_MB` | Total size per multipart request |
| `max_upload_files` | 8 | `KIBO_MAX_UPLOAD_FILES` | Files per request |
| `batch_inputs_limit` | 64 | `KIBO_BATCH_INPUTS_LIMIT` | Maximum inputs in `/batch` |
| `batch_max_concurrency` | 8 | `KIBO_BATCH_MAX_CONCURRENCY` | Concurrency per batch (semaphore) |
| `upload_b64` | `True` | `KIBO_UPLOAD_B64` | Include `data_b64` in uploads |
| `upload_b64_max_mb` | 4 | `KIBO_UPLOAD_B64_MAX_MB` | Generate base64 if the file does not exceed this size |
| `upload_b64_small_max_mb` | 2 | `KIBO_UPLOAD_B64_SMALL_MAX_MB` | Base64 only for small files |
| `upload_strategy` | `tempfile` | `KIBO_UPLOAD_STRATEGY` | `memory` / `tempfile` / `stream` |
| `upload_chunk_size_kb` | 256 | `KIBO_UPLOAD_CHUNK_SIZE_KB` | Read size per chunk |
| `upload_temp_dir` | `""` | `KIBO_UPLOAD_TEMP_DIR` | Temporary directory (`tempfile` strategy) |
| `upload_spool_threshold_mb` | 8 | `KIBO_UPLOAD_SPOOL_THRESHOLD_MB` | Spooling threshold (reserved) |
| `invoke_timeout_s` | 120 | `KIBO_INVOKE_TIMEOUT_S` | Soft timeout per invocation |
| `stream_timeout_s` | 300 | `KIBO_STREAM_TIMEOUT_S` | Soft timeout for streams |
| `log_payload_sizes` | `True` | `KIBO_LOG_PAYLOAD_SIZES` | Log payload sizes |
| `reject_on_limit` | `True` | `KIBO_REJECT_ON_LIMIT` | Reject with 413/422 when a limit is exceeded |

### HTTP client: `HttpClientConfig` (`KIBO_CLIENT_*`)

| Parameter | Default | Variable |
|---|---|---|
| `base_url` | `http://localhost:8080` | `KIBO_CLIENT_BASE_URL` |
| `api_key` | `""` | `KIBO_CLIENT_API_KEY` |
| `timeout` | `120.0` | `KIBO_CLIENT_TIMEOUT` |

```python
from kibo_fwk import KiboFwkRestClient, HttpClientConfig

async with KiboFwkRestClient(config=HttpClientConfig()) as client:
    result = await client.invoke({"prompt": "Hello"})
```

### OAuth (`KIBO_OAUTH_*`)

`OAuthConfig` reads `KIBO_OAUTH_ENABLED`, `KIBO_OAUTH_MODE` (`azure`/`local`),
`KIBO_OAUTH_TENANT_ID`, `KIBO_OAUTH_AUTHORITY`, `KIBO_OAUTH_AUDIENCE`,
`KIBO_OAUTH_CLIENT_ID`, `KIBO_OAUTH_CLIENT_SECRET`, `KIBO_OAUTH_JWKS_TTL`,
`KIBO_OAUTH_SKEW`, `KIBO_OAUTH_REQUIRED` and `KIBO_OAUTH_LOCAL_ALLOW_EXPIRED`.

### Protocols

| Class | Prefix | Main fields |
|---|---|---|
| `A2AServerConfig` | `KIBO_A2A_` | `HOST` (127.0.0.1), `PORT` (8000), `RELOAD`, `SERVER`, `RUN_URL` |
| `A2AClientConfig` | `KIBO_A2A_CLIENT_` | `BASE_URL` (http://localhost:8000) |
| `McpServerConfig` | `KIBO_MCP_` | `TRANSPORT`, `HOST`, `PORT`, `SSE_PATH`, `MESSAGE_PATH`, `JSON_RESPONSE`, `STATELESS_HTTP`, `DEBUG`, `LOG_LEVEL`, `RELOAD`… |
| `McpClientConfig` | `KIBO_MCP_CLIENT_` | `URL`, `API_KEY` |
| `AguiServerConfig` | `KIBO_AGUI_` | `HOST`, `PORT`, `RELOAD`, `SERVER` |

The `McpServerConfig` fields also accept their `FASTMCP_*` equivalents
(`FASTMCP_PORT`, `FASTMCP_TRANSPORT`…) so they coexist with tools from the
FastMCP ecosystem.

### Extras

| Class | Prefix | Fields |
|---|---|---|
| `CacheConfig` | `KIBO_CACHE_` | `BACKEND` (`memory`/`redis`), `URL`, `NAMESPACE` (`kibo`), `TTL` |
| `ShortMemoryConfig` | `KIBO_MEMORY_` | `MAX_MESSAGES` (100), `TTL_SECONDS` |
| `PromptsConfig` | `LANGFUSE_*` / `KIBO_PROMPTS_` | `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `KIBO_PROMPTS_CACHE_TTL` (300), `KIBO_PROMPTS_DEFAULT_LABEL` (`production`) |
| `GuardrailsConfig` | `KIBO_GUARDRAILS_` | `MODEL` (`openai/gpt-4o-mini`), `BLOCKED_RESPONSE` |
| `ObservabilityConfig` | `LANGFUSE_*` | the same three Langfuse variables |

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

### Example `.env`

```env
# HTTP server
KIBO_MAX_UPLOAD_FILE_MB=32
KIBO_INVOKE_TIMEOUT_S=60
KIBO_BATCH_MAX_CONCURRENCY=4

# HTTP client
KIBO_CLIENT_BASE_URL=http://my-server:8080
KIBO_CLIENT_API_KEY=sk-abc

# Cache and memory
KIBO_CACHE_BACKEND=redis
KIBO_CACHE_URL=redis://redis:6379/0
KIBO_CACHE_TTL=600
KIBO_MEMORY_MAX_MESSAGES=200
KIBO_MEMORY_TTL_SECONDS=3600

# Langfuse (observability and prompts)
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

Recommendations: in development, use the defaults and a `.env` with the keys;
in production, `KIBO_INVOKE_TIMEOUT_S=60..120` and `KIBO_BATCH_MAX_CONCURRENCY=4..8`;
with large payloads (images, documents), raise `KIBO_MAX_UPLOAD_*` and set
`KIBO_UPLOAD_B64=false`; for mobile or HTTP/2, use `server="hypercorn"` and a
higher `KIBO_STREAM_TIMEOUT_S`.

## Migrating from another variable prefix

A deployment that already has its variables under another prefix does not have
to rename them all at once. Declare the legacy prefixes, comma-separated and in
order of preference:

```bash
KIBO_LEGACY_ENV_PREFIXES=OLD_,LEGACY_
```

Each `KIBO_X` is looked up first under its own name and then as `OLD_X` and
`LEGACY_X`. This applies to fields with `env_choices(...)`, to `getenv_compat`
and to configurations with `env_prefix` (`KIBO_MCP_PORT` falls back to
`OLD_MCP_PORT`). The variable is read when each configuration module is
imported: define it in the process environment, not in code.

## Logging

The framework emits structured JSON logs with `package` (always `kibo_fwk`),
`timestamp`, `level`, `message`, `logger`, code origin (`module`, `filename`,
`func`, `lineno`, `pathname`), request context (`request_id`, `session_id`,
`client_id`), `llm_usage` if attached, and `error_type`, `error_message`,
`stack_trace` on exceptions.

### From code

```python
from kibo_fwk.shared.logger import configure_kibo_logging, get_kibo_logger

configure_kibo_logging("WARNING")     # global for kibo_fwk.*
logger = get_kibo_logger("http")
logger.info("HTTP server starting")
```

To integrate with your application's standard `logging` (without the
framework's own handlers):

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

Human-readable format for development (access-log style lines, compact
tracebacks):

```python
from kibo_fwk.shared.logger import configure_human_logging
configure_human_logging(level="INFO")
```

```text
AUTH POST /invoke user=user@example.com ip=127.0.0.1
POST /invoke -> 200 (0.123s) client=web-app ip=127.0.0.1
```

### From the environment (recommended)

```bash
export KIBO_LOGGING_STANDARD=1     # the framework adds no handlers; it uses your app's
export KIBO_LOGGING_HUMAN=1        # human-readable format
export KIBO_LOGGING_JSON=1         # explicit JSON format
export KIBO_LOG_LEVEL=ERROR        # DEBUG | INFO | WARNING | ERROR | CRITICAL
uv run python examples/rest_server_example.py
```

Set these variables **before** importing or creating the app. To tune a single
submodule, combine them with `logging.getLogger("kibo_fwk.http.client").setLevel(...)`.

## What can go wrong

- **A variable has no effect**: check the exact prefix of the class (table
  above) and that no constructor argument overrides it.
- **`.env` is not read**: it is looked up in the working directory, not next to
  the Python file. In tests, use `settings_for(...)` so you do not depend on it.
- **`validation_alias` not defined on your own field**: `KiboSettings`
  requires an explicit alias; without one the field can only be set through the
  constructor.
- **Logs appear duplicated**: your app and the framework both have handlers;
  enable `KIBO_LOGGING_STANDARD=1` or call `use_standard_logging()`.
