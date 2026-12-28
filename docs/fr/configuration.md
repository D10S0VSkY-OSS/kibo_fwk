# Configuration et logging

Toute la configuration du framework est typée avec `pydantic-settings` : chaque
module a sa classe, chaque champ sa variable d'environnement préfixée par
`KIBO_*`, et tout peut être fixé par le constructeur, l'environnement, `.env`
ou la valeur par défaut. Ce chapitre liste les variables et explique comment
contrôler le logging.

En-têtes HTTP utilisés par le framework : `X-Kibo-Api-Key`,
`X-Kibo-Internal-Key`, `X-Kibo-Service-Key`, `X-Kibo-On-Behalf-Of`,
`X-Session-Id` et `X-Request-ID`.

## Priorité des sources

1. **Argument du constructeur** : `ServerLimits(invoke_timeout_s=60)`.
2. **Variable d'environnement** : `KIBO_INVOKE_TIMEOUT_S=60`.
3. **Fichier `.env`** dans le répertoire de travail.
4. **Valeur par défaut** de la classe.

Une limite à `0` la désactive (par exemple `KIBO_MAX_UPLOAD_TOTAL_MB=0`).

## Cas d'usage

### Settings d'un service

```python
from pydantic import Field

from kibo_fwk.settings import KiboSettings


class Settings(KiboSettings):
    port: int = Field(default=8000, validation_alias="ORDERS_PORT")
    bucket: str = Field(default="", validation_alias="ORDERS_BUCKET")
```

`KiboSettings` lit `.env`, ignore les variables vides et les clés inconnues, et
exige des alias explicites : le nom de la variable fait partie du contrat. Dans
les tests, `settings_for(Settings, port=9000)` (de `kibo_fwk.settings.testing`)
ignore `.env` et reçoit les valeurs par nom de champ.

### Serveur HTTP : `ServerLimits` (`KIBO_*`)

```python
from kibo_fwk import KiboFwkRestApp, ServerLimits

app = KiboFwkRestApp()                                          # lit l'environnement et .env
app = KiboFwkRestApp(limits=ServerLimits(invoke_timeout_s=60, batch_max_concurrency=4))
```

| Paramètre | Par défaut | Variable | Description |
|---|---|---|---|
| `max_json_body_mb` | 4 | `KIBO_MAX_JSON_BODY_MB` | Taille maximale du body JSON sur `/invoke`, `/stream`, `/batch` |
| `max_upload_file_mb` | 16 | `KIBO_MAX_UPLOAD_FILE_MB` | Taille maximale par fichier sur `/upload/{name}` |
| `max_upload_total_mb` | 64 | `KIBO_MAX_UPLOAD_TOTAL_MB` | Taille totale par requête multipart |
| `max_upload_files` | 8 | `KIBO_MAX_UPLOAD_FILES` | Fichiers par requête |
| `batch_inputs_limit` | 64 | `KIBO_BATCH_INPUTS_LIMIT` | Nombre maximal d'entrées sur `/batch` |
| `batch_max_concurrency` | 8 | `KIBO_BATCH_MAX_CONCURRENCY` | Concurrence par batch (sémaphore) |
| `upload_b64` | `True` | `KIBO_UPLOAD_B64` | Inclure `data_b64` dans les uploads |
| `upload_b64_max_mb` | 4 | `KIBO_UPLOAD_B64_MAX_MB` | Générer le base64 si le fichier ne dépasse pas cette taille |
| `upload_b64_small_max_mb` | 2 | `KIBO_UPLOAD_B64_SMALL_MAX_MB` | Base64 uniquement pour les petits fichiers |
| `upload_strategy` | `tempfile` | `KIBO_UPLOAD_STRATEGY` | `memory` / `tempfile` / `stream` |
| `upload_chunk_size_kb` | 256 | `KIBO_UPLOAD_CHUNK_SIZE_KB` | Taille de lecture par chunk |
| `upload_temp_dir` | `""` | `KIBO_UPLOAD_TEMP_DIR` | Répertoire temporaire (stratégie `tempfile`) |
| `upload_spool_threshold_mb` | 8 | `KIBO_UPLOAD_SPOOL_THRESHOLD_MB` | Seuil de spooling (réservé) |
| `invoke_timeout_s` | 120 | `KIBO_INVOKE_TIMEOUT_S` | Timeout souple par invocation |
| `stream_timeout_s` | 300 | `KIBO_STREAM_TIMEOUT_S` | Timeout souple des streams |
| `log_payload_sizes` | `True` | `KIBO_LOG_PAYLOAD_SIZES` | Journaliser la taille des payloads |
| `reject_on_limit` | `True` | `KIBO_REJECT_ON_LIMIT` | Rejeter avec 413/422 quand une limite est dépassée |

### Client HTTP : `HttpClientConfig` (`KIBO_CLIENT_*`)

| Paramètre | Par défaut | Variable |
|---|---|---|
| `base_url` | `http://localhost:8080` | `KIBO_CLIENT_BASE_URL` |
| `api_key` | `""` | `KIBO_CLIENT_API_KEY` |
| `timeout` | `120.0` | `KIBO_CLIENT_TIMEOUT` |

```python
from kibo_fwk import KiboFwkRestClient, HttpClientConfig

async with KiboFwkRestClient(config=HttpClientConfig()) as client:
    result = await client.invoke({"prompt": "Bonjour"})
```

### OAuth (`KIBO_OAUTH_*`)

`OAuthConfig` lit `KIBO_OAUTH_ENABLED`, `KIBO_OAUTH_MODE` (`azure`/`local`),
`KIBO_OAUTH_TENANT_ID`, `KIBO_OAUTH_AUTHORITY`, `KIBO_OAUTH_AUDIENCE`,
`KIBO_OAUTH_CLIENT_ID`, `KIBO_OAUTH_CLIENT_SECRET`, `KIBO_OAUTH_JWKS_TTL`,
`KIBO_OAUTH_SKEW`, `KIBO_OAUTH_REQUIRED` et `KIBO_OAUTH_LOCAL_ALLOW_EXPIRED`.

### Protocoles

| Classe | Préfixe | Champs principaux |
|---|---|---|
| `A2AServerConfig` | `KIBO_A2A_` | `HOST` (127.0.0.1), `PORT` (8000), `RELOAD`, `SERVER`, `RUN_URL` |
| `A2AClientConfig` | `KIBO_A2A_CLIENT_` | `BASE_URL` (http://localhost:8000) |
| `McpServerConfig` | `KIBO_MCP_` | `TRANSPORT`, `HOST`, `PORT`, `SSE_PATH`, `MESSAGE_PATH`, `JSON_RESPONSE`, `STATELESS_HTTP`, `DEBUG`, `LOG_LEVEL`, `RELOAD`… |
| `McpClientConfig` | `KIBO_MCP_CLIENT_` | `URL`, `API_KEY` |
| `AguiServerConfig` | `KIBO_AGUI_` | `HOST`, `PORT`, `RELOAD`, `SERVER` |

Les champs de `McpServerConfig` acceptent aussi leurs équivalents
`FASTMCP_*` (`FASTMCP_PORT`, `FASTMCP_TRANSPORT`…) pour cohabiter avec les
outils de l'écosystème FastMCP.

### Extras

| Classe | Préfixe | Champs |
|---|---|---|
| `CacheConfig` | `KIBO_CACHE_` | `BACKEND` (`memory`/`redis`), `URL`, `NAMESPACE` (`kibo`), `TTL` |
| `ShortMemoryConfig` | `KIBO_MEMORY_` | `MAX_MESSAGES` (100), `TTL_SECONDS` |
| `PromptsConfig` | `LANGFUSE_*` / `KIBO_PROMPTS_` | `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `KIBO_PROMPTS_CACHE_TTL` (300), `KIBO_PROMPTS_DEFAULT_LABEL` (`production`) |
| `GuardrailsConfig` | `KIBO_GUARDRAILS_` | `MODEL` (`openai/gpt-4o-mini`), `BLOCKED_RESPONSE` |
| `ObservabilityConfig` | `LANGFUSE_*` | les trois variables Langfuse |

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

### Exemple de `.env`

```env
# Serveur HTTP
KIBO_MAX_UPLOAD_FILE_MB=32
KIBO_INVOKE_TIMEOUT_S=60
KIBO_BATCH_MAX_CONCURRENCY=4

# Client HTTP
KIBO_CLIENT_BASE_URL=http://my-server:8080
KIBO_CLIENT_API_KEY=sk-abc

# Cache et mémoire
KIBO_CACHE_BACKEND=redis
KIBO_CACHE_URL=redis://redis:6379/0
KIBO_CACHE_TTL=600
KIBO_MEMORY_MAX_MESSAGES=200
KIBO_MEMORY_TTL_SECONDS=3600

# Langfuse (observabilité et prompts)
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

Recommandations : en développement, gardez les valeurs par défaut et un `.env`
avec les clés ; en production, `KIBO_INVOKE_TIMEOUT_S=60..120` et
`KIBO_BATCH_MAX_CONCURRENCY=4..8` ; avec de gros volumes (images, documents),
augmentez `KIBO_MAX_UPLOAD_*` et mettez `KIBO_UPLOAD_B64=false` ; pour le
mobile ou HTTP/2, utilisez `server="hypercorn"` et un `KIBO_STREAM_TIMEOUT_S`
plus élevé.

## Migrer depuis un autre préfixe de variables

Un déploiement dont les variables portent déjà un autre préfixe n'a pas besoin
de toutes les renommer d'un coup. Déclarez les préfixes hérités, séparés par
des virgules et par ordre de préférence :

```bash
KIBO_LEGACY_ENV_PREFIXES=OLD_,LEGACY_
```

Chaque `KIBO_X` est d'abord cherchée sous son nom, puis sous `OLD_X` et
`LEGACY_X`. Cela vaut pour les champs avec `env_choices(...)`, pour
`getenv_compat` et pour les configurations avec `env_prefix` (`KIBO_MCP_PORT`
se rabat sur `OLD_MCP_PORT`). La variable est lue à l'import de chaque module de
configuration : définissez-la dans l'environnement du processus, pas dans le
code.

## Logging

Le framework émet des logs structurés en JSON avec `package` (toujours
`kibo_fwk`), `timestamp`, `level`, `message`, `logger`, l'origine dans le code
(`module`, `filename`, `func`, `lineno`, `pathname`), le contexte de la requête
(`request_id`, `session_id`, `client_id`), `llm_usage` s'il est joint, et
`error_type`, `error_message`, `stack_trace` pour les exceptions.

### Depuis le code

```python
from kibo_fwk.shared.logger import configure_kibo_logging, get_kibo_logger

configure_kibo_logging("WARNING")     # global pour kibo_fwk.*
logger = get_kibo_logger("http")
logger.info("HTTP server starting")
```

Pour l'intégrer au `logging` standard de votre application (sans handlers
propres au framework) :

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

Format lisible pour le développement (lignes de type access-log, traces
compactes) :

```python
from kibo_fwk.shared.logger import configure_human_logging
configure_human_logging(level="INFO")
```

```text
AUTH POST /invoke user=user@example.com ip=127.0.0.1
POST /invoke -> 200 (0.123s) client=web-app ip=127.0.0.1
```

### Depuis l'environnement (recommandé)

```bash
export KIBO_LOGGING_STANDARD=1     # le framework n'ajoute pas de handlers ; il utilise ceux de votre app
export KIBO_LOGGING_HUMAN=1        # format lisible
export KIBO_LOGGING_JSON=1         # format JSON explicite
export KIBO_LOG_LEVEL=ERROR        # DEBUG | INFO | WARNING | ERROR | CRITICAL
uv run python examples/rest_server_example.py
```

Définissez ces variables **avant** d'importer ou de créer l'app. Pour affiner
par sous-module, combinez avec `logging.getLogger("kibo_fwk.http.client").setLevel(...)`.

## Ce qui peut échouer

- **Une variable est sans effet** : vérifiez le préfixe exact de la classe
  (tableau ci-dessus) et qu'aucun argument de constructeur ne la masque.
- **`.env` n'est pas lu** : il est cherché dans le répertoire de travail, pas à
  côté du fichier Python. Dans les tests, utilisez `settings_for(...)` pour ne
  pas en dépendre.
- **`validation_alias` non défini sur un champ à vous** : `KiboSettings`
  exige un alias explicite ; sans lui, le champ ne peut être fixé que par le
  constructeur.
- **Les logs sont dupliqués** : votre app et le framework ont chacun des
  handlers ; activez `KIBO_LOGGING_STANDARD=1` ou appelez `use_standard_logging()`.
