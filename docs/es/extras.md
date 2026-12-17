# Extras

<!-- {% raw %} -->

Cada extra es opcional, se instala con su corchete y, si falta, el framework
levanta un `ImportError` con el comando exacto. Este capítulo recorre caché
local/Redis, observabilidad y gestión de prompts con Langfuse, salidas
estructuradas con Instructor y memoria corta y larga.

## Caché: memoria local o Redis (`kibo_fwk.cache`)

```bash
uv add "kibo-fwk[cache]"
```

| Backend | Instalación | Uso |
|---|---|---|
| Memoria (en proceso) | incluido en `[cache]` | desarrollo, un solo proceso |
| Redis | servidor Redis + `[cache]` | multiproceso, varias instancias |

### Casos de uso

```python
from kibo_fwk.cache import create_cache, cached

cache = create_cache(ttl=300)                                            # local
cache = create_cache(backend="redis", url="redis://localhost:6379", ttl=300)

await cache.set("key", {"data": "value"}, ttl=300)
result = await cache.get("key")          # dict o None
await cache.delete("key")
await cache.exists("key")                # bool
await cache.clear()


@cached(ttl=120)
async def get_answer(prompt: str) -> str:
    return await expensive_llm_call(prompt)
```

En un handler:

```python
@app.entrypoint
async def invoke(payload, context):
    prompt = payload.get("prompt", "")
    if (hit := await cache.get(prompt)) is not None:
        return hit
    result = await llm.ainvoke(prompt)
    await cache.set(prompt, result, ttl=300)
    return result
```

```bash
OPENAI_API_KEY=sk-... uv run python examples/cache_example.py
KIBO_CACHE_BACKEND=redis KIBO_CACHE_URL=redis://localhost:6379 \
OPENAI_API_KEY=sk-... uv run python examples/cache_example.py
```

## Observabilidad con Langfuse (`kibo_fwk.observability`)

```bash
uv add "kibo-fwk[langfuse]"
OPENAI_API_KEY=sk-... LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-... \
LANGFUSE_HOST=https://cloud.langfuse.com uv run python examples/langfuse_example.py
```

Uso recomendado en un handler:

```python
from kibo_fwk import build_langfuse_runtime

lf_config, lf_close = build_langfuse_runtime(user_id=context.client_id,
                                             session_id=context.session_id)
try:
    result = await graph.ainvoke(..., config={**lf_config})
finally:
    lf_close()
```

Si Langfuse no está instalado o configurado, los helpers no hacen nada
(`get_langfuse_callback`, `build_langfuse_config`, `build_langfuse_runtime`).
`build_trace_metadata` (en `kibo_fwk.schemas`) compone la metadata de traza a
partir de `AgentParams`.

## Prompts versionados con Langfuse (`kibo_fwk.prompts`)

Los prompts se crean y editan en la UI de Langfuse, sin desplegar, y se
consumen con caché local y fallback automático.

| Problema | Solución |
|---|---|
| Prompts incrustados en el código | Editar en la UI sin deploy |
| Sin control de versiones | Versiones numeradas + label `production` |
| Revertir un prompt malo | Mover el label `production` a una versión anterior |
| Producto quiere editar prompts | Acceso a la UI sin tocar código |
| Experimentar con variantes | Crear v2, probar, mover el label |
| Parámetros de modelo junto al prompt | Campo *Config* JSON (`model`, `temperature`…) |

```
Langfuse UI                          kibo_fwk
┌──────────────┐                  ┌───────────────┐
│ kibo/rag     │──── fetch ─────▶ │ PromptManager │
│ v1 (prod)    │    (cacheado)    │  ┌──────────┐ │
│ v2 (staging) │                  │  │ fallback │ │  ← si Langfuse falla
└──────────────┘                  └──┴──────────┴─┘
```

### API

| Método | Descripción |
|---|---|
| `pm.get(name, **vars)` | Prompt de texto compilado con variables → `str` |
| `pm.get_chat(name, **vars)` | Prompt de chat → `[{"role": ..., "content": ...}]` |
| `pm.get_langchain_prompt(name)` | Como `PromptTemplate` de LangChain |
| `pm.get_config(name)` | JSON *Config* del prompt (modelo, temperatura…) |
| `pm.register_fallback(name, tmpl)` | Fallback local |
| `get_prompt_manager()` | Instancia global de `PromptManager` |

### Casos de uso

```python
from kibo_fwk.prompts import PromptManager, PromptsConfig

pm = PromptManager(config=PromptsConfig(default_label="production", cache_ttl=300))
pm.register_fallback("kibo/rag-answer",
                     "Context: {{context}}\nQuestion: {{question}}\nAnswer:")

prompt = pm.get("kibo/rag-answer", question="¿Quién creó Python?",
                context="Python lo creó Guido van Rossum en 1991.")
config = pm.get_config("kibo/rag-answer")     # {"model": "gpt-4o-mini", "temperature": 0.2, ...}

messages = pm.get_chat("kibo/system", agent_name="Kibo",
                       agent_role="investigación farmacéutica", language="es",
                       user_message="¿Qué medicamentos se usan para la hipertensión?")

prompt_v2 = pm.get("kibo/rag-answer", version=2, question="...", context="...")
staging = pm.get("kibo/rag-answer", label="staging", question="...", context="...")
```

Con LangChain:

```python
from langchain_openai import ChatOpenAI

chain = pm.get_langchain_prompt("kibo/rag-answer") | ChatOpenAI(model="gpt-4o-mini")
result = await chain.ainvoke({"question": "...", "context": "..."})
```

En un handler, leyendo el modelo del *Config*:

```python
@app.entrypoint
async def invoke(payload, context):
    prompt = pm.get("kibo/rag-answer", question=payload["question"],
                    context=payload.get("context", ""))
    config = pm.get_config("kibo/rag-answer")
    llm = ChatOpenAI(model=config.get("model", "gpt-4o-mini"),
                     temperature=config.get("temperature", 0.2))
    return {"response": (await llm.ainvoke(prompt)).content}
```

Prompts de ejemplo para crear en Langfuse (Prompts → New prompt):
`kibo/rag-answer` (texto, variables `{{context}}` y `{{question}}`),
`kibo/system` (chat, `{{agent_name}}`, `{{agent_role}}`, `{{language}}`,
`{{user_message}}`) y `kibo/summarize` (texto, `{{style}}`,
`{{max_words}}`, `{{text}}`).

```bash
LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-... LANGFUSE_HOST=https://... \
uv run python examples/prompts_example.py            # o --server para el REST
```

## Salidas estructuradas con Instructor (`kibo_fwk.instructor`)

```bash
uv add "kibo-fwk[instructor]"
OPENAI_API_KEY=sk-... uv run python examples/instructor_example.py
```

Tú defines los modelos Pydantic (`response_model`) y los prompts; el framework
solo acelera la integración con `create_client`, `extract` y `extract_sync`.

```python
from pydantic import BaseModel
from kibo_fwk.instructor import create_client, extract


class City(BaseModel):
    name: str
    country: str
    population: int
    is_capital: bool


client = create_client()          # OpenAI por defecto
city = await extract(City, [{"role": "user", "content": "París es la capital de Francia, con unos 2,1 millones de habitantes"}],
                     client=client)
```

Request `POST /invoke` `{"input": {"text": "..."}}` → response con el schema
que definas:

```json
{ "output": { "name": "Paris", "country": "France", "population": 2100000, "is_capital": true },
  "callback_events": [], "metadata": { "run_id": "...", "feedback_tokens": [] } }
```

### Cliente sobre LiteLLM y modelos desde JSON Schema

Cuando el producto ya enruta los modelos por LiteLLM (claves, `api_base` y nombres propios),
`create_litellm_client` evita `from_provider`, que solo entiende cadenas `"openai/..."`. La
temperatura y `max_retries` son explícitos y el resultado trae el uso de tokens de **todos**
los intentos, también los fallidos, para poder facturarlo.

```python
from kibo_fwk.instructor import create_litellm_client, schema_model

Invoice = schema_model(
    {
        "type": "object",
        "properties": {"number": {"type": "string"}, "total": {"type": "number"}},
        "required": ["number", "total"],
        "additionalProperties": False,
    }
)
client = create_litellm_client(model="bedrock/...", temperature=0, max_retries=2, api_key=key)
result = await client.extract(Invoice, messages)
result.value.model_dump(by_alias=True)   # nombres originales de las propiedades
result.usage.total_tokens, result.usage.attempts
```

`schema_model` acepta solo un subconjunto cerrado de JSON Schema (raíz `object`; `type`,
`properties`, `required`, `additionalProperties: false`, `items`, `enum`, `title`,
`description`, longitudes, mínimos y máximos) y rechaza con `SchemaNotSupportedError` (que
nombra la regla en `.rule`) los `$ref`, `pattern`, cualquier palabra clave desconocida, un
esquema de más de 16 KB, más de 5 niveles de anidamiento o más de 100 propiedades
(`SchemaLimits` permite ajustarlos). Pensado para esquemas que llegan de fuera del proceso.

## Memoria: corta y larga (`kibo_fwk.memory`)

```bash
uv add "kibo-fwk[memory]"        # solo necesario para LongMemory (Mem0)
OPENAI_API_KEY=sk-... uv run python examples/memory_example.py
```

- **`ShortMemory`**: en memoria por `session_id`, búfer circular
  (`max_messages`) y TTL opcional; sin dependencias externas y siempre
  disponible en el core.
- **`LongMemory`**: persistente y semántica sobre `mem0ai`; API async
  (`add`, `search`, `get_all`, `delete`…). Implementa `MemoryPort`, así que
  puedes sustituirla por otra.

```python
from kibo_fwk import ShortMemory, ShortMemoryConfig

memory = ShortMemory(config=ShortMemoryConfig(max_messages=200, ttl_seconds=3600))
memory.add(context.session_id, {"role": "user", "content": payload["prompt"]})
history = memory.get(context.session_id)
```

```python
from kibo_fwk import LongMemory

long_memory = LongMemory()
await long_memory.add("A Ana le gusta el café", user_id="ana@corp.com")
hits = await long_memory.search("¿qué bebida prefiere?", user_id="ana@corp.com")
```

Referencia: [Mem0 Python Quickstart](https://docs.mem0.ai/open-source/python-quickstart).

## Qué puede fallar

- **Redis rechaza la conexión**: revisa `KIBO_CACHE_URL` y que la instancia
  admita el `namespace`; en desarrollo vuelve a `backend="memory"`.
- **El prompt sale del fallback aunque Langfuse funciona**: faltan las tres
  variables `LANGFUSE_*` o el prompt no tiene el label `production`; usa
  `label=` o `version=` explícitos para comprobarlo.
- **Cambias el prompt en la UI y no se ve**: `cache_ttl` (300 s por defecto).
- **`extract` devuelve validación fallida**: Instructor reintenta según el
  cliente; ajusta `max_retries` o relaja el modelo.
- **`LongMemory` falla al importar**: `[memory]` no está instalado; el
  `ShortMemory` no lo necesita.

<!-- {% endraw %} -->
