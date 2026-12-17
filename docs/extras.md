# Extras

<!-- {% raw %} -->

Each extra is optional and installed with its bracket; if it is missing, the
framework raises an `ImportError` with the exact command. This chapter covers
local/Redis cache, observability and prompt management with Langfuse,
structured outputs with Instructor, and short- and long-term memory.

## Cache: local memory or Redis (`kibo_fwk.cache`)

```bash
uv add "kibo-fwk[cache]"
```

| Backend | Installation | Use |
|---|---|---|
| Memory (in-process) | included in `[cache]` | development, a single process |
| Redis | Redis server + `[cache]` | multiprocess, several instances |

### Use cases

```python
from kibo_fwk.cache import create_cache, cached

cache = create_cache(ttl=300)                                            # local
cache = create_cache(backend="redis", url="redis://localhost:6379", ttl=300)

await cache.set("key", {"data": "value"}, ttl=300)
result = await cache.get("key")          # dict or None
await cache.delete("key")
await cache.exists("key")                # bool
await cache.clear()


@cached(ttl=120)
async def get_answer(prompt: str) -> str:
    return await expensive_llm_call(prompt)
```

In a handler:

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

## Observability with Langfuse (`kibo_fwk.observability`)

```bash
uv add "kibo-fwk[langfuse]"
OPENAI_API_KEY=sk-... LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-... \
LANGFUSE_HOST=https://cloud.langfuse.com uv run python examples/langfuse_example.py
```

Recommended usage in a handler:

```python
from kibo_fwk import build_langfuse_runtime

lf_config, lf_close = build_langfuse_runtime(user_id=context.client_id,
                                             session_id=context.session_id)
try:
    result = await graph.ainvoke(..., config={**lf_config})
finally:
    lf_close()
```

If Langfuse is not installed or configured, the helpers do nothing
(`get_langfuse_callback`, `build_langfuse_config`, `build_langfuse_runtime`).
`build_trace_metadata` (in `kibo_fwk.schemas`) builds the trace metadata from
`AgentParams`.

## Versioned prompts with Langfuse (`kibo_fwk.prompts`)

Prompts are created and edited in the Langfuse UI, without deploying, and are
consumed with a local cache and an automatic fallback.

| Problem | Solution |
|---|---|
| Prompts embedded in the code | Edit in the UI without a deploy |
| No version control | Numbered versions + `production` label |
| Rolling back a bad prompt | Move the `production` label to an earlier version |
| Product wants to edit prompts | UI access without touching code |
| Experimenting with variants | Create v2, test, move the label |
| Model parameters alongside the prompt | *Config* JSON field (`model`, `temperature`…) |

```
Langfuse UI                          kibo_fwk
┌──────────────┐                  ┌───────────────┐
│ kibo/rag     │──── fetch ─────▶ │ PromptManager │
│ v1 (prod)    │     (cached)     │  ┌──────────┐ │
│ v2 (staging) │                  │  │ fallback │ │  ← if Langfuse fails
└──────────────┘                  └──┴──────────┴─┘
```

### API

| Method | Description |
|---|---|
| `pm.get(name, **vars)` | Text prompt compiled with variables → `str` |
| `pm.get_chat(name, **vars)` | Chat prompt → `[{"role": ..., "content": ...}]` |
| `pm.get_langchain_prompt(name)` | As a LangChain `PromptTemplate` |
| `pm.get_config(name)` | The prompt's *Config* JSON (model, temperature…) |
| `pm.register_fallback(name, tmpl)` | Local fallback |
| `get_prompt_manager()` | Global `PromptManager` instance |

### Use cases

```python
from kibo_fwk.prompts import PromptManager, PromptsConfig

pm = PromptManager(config=PromptsConfig(default_label="production", cache_ttl=300))
pm.register_fallback("kibo/rag-answer",
                     "Context: {{context}}\nQuestion: {{question}}\nAnswer:")

prompt = pm.get("kibo/rag-answer", question="Who created Python?",
                context="Python was created by Guido van Rossum in 1991.")
config = pm.get_config("kibo/rag-answer")     # {"model": "gpt-4o-mini", "temperature": 0.2, ...}

messages = pm.get_chat("kibo/system", agent_name="Kibo",
                       agent_role="pharmaceutical research", language="es",
                       user_message="Which medications are used for hypertension?")

prompt_v2 = pm.get("kibo/rag-answer", version=2, question="...", context="...")
staging = pm.get("kibo/rag-answer", label="staging", question="...", context="...")
```

With LangChain:

```python
from langchain_openai import ChatOpenAI

chain = pm.get_langchain_prompt("kibo/rag-answer") | ChatOpenAI(model="gpt-4o-mini")
result = await chain.ainvoke({"question": "...", "context": "..."})
```

In a handler, reading the model from the *Config*:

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

Example prompts to create in Langfuse (Prompts → New prompt):
`kibo/rag-answer` (text, variables `{{context}}` and `{{question}}`),
`kibo/system` (chat, `{{agent_name}}`, `{{agent_role}}`, `{{language}}`,
`{{user_message}}`) and `kibo/summarize` (text, `{{style}}`,
`{{max_words}}`, `{{text}}`).

```bash
LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-... LANGFUSE_HOST=https://... \
uv run python examples/prompts_example.py            # or --server for the REST one
```

## Structured outputs with Instructor (`kibo_fwk.instructor`)

```bash
uv add "kibo-fwk[instructor]"
OPENAI_API_KEY=sk-... uv run python examples/instructor_example.py
```

You define the Pydantic models (`response_model`) and the prompts; the framework
only speeds up the integration with `create_client`, `extract` and `extract_sync`.

```python
from pydantic import BaseModel
from kibo_fwk.instructor import create_client, extract


class City(BaseModel):
    name: str
    country: str
    population: int
    is_capital: bool


client = create_client()          # OpenAI by default
city = await extract(City, [{"role": "user", "content": "Paris is the capital of France, with about 2.1 million inhabitants"}],
                     client=client)
```

Request `POST /invoke` `{"input": {"text": "..."}}` → response with the schema
you define:

```json
{ "output": { "name": "Paris", "country": "France", "population": 2100000, "is_capital": true },
  "callback_events": [], "metadata": { "run_id": "...", "feedback_tokens": [] } }
```

### Client on top of LiteLLM and models from JSON Schema

When the product already routes models through LiteLLM (its own keys, `api_base`
and names), `create_litellm_client` avoids `from_provider`, which only
understands `"openai/..."` strings. The temperature and `max_retries` are
explicit, and the result carries the token usage of **all** attempts, failed
ones included, so you can bill for it.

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
result.value.model_dump(by_alias=True)   # original property names
result.usage.total_tokens, result.usage.attempts
```

`schema_model` accepts only a closed subset of JSON Schema (`object` root;
`type`, `properties`, `required`, `additionalProperties: false`, `items`,
`enum`, `title`, `description`, lengths, minimums and maximums) and rejects with
`SchemaNotSupportedError` (which names the rule in `.rule`) any `$ref`,
`pattern`, unknown keyword, a schema larger than 16 KB, more than 5 levels of
nesting or more than 100 properties (`SchemaLimits` lets you adjust them). It is
meant for schemas that arrive from outside the process.

## Memory: short and long (`kibo_fwk.memory`)

```bash
uv add "kibo-fwk[memory]"        # only needed for LongMemory (Mem0)
OPENAI_API_KEY=sk-... uv run python examples/memory_example.py
```

- **`ShortMemory`**: in memory per `session_id`, a circular buffer
  (`max_messages`) and an optional TTL; no external dependencies and always
  available in the core.
- **`LongMemory`**: persistent and semantic on top of `mem0ai`; async API
  (`add`, `search`, `get_all`, `delete`…). It implements `MemoryPort`, so you
  can swap it for another one.

```python
from kibo_fwk import ShortMemory, ShortMemoryConfig

memory = ShortMemory(config=ShortMemoryConfig(max_messages=200, ttl_seconds=3600))
memory.add(context.session_id, {"role": "user", "content": payload["prompt"]})
history = memory.get(context.session_id)
```

```python
from kibo_fwk import LongMemory

long_memory = LongMemory()
await long_memory.add("Ana likes coffee", user_id="ana@corp.com")
hits = await long_memory.search("what drink does she prefer?", user_id="ana@corp.com")
```

Reference: [Mem0 Python Quickstart](https://docs.mem0.ai/open-source/python-quickstart).

## What can go wrong

- **Redis refuses the connection**: check `KIBO_CACHE_URL` and that the
  instance supports the `namespace`; in development, go back to
  `backend="memory"`.
- **The prompt comes from the fallback even though Langfuse works**: the three
  `LANGFUSE_*` variables are missing or the prompt does not have the
  `production` label; use an explicit `label=` or `version=` to check.
- **You change the prompt in the UI and it does not show up**: `cache_ttl`
  (300 s by default).
- **`extract` returns a failed validation**: Instructor retries depending on
  the client; adjust `max_retries` or relax the model.
- **`LongMemory` fails on import**: `[memory]` is not installed; `ShortMemory`
  does not need it.

<!-- {% endraw %} -->
