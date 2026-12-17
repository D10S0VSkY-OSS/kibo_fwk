# Extras

<!-- {% raw %} -->

Cada extra é opcional, é instalado com seu colchete e, se estiver faltando, o framework
lança um `ImportError` com o comando exato. Este capítulo percorre cache
local/Redis, observabilidade e gestão de prompts com Langfuse, saídas
estruturadas com Instructor e memória curta e longa.

## Cache: memória local ou Redis (`kibo_fwk.cache`)

```bash
uv add "kibo-fwk[cache]"
```

| Backend | Instalação | Uso |
|---|---|---|
| Memória (em processo) | incluído em `[cache]` | desenvolvimento, um único processo |
| Redis | servidor Redis + `[cache]` | multiprocesso, várias instâncias |

### Casos de uso

```python
from kibo_fwk.cache import create_cache, cached

cache = create_cache(ttl=300)                                            # local
cache = create_cache(backend="redis", url="redis://localhost:6379", ttl=300)

await cache.set("key", {"data": "value"}, ttl=300)
result = await cache.get("key")          # dict ou None
await cache.delete("key")
await cache.exists("key")                # bool
await cache.clear()


@cached(ttl=120)
async def get_answer(prompt: str) -> str:
    return await expensive_llm_call(prompt)
```

Em um handler:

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

## Observabilidade com Langfuse (`kibo_fwk.observability`)

```bash
uv add "kibo-fwk[langfuse]"
OPENAI_API_KEY=sk-... LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-... \
LANGFUSE_HOST=https://cloud.langfuse.com uv run python examples/langfuse_example.py
```

Uso recomendado em um handler:

```python
from kibo_fwk import build_langfuse_runtime

lf_config, lf_close = build_langfuse_runtime(user_id=context.client_id,
                                             session_id=context.session_id)
try:
    result = await graph.ainvoke(..., config={**lf_config})
finally:
    lf_close()
```

Se o Langfuse não estiver instalado ou configurado, os helpers não fazem nada
(`get_langfuse_callback`, `build_langfuse_config`, `build_langfuse_runtime`).
O `build_trace_metadata` (em `kibo_fwk.schemas`) compõe a metadata do trace
a partir de `AgentParams`.

## Prompts versionados com Langfuse (`kibo_fwk.prompts`)

Os prompts são criados e editados na UI do Langfuse, sem deploy, e são
consumidos com cache local e fallback automático.

| Problema | Solução |
|---|---|
| Prompts embutidos no código | Editar na UI sem deploy |
| Sem controle de versões | Versões numeradas + label `production` |
| Reverter um prompt ruim | Mover o label `production` para uma versão anterior |
| O time de produto quer editar prompts | Acesso à UI sem mexer no código |
| Experimentar variantes | Criar a v2, testar, mover o label |
| Parâmetros do modelo junto com o prompt | Campo *Config* JSON (`model`, `temperature`…) |

```
Langfuse UI                          kibo_fwk
┌──────────────┐                  ┌───────────────┐
│ kibo/rag     │──── fetch ─────▶ │ PromptManager │
│ v1 (prod)    │    (em cache)    │  ┌──────────┐ │
│ v2 (staging) │                  │  │ fallback │ │  ← se o Langfuse falhar
└──────────────┘                  └──┴──────────┴─┘
```

### API

| Método | Descrição |
|---|---|
| `pm.get(name, **vars)` | Prompt de texto compilado com variáveis → `str` |
| `pm.get_chat(name, **vars)` | Prompt de chat → `[{"role": ..., "content": ...}]` |
| `pm.get_langchain_prompt(name)` | Como `PromptTemplate` do LangChain |
| `pm.get_config(name)` | JSON *Config* do prompt (modelo, temperatura…) |
| `pm.register_fallback(name, tmpl)` | Fallback local |
| `get_prompt_manager()` | Instância global do `PromptManager` |

### Casos de uso

```python
from kibo_fwk.prompts import PromptManager, PromptsConfig

pm = PromptManager(config=PromptsConfig(default_label="production", cache_ttl=300))
pm.register_fallback("kibo/rag-answer",
                     "Context: {{context}}\nQuestion: {{question}}\nAnswer:")

prompt = pm.get("kibo/rag-answer", question="Quem criou o Python?",
                context="O Python foi criado por Guido van Rossum em 1991.")
config = pm.get_config("kibo/rag-answer")     # {"model": "gpt-4o-mini", "temperature": 0.2, ...}

messages = pm.get_chat("kibo/system", agent_name="Kibo",
                       agent_role="pesquisa farmacêutica", language="es",
                       user_message="Quais medicamentos são usados para hipertensão?")

prompt_v2 = pm.get("kibo/rag-answer", version=2, question="...", context="...")
staging = pm.get("kibo/rag-answer", label="staging", question="...", context="...")
```

Com LangChain:

```python
from langchain_openai import ChatOpenAI

chain = pm.get_langchain_prompt("kibo/rag-answer") | ChatOpenAI(model="gpt-4o-mini")
result = await chain.ainvoke({"question": "...", "context": "..."})
```

Em um handler, lendo o modelo do *Config*:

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

Prompts de exemplo para criar no Langfuse (Prompts → New prompt):
`kibo/rag-answer` (texto, variáveis `{{context}}` e `{{question}}`),
`kibo/system` (chat, `{{agent_name}}`, `{{agent_role}}`, `{{language}}`,
`{{user_message}}`) e `kibo/summarize` (texto, `{{style}}`,
`{{max_words}}`, `{{text}}`).

```bash
LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-... LANGFUSE_HOST=https://... \
uv run python examples/prompts_example.py            # ou --server para o REST
```

## Saídas estruturadas com Instructor (`kibo_fwk.instructor`)

```bash
uv add "kibo-fwk[instructor]"
OPENAI_API_KEY=sk-... uv run python examples/instructor_example.py
```

Você define os modelos Pydantic (`response_model`) e os prompts; o framework
só acelera a integração com `create_client`, `extract` e `extract_sync`.

```python
from pydantic import BaseModel
from kibo_fwk.instructor import create_client, extract


class City(BaseModel):
    name: str
    country: str
    population: int
    is_capital: bool


client = create_client()          # OpenAI por padrão
city = await extract(City, [{"role": "user", "content": "Paris é a capital da França, com cerca de 2,1 milhões de habitantes"}],
                     client=client)
```

Request `POST /invoke` `{"input": {"text": "..."}}` → response com o schema
que você definir:

```json
{ "output": { "name": "Paris", "country": "France", "population": 2100000, "is_capital": true },
  "callback_events": [], "metadata": { "run_id": "...", "feedback_tokens": [] } }
```

### Cliente sobre o LiteLLM e modelos a partir de JSON Schema

Quando o produto já roteia os modelos pelo LiteLLM (chaves, `api_base` e nomes próprios),
o `create_litellm_client` evita o `from_provider`, que só entende strings `"openai/..."`. A
temperatura e o `max_retries` são explícitos e o resultado traz o uso de tokens de **todas**
as tentativas, inclusive as que falharam, para que seja possível cobrá-lo.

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
result.value.model_dump(by_alias=True)   # nomes originais das propriedades
result.usage.total_tokens, result.usage.attempts
```

O `schema_model` aceita apenas um subconjunto fechado de JSON Schema (raiz `object`; `type`,
`properties`, `required`, `additionalProperties: false`, `items`, `enum`, `title`,
`description`, comprimentos, mínimos e máximos) e rejeita com `SchemaNotSupportedError` (que
nomeia a regra em `.rule`) os `$ref`, `pattern`, qualquer palavra-chave desconhecida, um
esquema de mais de 16 KB, mais de 5 níveis de aninhamento ou mais de 100 propriedades
(o `SchemaLimits` permite ajustá-los). Pensado para esquemas que chegam de fora do processo.

## Memória: curta e longa (`kibo_fwk.memory`)

```bash
uv add "kibo-fwk[memory]"        # necessário apenas para o LongMemory (Mem0)
OPENAI_API_KEY=sk-... uv run python examples/memory_example.py
```

- **`ShortMemory`**: em memória por `session_id`, buffer circular
  (`max_messages`) e TTL opcional; sem dependências externas e sempre
  disponível no core.
- **`LongMemory`**: persistente e semântica sobre o `mem0ai`; API async
  (`add`, `search`, `get_all`, `delete`…). Implementa o `MemoryPort`, então
  você pode substituí-la por outra.

```python
from kibo_fwk import ShortMemory, ShortMemoryConfig

memory = ShortMemory(config=ShortMemoryConfig(max_messages=200, ttl_seconds=3600))
memory.add(context.session_id, {"role": "user", "content": payload["prompt"]})
history = memory.get(context.session_id)
```

```python
from kibo_fwk import LongMemory

long_memory = LongMemory()
await long_memory.add("A Ana gosta de café", user_id="ana@corp.com")
hits = await long_memory.search("qual bebida ela prefere?", user_id="ana@corp.com")
```

Referência: [Mem0 Python Quickstart](https://docs.mem0.ai/open-source/python-quickstart).

## O que pode dar errado

- **O Redis recusa a conexão**: confira o `KIBO_CACHE_URL` e se a instância
  aceita o `namespace`; em desenvolvimento, volte para `backend="memory"`.
- **O prompt vem do fallback mesmo com o Langfuse funcionando**: faltam as três
  variáveis `LANGFUSE_*` ou o prompt não tem o label `production`; use
  `label=` ou `version=` explícitos para verificar.
- **Você muda o prompt na UI e a mudança não aparece**: é o `cache_ttl` (300 s por padrão).
- **O `extract` retorna falha de validação**: o Instructor tenta de novo conforme o
  cliente; ajuste o `max_retries` ou flexibilize o modelo.
- **O `LongMemory` falha ao importar**: o `[memory]` não está instalado; o
  `ShortMemory` não precisa dele.

<!-- {% endraw %} -->
