# Extras

<!-- {% raw %} -->

Jedes Extra ist optional und wird mit seiner eckigen Klammer installiert; fehlt
es, löst das Framework einen `ImportError` mit dem genauen Befehl aus. Dieses
Kapitel behandelt lokalen Cache bzw. Redis, Observability und Prompt-Verwaltung
mit Langfuse, strukturierte Ausgaben mit Instructor sowie Kurz- und
Langzeitgedächtnis.

## Cache: lokaler Speicher oder Redis (`kibo_fwk.cache`)

```bash
uv add "kibo-fwk[cache]"
```

| Backend | Installation | Verwendung |
|---|---|---|
| Speicher (im Prozess) | in `[cache]` enthalten | Entwicklung, ein einzelner Prozess |
| Redis | Redis-Server + `[cache]` | mehrere Prozesse, mehrere Instanzen |

### Anwendungsfälle

```python
from kibo_fwk.cache import create_cache, cached

cache = create_cache(ttl=300)                                            # lokal
cache = create_cache(backend="redis", url="redis://localhost:6379", ttl=300)

await cache.set("key", {"data": "value"}, ttl=300)
result = await cache.get("key")          # dict oder None
await cache.delete("key")
await cache.exists("key")                # bool
await cache.clear()


@cached(ttl=120)
async def get_answer(prompt: str) -> str:
    return await expensive_llm_call(prompt)
```

In einem Handler:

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

## Observability mit Langfuse (`kibo_fwk.observability`)

```bash
uv add "kibo-fwk[langfuse]"
OPENAI_API_KEY=sk-... LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-... \
LANGFUSE_HOST=https://cloud.langfuse.com uv run python examples/langfuse_example.py
```

Empfohlene Verwendung in einem Handler:

```python
from kibo_fwk import build_langfuse_runtime

lf_config, lf_close = build_langfuse_runtime(user_id=context.client_id,
                                             session_id=context.session_id)
try:
    result = await graph.ainvoke(..., config={**lf_config})
finally:
    lf_close()
```

Ist Langfuse nicht installiert oder nicht konfiguriert, tun die Helper nichts
(`get_langfuse_callback`, `build_langfuse_config`, `build_langfuse_runtime`).
`build_trace_metadata` (in `kibo_fwk.schemas`) stellt die Trace-Metadaten aus
`AgentParams` zusammen.

## Versionierte Prompts mit Langfuse (`kibo_fwk.prompts`)

Prompts werden in der Langfuse-UI ohne Deployment erstellt und bearbeitet und
mit lokalem Cache und automatischem Fallback verwendet.

| Problem | Lösung |
|---|---|
| Prompts im Code eingebettet | In der UI bearbeiten, ohne Deploy |
| Keine Versionskontrolle | Nummerierte Versionen + Label `production` |
| Einen schlechten Prompt zurücknehmen | Das Label `production` auf eine frühere Version verschieben |
| Das Produktteam will Prompts bearbeiten | Zugriff auf die UI, ohne Code anzufassen |
| Mit Varianten experimentieren | v2 anlegen, testen, das Label verschieben |
| Modellparameter zusammen mit dem Prompt | JSON-Feld *Config* (`model`, `temperature`…) |

```
Langfuse UI                          kibo_fwk
┌──────────────┐                  ┌───────────────┐
│ kibo/rag     │──── fetch ─────▶ │ PromptManager │
│ v1 (prod)    │    (gecacht)     │  ┌──────────┐ │
│ v2 (staging) │                  │  │ fallback │ │  ← wenn Langfuse ausfällt
└──────────────┘                  └──┴──────────┴─┘
```

### API

| Methode | Beschreibung |
|---|---|
| `pm.get(name, **vars)` | Text-Prompt, mit Variablen kompiliert → `str` |
| `pm.get_chat(name, **vars)` | Chat-Prompt → `[{"role": ..., "content": ...}]` |
| `pm.get_langchain_prompt(name)` | Als LangChain-`PromptTemplate` |
| `pm.get_config(name)` | JSON *Config* des Prompts (Modell, Temperatur…) |
| `pm.register_fallback(name, tmpl)` | Lokaler Fallback |
| `get_prompt_manager()` | Globale Instanz von `PromptManager` |

### Anwendungsfälle

```python
from kibo_fwk.prompts import PromptManager, PromptsConfig

pm = PromptManager(config=PromptsConfig(default_label="production", cache_ttl=300))
pm.register_fallback("kibo/rag-answer",
                     "Context: {{context}}\nQuestion: {{question}}\nAnswer:")

prompt = pm.get("kibo/rag-answer", question="Wer hat Python erschaffen?",
                context="Python wurde 1991 von Guido van Rossum entwickelt.")
config = pm.get_config("kibo/rag-answer")     # {"model": "gpt-4o-mini", "temperature": 0.2, ...}

messages = pm.get_chat("kibo/system", agent_name="Kibo",
                       agent_role="pharmazeutische Forschung", language="es",
                       user_message="Welche Medikamente werden bei Bluthochdruck eingesetzt?")

prompt_v2 = pm.get("kibo/rag-answer", version=2, question="...", context="...")
staging = pm.get("kibo/rag-answer", label="staging", question="...", context="...")
```

Mit LangChain:

```python
from langchain_openai import ChatOpenAI

chain = pm.get_langchain_prompt("kibo/rag-answer") | ChatOpenAI(model="gpt-4o-mini")
result = await chain.ainvoke({"question": "...", "context": "..."})
```

In einem Handler, mit dem Modell aus der *Config*:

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

Beispiel-Prompts, die du in Langfuse anlegen kannst (Prompts → New prompt):
`kibo/rag-answer` (Text, Variablen `{{context}}` und `{{question}}`),
`kibo/system` (Chat, `{{agent_name}}`, `{{agent_role}}`, `{{language}}`,
`{{user_message}}`) und `kibo/summarize` (Text, `{{style}}`,
`{{max_words}}`, `{{text}}`).

```bash
LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-... LANGFUSE_HOST=https://... \
uv run python examples/prompts_example.py            # oder --server für das REST
```

## Strukturierte Ausgaben mit Instructor (`kibo_fwk.instructor`)

```bash
uv add "kibo-fwk[instructor]"
OPENAI_API_KEY=sk-... uv run python examples/instructor_example.py
```

Du definierst die Pydantic-Modelle (`response_model`) und die Prompts; das
Framework beschleunigt nur die Integration mit `create_client`, `extract` und
`extract_sync`.

```python
from pydantic import BaseModel
from kibo_fwk.instructor import create_client, extract


class City(BaseModel):
    name: str
    country: str
    population: int
    is_capital: bool


client = create_client()          # standardmäßig OpenAI
city = await extract(City, [{"role": "user", "content": "Paris ist die Hauptstadt Frankreichs und hat rund 2,1 Millionen Einwohner"}],
                     client=client)
```

Request `POST /invoke` `{"input": {"text": "..."}}` → Response mit dem Schema,
das du definierst:

```json
{ "output": { "name": "Paris", "country": "France", "population": 2100000, "is_capital": true },
  "callback_events": [], "metadata": { "run_id": "...", "feedback_tokens": [] } }
```

### Client auf LiteLLM und Modelle aus JSON Schema

Wenn das Produkt die Modelle bereits über LiteLLM routet (Keys, `api_base` und
eigene Namen), vermeidet `create_litellm_client` `from_provider`, das nur
Strings der Form `"openai/..."` versteht. Temperatur und `max_retries` sind
explizit, und das Ergebnis enthält den Token-Verbrauch **aller** Versuche, auch
der fehlgeschlagenen, damit er abgerechnet werden kann.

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
result.value.model_dump(by_alias=True)   # ursprüngliche Namen der Properties
result.usage.total_tokens, result.usage.attempts
```

`schema_model` akzeptiert nur eine geschlossene Teilmenge von JSON Schema (Wurzel
`object`; `type`, `properties`, `required`, `additionalProperties: false`,
`items`, `enum`, `title`, `description`, Längen, Minima und Maxima) und lehnt mit
`SchemaNotSupportedError` (der die Regel in `.rule` nennt) `$ref`, `pattern`,
jedes unbekannte Schlüsselwort, ein Schema von mehr als 16 KB, mehr als 5
Verschachtelungsebenen oder mehr als 100 Properties ab (`SchemaLimits` erlaubt,
sie anzupassen). Gedacht für Schemas, die von außerhalb des Prozesses kommen.

## Memory: kurz und lang (`kibo_fwk.memory`)

```bash
uv add "kibo-fwk[memory]"        # nur für LongMemory (Mem0) nötig
OPENAI_API_KEY=sk-... uv run python examples/memory_example.py
```

- **`ShortMemory`**: im Arbeitsspeicher pro `session_id`, Ringpuffer
  (`max_messages`) und optionales TTL; ohne externe Abhängigkeiten und im Core
  immer verfügbar.
- **`LongMemory`**: persistent und semantisch auf Basis von `mem0ai`; async-API
  (`add`, `search`, `get_all`, `delete`…). Sie implementiert `MemoryPort`, du
  kannst sie also durch eine andere ersetzen.

```python
from kibo_fwk import ShortMemory, ShortMemoryConfig

memory = ShortMemory(config=ShortMemoryConfig(max_messages=200, ttl_seconds=3600))
memory.add(context.session_id, {"role": "user", "content": payload["prompt"]})
history = memory.get(context.session_id)
```

```python
from kibo_fwk import LongMemory

long_memory = LongMemory()
await long_memory.add("Ana trinkt gern Kaffee", user_id="ana@corp.com")
hits = await long_memory.search("Welches Getränk bevorzugt sie?", user_id="ana@corp.com")
```

Referenz: [Mem0 Python Quickstart](https://docs.mem0.ai/open-source/python-quickstart).

## Was schiefgehen kann

- **Redis lehnt die Verbindung ab**: Prüfe `KIBO_CACHE_URL` und ob die Instanz
  den `namespace` unterstützt; in der Entwicklung wechselst du zurück auf
  `backend="memory"`.
- **Der Prompt kommt aus dem Fallback, obwohl Langfuse funktioniert**: Die drei
  Variablen `LANGFUSE_*` fehlen oder der Prompt hat nicht das Label
  `production`; mit explizitem `label=` oder `version=` kannst du das prüfen.
- **Du änderst den Prompt in der UI und siehst nichts**: `cache_ttl` (standardmäßig
  300 s).
- **`extract` liefert eine fehlgeschlagene Validierung**: Instructor versucht es
  je nach Client erneut; passe `max_retries` an oder lockere das Modell.
- **`LongMemory` schlägt beim Import fehl**: `[memory]` ist nicht installiert;
  `ShortMemory` braucht es nicht.

<!-- {% endraw %} -->
