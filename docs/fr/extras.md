# Extras

<!-- {% raw %} -->

Chaque extra est facultatif, s'installe avec son crochet et, s'il manque, le
framework lève une `ImportError` avec la commande exacte. Ce chapitre passe en
revue le cache local/Redis, l'observabilité et la gestion des prompts avec
Langfuse, les sorties structurées avec Instructor, et la mémoire courte et
longue.

## Cache : mémoire locale ou Redis (`kibo_fwk.cache`)

```bash
uv add "kibo-fwk[cache]"
```

| Backend | Installation | Usage |
|---|---|---|
| Mémoire (dans le processus) | inclus dans `[cache]` | développement, un seul processus |
| Redis | serveur Redis + `[cache]` | multiprocessus, plusieurs instances |

### Cas d'usage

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

Dans un handler :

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

## Observabilité avec Langfuse (`kibo_fwk.observability`)

```bash
uv add "kibo-fwk[langfuse]"
OPENAI_API_KEY=sk-... LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-... \
LANGFUSE_HOST=https://cloud.langfuse.com uv run python examples/langfuse_example.py
```

Usage recommandé dans un handler :

```python
from kibo_fwk import build_langfuse_runtime

lf_config, lf_close = build_langfuse_runtime(user_id=context.client_id,
                                             session_id=context.session_id)
try:
    result = await graph.ainvoke(..., config={**lf_config})
finally:
    lf_close()
```

Si Langfuse n'est pas installé ou pas configuré, les helpers ne font rien
(`get_langfuse_callback`, `build_langfuse_config`, `build_langfuse_runtime`).
`build_trace_metadata` (dans `kibo_fwk.schemas`) compose les métadonnées de
trace à partir de `AgentParams`.

## Prompts versionnés avec Langfuse (`kibo_fwk.prompts`)

Les prompts se créent et se modifient dans l'UI de Langfuse, sans déploiement,
et se consomment avec un cache local et un fallback automatique.

| Problème | Solution |
|---|---|
| Prompts incrustés dans le code | Modifier dans l'UI sans déploiement |
| Pas de gestion de versions | Versions numérotées + label `production` |
| Revenir en arrière sur un mauvais prompt | Déplacer le label `production` vers une version antérieure |
| L'équipe produit veut modifier les prompts | Accès à l'UI sans toucher au code |
| Expérimenter des variantes | Créer v2, tester, déplacer le label |
| Paramètres du modèle avec le prompt | Champ *Config* JSON (`model`, `temperature`…) |

```
Langfuse UI                          kibo_fwk
┌──────────────┐                  ┌───────────────┐
│ kibo/rag     │──── fetch ─────▶ │ PromptManager │
│ v1 (prod)    │    (en cache)    │  ┌──────────┐ │
│ v2 (staging) │                  │  │ fallback │ │  ← si Langfuse échoue
└──────────────┘                  └──┴──────────┴─┘
```

### API

| Méthode | Description |
|---|---|
| `pm.get(name, **vars)` | Prompt de texte compilé avec les variables → `str` |
| `pm.get_chat(name, **vars)` | Prompt de chat → `[{"role": ..., "content": ...}]` |
| `pm.get_langchain_prompt(name)` | Sous forme de `PromptTemplate` LangChain |
| `pm.get_config(name)` | JSON *Config* du prompt (modèle, température…) |
| `pm.register_fallback(name, tmpl)` | Fallback local |
| `get_prompt_manager()` | Instance globale de `PromptManager` |

### Cas d'usage

```python
from kibo_fwk.prompts import PromptManager, PromptsConfig

pm = PromptManager(config=PromptsConfig(default_label="production", cache_ttl=300))
pm.register_fallback("kibo/rag-answer",
                     "Context: {{context}}\nQuestion: {{question}}\nAnswer:")

prompt = pm.get("kibo/rag-answer", question="Qui a créé Python ?",
                context="Python a été créé par Guido van Rossum en 1991.")
config = pm.get_config("kibo/rag-answer")     # {"model": "gpt-4o-mini", "temperature": 0.2, ...}

messages = pm.get_chat("kibo/system", agent_name="Kibo",
                       agent_role="recherche pharmaceutique", language="fr",
                       user_message="Quels médicaments utilise-t-on contre l'hypertension ?")

prompt_v2 = pm.get("kibo/rag-answer", version=2, question="...", context="...")
staging = pm.get("kibo/rag-answer", label="staging", question="...", context="...")
```

Avec LangChain :

```python
from langchain_openai import ChatOpenAI

chain = pm.get_langchain_prompt("kibo/rag-answer") | ChatOpenAI(model="gpt-4o-mini")
result = await chain.ainvoke({"question": "...", "context": "..."})
```

Dans un handler, en lisant le modèle depuis le *Config* :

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

Exemples de prompts à créer dans Langfuse (Prompts → New prompt) :
`kibo/rag-answer` (texte, variables `{{context}}` et `{{question}}`),
`kibo/system` (chat, `{{agent_name}}`, `{{agent_role}}`, `{{language}}`,
`{{user_message}}`) et `kibo/summarize` (texte, `{{style}}`,
`{{max_words}}`, `{{text}}`).

```bash
LANGFUSE_PUBLIC_KEY=pk-lf-... LANGFUSE_SECRET_KEY=sk-lf-... LANGFUSE_HOST=https://... \
uv run python examples/prompts_example.py            # ou --server pour le REST
```

## Sorties structurées avec Instructor (`kibo_fwk.instructor`)

```bash
uv add "kibo-fwk[instructor]"
OPENAI_API_KEY=sk-... uv run python examples/instructor_example.py
```

Vous définissez les modèles Pydantic (`response_model`) et les prompts ; le
framework ne fait qu'accélérer l'intégration avec `create_client`, `extract` et
`extract_sync`.

```python
from pydantic import BaseModel
from kibo_fwk.instructor import create_client, extract


class City(BaseModel):
    name: str
    country: str
    population: int
    is_capital: bool


client = create_client()          # OpenAI par défaut
city = await extract(City, [{"role": "user", "content": "Paris est la capitale de la France, avec environ 2,1 millions d'habitants"}],
                     client=client)
```

Requête `POST /invoke` `{"input": {"text": "..."}}` → réponse avec le schéma que
vous définissez :

```json
{ "output": { "name": "Paris", "country": "France", "population": 2100000, "is_capital": true },
  "callback_events": [], "metadata": { "run_id": "...", "feedback_tokens": [] } }
```

### Client sur LiteLLM et modèles à partir de JSON Schema

Quand le produit route déjà les modèles via LiteLLM (clés, `api_base` et noms
propres), `create_litellm_client` évite `from_provider`, qui ne comprend que les
chaînes `"openai/..."`. La température et `max_retries` sont explicites et le
résultat contient la consommation de tokens de **toutes** les tentatives, y
compris les échecs, afin de pouvoir la facturer.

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
result.value.model_dump(by_alias=True)   # noms d'origine des propriétés
result.usage.total_tokens, result.usage.attempts
```

`schema_model` n'accepte qu'un sous-ensemble fermé de JSON Schema (racine
`object` ; `type`, `properties`, `required`, `additionalProperties: false`,
`items`, `enum`, `title`, `description`, longueurs, minimums et maximums) et
rejette avec `SchemaNotSupportedError` (qui nomme la règle dans `.rule`) les
`$ref`, `pattern`, tout mot-clé inconnu, un schéma de plus de 16 Ko, plus de 5
niveaux d'imbrication ou plus de 100 propriétés (`SchemaLimits` permet de les
ajuster). Prévu pour des schémas qui viennent de l'extérieur du processus.

## Mémoire : courte et longue (`kibo_fwk.memory`)

```bash
uv add "kibo-fwk[memory]"        # nécessaire uniquement pour LongMemory (Mem0)
OPENAI_API_KEY=sk-... uv run python examples/memory_example.py
```

- **`ShortMemory`** : en mémoire par `session_id`, tampon circulaire
  (`max_messages`) et TTL facultatif ; sans dépendances externes et toujours
  disponible dans le core.
- **`LongMemory`** : persistante et sémantique, sur `mem0ai` ; API async
  (`add`, `search`, `get_all`, `delete`…). Elle implémente `MemoryPort`, vous
  pouvez donc la remplacer par une autre.

```python
from kibo_fwk import ShortMemory, ShortMemoryConfig

memory = ShortMemory(config=ShortMemoryConfig(max_messages=200, ttl_seconds=3600))
memory.add(context.session_id, {"role": "user", "content": payload["prompt"]})
history = memory.get(context.session_id)
```

```python
from kibo_fwk import LongMemory

long_memory = LongMemory()
await long_memory.add("Ana aime le café", user_id="ana@corp.com")
hits = await long_memory.search("quelle boisson préfère-t-elle ?", user_id="ana@corp.com")
```

Référence : [Mem0 Python Quickstart](https://docs.mem0.ai/open-source/python-quickstart).

## Ce qui peut échouer

- **Redis refuse la connexion** : vérifiez `KIBO_CACHE_URL` et que l'instance
  accepte le `namespace` ; en développement, repassez à `backend="memory"`.
- **Le prompt vient du fallback alors que Langfuse fonctionne** : les trois
  variables `LANGFUSE_*` manquent ou le prompt n'a pas le label `production` ;
  utilisez `label=` ou `version=` explicitement pour le vérifier.
- **Vous changez le prompt dans l'UI et rien ne change** : c'est `cache_ttl`
  (300 s par défaut).
- **`extract` renvoie un échec de validation** : Instructor réessaie selon le
  client ; ajustez `max_retries` ou assouplissez le modèle.
- **`LongMemory` échoue à l'import** : `[memory]` n'est pas installé ;
  `ShortMemory` n'en a pas besoin.

<!-- {% endraw %} -->
