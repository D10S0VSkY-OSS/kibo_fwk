# Konfiguration und Logging

Die gesamte Konfiguration des Frameworks ist mit `pydantic-settings` typisiert:
Jedes Modul hat seine eigene Klasse, jedes Feld seine Umgebungsvariable mit dem
Präfix `KIBO_*`, und alles lässt sich per Konstruktor, Umgebung, `.env` oder
Standardwert festlegen. Dieses Kapitel listet die Variablen auf und erklärt,
wie du das Logging steuerst.

HTTP-Header, die das Framework verwendet: `X-Kibo-Api-Key`,
`X-Kibo-Internal-Key`, `X-Kibo-Service-Key`, `X-Kibo-On-Behalf-Of`,
`X-Session-Id` und `X-Request-ID`.

## Rangfolge der Quellen

1. **Konstruktorargument**: `ServerLimits(invoke_timeout_s=60)`.
2. **Umgebungsvariable**: `KIBO_INVOKE_TIMEOUT_S=60`.
3. **`.env`-Datei** im Arbeitsverzeichnis.
4. **Standardwert** der Klasse.

Ein Limit von `0` deaktiviert es (zum Beispiel `KIBO_MAX_UPLOAD_TOTAL_MB=0`).

## Anwendungsfälle

### Settings eines Services

```python
from pydantic import Field

from kibo_fwk.settings import KiboSettings


class Settings(KiboSettings):
    port: int = Field(default=8000, validation_alias="ORDERS_PORT")
    bucket: str = Field(default="", validation_alias="ORDERS_BUCKET")
```

`KiboSettings` liest `.env`, ignoriert leere Variablen und unbekannte Keys und
verlangt explizite Aliase: Der Name der Variable ist Teil des Vertrags. In
Tests ignoriert `settings_for(Settings, port=9000)` (aus
`kibo_fwk.settings.testing`) die `.env` und nimmt Werte nach Feldname entgegen.

### HTTP-Server: `ServerLimits` (`KIBO_*`)

```python
from kibo_fwk import KiboFwkRestApp, ServerLimits

app = KiboFwkRestApp()                                          # liest Umgebung und .env
app = KiboFwkRestApp(limits=ServerLimits(invoke_timeout_s=60, batch_max_concurrency=4))
```

| Parameter | Standard | Variable | Beschreibung |
|---|---|---|---|
| `max_json_body_mb` | 4 | `KIBO_MAX_JSON_BODY_MB` | Maximale Größe des JSON-Bodys bei `/invoke`, `/stream`, `/batch` |
| `max_upload_file_mb` | 16 | `KIBO_MAX_UPLOAD_FILE_MB` | Maximale Größe pro Datei bei `/upload/{name}` |
| `max_upload_total_mb` | 64 | `KIBO_MAX_UPLOAD_TOTAL_MB` | Gesamtgröße pro Multipart-Request |
| `max_upload_files` | 8 | `KIBO_MAX_UPLOAD_FILES` | Dateien pro Request |
| `batch_inputs_limit` | 64 | `KIBO_BATCH_INPUTS_LIMIT` | Maximale Eingaben bei `/batch` |
| `batch_max_concurrency` | 8 | `KIBO_BATCH_MAX_CONCURRENCY` | Nebenläufigkeit pro Batch (Semaphor) |
| `upload_b64` | `True` | `KIBO_UPLOAD_B64` | `data_b64` in die Uploads aufnehmen |
| `upload_b64_max_mb` | 4 | `KIBO_UPLOAD_B64_MAX_MB` | Base64 erzeugen, wenn die Datei diese Größe nicht überschreitet |
| `upload_b64_small_max_mb` | 2 | `KIBO_UPLOAD_B64_SMALL_MAX_MB` | Base64 nur für kleine Dateien |
| `upload_strategy` | `tempfile` | `KIBO_UPLOAD_STRATEGY` | `memory` / `tempfile` / `stream` |
| `upload_chunk_size_kb` | 256 | `KIBO_UPLOAD_CHUNK_SIZE_KB` | Lesegröße pro Chunk |
| `upload_temp_dir` | `""` | `KIBO_UPLOAD_TEMP_DIR` | Temporäres Verzeichnis (Strategie `tempfile`) |
| `upload_spool_threshold_mb` | 8 | `KIBO_UPLOAD_SPOOL_THRESHOLD_MB` | Schwellwert für Spooling (reserviert) |
| `invoke_timeout_s` | 120 | `KIBO_INVOKE_TIMEOUT_S` | Weiches Timeout pro Aufruf |
| `stream_timeout_s` | 300 | `KIBO_STREAM_TIMEOUT_S` | Weiches Timeout der Streams |
| `log_payload_sizes` | `True` | `KIBO_LOG_PAYLOAD_SIZES` | Payload-Größen protokollieren |
| `reject_on_limit` | `True` | `KIBO_REJECT_ON_LIMIT` | Bei Überschreiten eines Limits mit 413/422 ablehnen |

### HTTP-Client: `HttpClientConfig` (`KIBO_CLIENT_*`)

| Parameter | Standard | Variable |
|---|---|---|
| `base_url` | `http://localhost:8080` | `KIBO_CLIENT_BASE_URL` |
| `api_key` | `""` | `KIBO_CLIENT_API_KEY` |
| `timeout` | `120.0` | `KIBO_CLIENT_TIMEOUT` |

```python
from kibo_fwk import KiboFwkRestClient, HttpClientConfig

async with KiboFwkRestClient(config=HttpClientConfig()) as client:
    result = await client.invoke({"prompt": "Hallo"})
```

### OAuth (`KIBO_OAUTH_*`)

`OAuthConfig` liest `KIBO_OAUTH_ENABLED`, `KIBO_OAUTH_MODE` (`azure`/`local`),
`KIBO_OAUTH_TENANT_ID`, `KIBO_OAUTH_AUTHORITY`, `KIBO_OAUTH_AUDIENCE`,
`KIBO_OAUTH_CLIENT_ID`, `KIBO_OAUTH_CLIENT_SECRET`, `KIBO_OAUTH_JWKS_TTL`,
`KIBO_OAUTH_SKEW`, `KIBO_OAUTH_REQUIRED` und `KIBO_OAUTH_LOCAL_ALLOW_EXPIRED`.

### Protokolle

| Klasse | Präfix | Wichtigste Felder |
|---|---|---|
| `A2AServerConfig` | `KIBO_A2A_` | `HOST` (127.0.0.1), `PORT` (8000), `RELOAD`, `SERVER`, `RUN_URL` |
| `A2AClientConfig` | `KIBO_A2A_CLIENT_` | `BASE_URL` (http://localhost:8000) |
| `McpServerConfig` | `KIBO_MCP_` | `TRANSPORT`, `HOST`, `PORT`, `SSE_PATH`, `MESSAGE_PATH`, `JSON_RESPONSE`, `STATELESS_HTTP`, `DEBUG`, `LOG_LEVEL`, `RELOAD`… |
| `McpClientConfig` | `KIBO_MCP_CLIENT_` | `URL`, `API_KEY` |
| `AguiServerConfig` | `KIBO_AGUI_` | `HOST`, `PORT`, `RELOAD`, `SERVER` |

Die Felder von `McpServerConfig` akzeptieren auch ihre `FASTMCP_*`-Entsprechungen
(`FASTMCP_PORT`, `FASTMCP_TRANSPORT`…), damit sie neben Tools aus dem
FastMCP-Ökosystem funktionieren.

### Extras

| Klasse | Präfix | Felder |
|---|---|---|
| `CacheConfig` | `KIBO_CACHE_` | `BACKEND` (`memory`/`redis`), `URL`, `NAMESPACE` (`kibo`), `TTL` |
| `ShortMemoryConfig` | `KIBO_MEMORY_` | `MAX_MESSAGES` (100), `TTL_SECONDS` |
| `PromptsConfig` | `LANGFUSE_*` / `KIBO_PROMPTS_` | `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `KIBO_PROMPTS_CACHE_TTL` (300), `KIBO_PROMPTS_DEFAULT_LABEL` (`production`) |
| `GuardrailsConfig` | `KIBO_GUARDRAILS_` | `MODEL` (`openai/gpt-4o-mini`), `BLOCKED_RESPONSE` |
| `ObservabilityConfig` | `LANGFUSE_*` | die drei von Langfuse |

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

### Beispiel-`.env`

```env
# HTTP-Server
KIBO_MAX_UPLOAD_FILE_MB=32
KIBO_INVOKE_TIMEOUT_S=60
KIBO_BATCH_MAX_CONCURRENCY=4

# HTTP-Client
KIBO_CLIENT_BASE_URL=http://my-server:8080
KIBO_CLIENT_API_KEY=sk-abc

# Cache und Memory
KIBO_CACHE_BACKEND=redis
KIBO_CACHE_URL=redis://redis:6379/0
KIBO_CACHE_TTL=600
KIBO_MEMORY_MAX_MESSAGES=200
KIBO_MEMORY_TTL_SECONDS=3600

# Langfuse (Observability und Prompts)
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

Empfehlungen: In der Entwicklung reichen die Standardwerte und eine `.env` mit
den Keys; in Produktion `KIBO_INVOKE_TIMEOUT_S=60..120` und
`KIBO_BATCH_MAX_CONCURRENCY=4..8`; bei großen Lasten (Bilder, Dokumente) erhöhst
du `KIBO_MAX_UPLOAD_*` und setzt `KIBO_UPLOAD_B64=false`; für Mobile oder HTTP/2
nimmst du `server="hypercorn"` und ein größeres `KIBO_STREAM_TIMEOUT_S`.

## Von einem anderen Variablenpräfix migrieren

Ein Deployment, dessen Variablen bereits ein anderes Präfix haben, muss sie
nicht auf einen Schlag umbenennen. Deklariere die alten Präfixe, durch Kommas
getrennt und in der Reihenfolge ihrer Priorität:

```bash
KIBO_LEGACY_ENV_PREFIXES=OLD_,LEGACY_
```

Jedes `KIBO_X` wird zuerst unter seinem Namen gesucht, danach als `OLD_X` und
`LEGACY_X`. Das gilt für Felder mit `env_choices(...)`, für `getenv_compat` und
für Konfigurationen mit `env_prefix` (`KIBO_MCP_PORT` fällt auf `OLD_MCP_PORT`
zurück). Die Variable wird beim Import jedes Konfigurationsmoduls gelesen:
Setze sie in der Umgebung des Prozesses, nicht im Code.

## Logging

Das Framework gibt strukturierte Logs als JSON aus, mit `package` (immer
`kibo_fwk`), `timestamp`, `level`, `message`, `logger`, der Herkunft im Code
(`module`, `filename`, `func`, `lineno`, `pathname`), dem Request-Kontext
(`request_id`, `session_id`, `client_id`), `llm_usage`, wenn es angehängt wird,
und `error_type`, `error_message`, `stack_trace` bei Exceptions.

### Im Code

```python
from kibo_fwk.shared.logger import configure_kibo_logging, get_kibo_logger

configure_kibo_logging("WARNING")     # global für kibo_fwk.*
logger = get_kibo_logger("http")
logger.info("HTTP server starting")
```

Um es in das Standard-`logging` deiner Anwendung zu integrieren (ohne eigene
Handler des Frameworks):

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

Menschenlesbares Format für die Entwicklung (Zeilen im Stil eines Access-Logs,
kompakte Traces):

```python
from kibo_fwk.shared.logger import configure_human_logging
configure_human_logging(level="INFO")
```

```text
AUTH POST /invoke user=user@example.com ip=127.0.0.1
POST /invoke -> 200 (0.123s) client=web-app ip=127.0.0.1
```

### Über die Umgebung (empfohlen)

```bash
export KIBO_LOGGING_STANDARD=1     # das Framework fügt keine Handler hinzu; nutzt die deiner App
export KIBO_LOGGING_HUMAN=1        # menschenlesbares Format
export KIBO_LOGGING_JSON=1         # explizites JSON-Format
export KIBO_LOG_LEVEL=ERROR        # DEBUG | INFO | WARNING | ERROR | CRITICAL
uv run python examples/rest_server_example.py
```

Setze diese Variablen **bevor** du die App importierst oder erstellst. Zum
Feintuning pro Submodul kombinierst du sie mit
`logging.getLogger("kibo_fwk.http.client").setLevel(...)`.

## Was schiefgehen kann

- **Eine Variable wirkt nicht**: Prüfe das genaue Präfix der Klasse (Tabelle
  oben) und ob kein Konstruktorargument sie überschreibt.
- **`.env` wird nicht gelesen**: Sie wird im Arbeitsverzeichnis gesucht, nicht
  neben der Python-Datei. In Tests nutzt du `settings_for(...)`, um nicht von
  ihr abzuhängen.
- **`validation_alias` bei einem eigenen Feld nicht definiert**: `KiboSettings`
  verlangt einen expliziten Alias; ohne ihn lässt sich das Feld nur per
  Konstruktor setzen.
- **Die Logs erscheinen doppelt**: Deine App und das Framework haben Handler;
  aktiviere `KIBO_LOGGING_STANDARD=1` oder rufe `use_standard_logging()` auf.
