# Personnalisation

Le framework fixe l'envelope HTTP et la sécurité ; presque tout le reste vous
appartient : la forme de `input` et `output`, les routes supplémentaires, le
serveur ASGI, les guardrails ou les métriques personnalisées. Ce chapitre
énumère ces points d'extension et recense les exemples de `examples/`.

## Personnaliser sans sortir du framework

### 1. La forme interne de `input`

Le frontend conserve l'envelope (`{"input": ...}`) ; le contenu, c'est vous qui
le décidez : `{"input": {"prompt": "..."}}`, `{"input": {"messages": [...]}}`
ou `{"input": {"my_domain_payload": {...}}}`.

### 2. Le format de `output`

Le handler renvoie n'importe quelle structure sérialisable en JSON. Avec
Pydantic, renvoyez `model_dump()` ou déclarez `output_schema=` dans l'entrypoint.

### 3. Champs supplémentaires

Les envelopes (`InvokeRequest`, `BatchRequest`, …) utilisent `extra="allow"` :
des métadonnées en plus ne cassent rien.

### 4. Adaptateurs de compatibilité

Exposez des routes supplémentaires (`/agents/run_kibo_agent`, `/v1/chat/completions`)
et faites correspondre ce contrat à votre flux interne, comme dans
`examples/stream_server_example.py` et `examples/openai_compat_app.py`.

```python
@app.route("/v1/chat/completions", methods=["POST"])
async def openai_compat(request, context):
    ...
```

### 5. Handlers sync et async

Les deux sont acceptés. Pour les clients et les opérations réseau ou disque,
préférez l'async.

### 6. Fichiers binaires

`@app.upload("name")` reçoit des images, de l'audio ou des documents via
`multipart/form-data`. Voir `examples/multipart_example.py` et
[rest.md](rest.md).

### 7. Serveur ASGI

```python
app.run(server="uvicorn")    # par défaut
app.run(server="hypercorn")  # HTTP/2, HTTP/3
```

### 8. Guardrails

```python
from kibo_fwk.guardrails import GuardrailsMiddleware, create_rails

guard = GuardrailsMiddleware(create_rails("openai/gpt-4o-mini"))


@app.entrypoint
@guard
async def invoke(payload, context):
    ...  # entrée validée, sortie assainie
```

Règles Colang personnalisées ou configuration depuis le disque :
[evaluation.md](evaluation.md).

### 9. Métriques personnalisées dans eval

```python
from deepeval.metrics import AnswerRelevancyMetric
from kibo_fwk.eval import deepeval_evaluate

custom = AnswerRelevancyMetric(threshold=0.9, model="gpt-4o")
results = deepeval_evaluate(test_cases=[tc], metrics=[custom])
```

### 10. Sécurité du service

Pour un service avec des utilisateurs et des permissions, utilisez
`create_service_app` à la place de `KiboFwkRestApp`, avec vos résolveurs
(`SessionCookieResolver`, `BearerResolver`, `InternalKeyResolver`,
`ServiceKeyResolver` ou un résolveur à vous qui implémente `Resolver`) et
`Security(current_principal, scopes=[...])` sur chaque endpoint. Détail dans
[install.md](install.md).

Les noms d'en-têtes sont configurables pour cohabiter avec des clients qui
existaient déjà :
`InternalKeyResolver(expected, header="X-Ma-Cle", also=("X-Ancienne-Cle",))`
et `ServiceKeyResolver(keys, header=..., on_behalf_of_header=..., also=..., on_behalf_of_also=...)`.
`header` est le nom principal ; `also` regroupe les anciens noms, qui restent
acceptés. Il en va de même pour la session : `CookiePolicy(name=...)` et
`RedisSessionStore(redis, idle_seconds, prefix=...)` conservent le cookie et les
clés Redis d'un déploiement précédent, de sorte que personne ne perd sa session
lors de la migration.

### 11. Configuration personnalisée

Étendez `KiboSettings` avec vos champs et des alias explicites ; pas de
`os.environ` dans le code métier ([configuration.md](configuration.md)).

## Tableau des exemples

Ils se trouvent tous dans `examples/` et se lancent avec
`uv run python examples/<fichier>` (ou `uv run kibo start examples/<fichier>`).
`uv run kibo check-examples` démarre chaque serveur du tableau et vérifie `/ping`.

| Cas | Fichier | Extra |
|---|---|---|
| Serveur REST (custom bot, sans LLM) | `examples/rest_server_example.py` | core |
| Client REST (typé et raw) | `examples/rest_client_example.py` | core |
| Serveur REST avec Hypercorn | `examples/rest_hypercorn_example.py` | `[hypercorn]` |
| Stream server (vrai LLM) | `examples/stream_server_example.py` | `[examples]` |
| Stream client interactif | `examples/stream_client_example.py` | core |
| Route et stream personnalisés | `examples/custom_route_example.py`, `examples/custom_stream_example.py` (+ clients) | core |
| Tâche longue avec annulation | `examples/async_task_example.py` | core |
| Agent à agent distant | `examples/remote_agent_example.py` | core |
| Endpoint compatible OpenAI | `examples/openai_compat_app.py`, `examples/openai_compat_client.py` | `[examples]` |
| Envoi multipart | `examples/multipart_example.py` | core |
| OAuth local (serveur et client) | `examples/oauth_server_local.py`, `examples/oauth_client_local.py` | core |
| OAuth Azure (serveur et client) | `examples/oauth_server_azure.py`, `examples/oauth_client_azure.py` | core |
| OAuth OBO vers Graph | `examples/obo_server_azure.py` | core |
| mTLS | `examples/mtls_example.py` | core |
| A2A serveur et client | `examples/a2a_server_example.py`, `examples/a2a_client_example.py` | `[a2a]` |
| MCP serveur et client | `examples/mcp_server_example.py`, `examples/mcp_client_example.py` | `[mcp]` |
| MCP SSE avec état | `examples/mcp_server_stateful_sse_example.py`, `examples/mcp_client_stateful_sse_example.py` | `[mcp]` |
| MCP JSON sans état | `examples/mcp_server_stateless_json_example.py`, `examples/mcp_client_stateless_json_example.py` | `[mcp]` |
| MCP avec skills, prompts, événements et questions | `examples/mcp_features_server.py`, `examples/mcp_features_client.py` | `[mcp-events]` |
| AG-UI serveur | `examples/agui_server_example.py` | `[agui]` |
| AG-UI comme route dans FastAPI | `examples/agui_fastapi_route_example.py` | `[agui]` |
| Frontend CopilotKit (Next.js) | `examples/copilotkit_ui/` | Node |
| Multi-protocole (AG-UI + A2A + MCP) | `examples/multiprotocol_agent/` | `[agui]` `[a2a]` `[mcp]` |
| Langfuse (observabilité) | `examples/langfuse_example.py` | `[langfuse]` |
| Prompts versionnés | `examples/prompts_example.py` | `[langfuse]` |
| Instructor | `examples/instructor_example.py` | `[instructor]` |
| Mémoire courte et longue | `examples/memory_example.py` | `[memory]` |
| Cache local et Redis | `examples/cache_example.py` | `[cache]` |
| Eval combiné (DeepEval + RAGAS) | `examples/eval_example.py` | `[eval]` |
| RAGAS (pytest) | `examples/ragas_example.py` | `[ragas]` |
| Guardrails NeMo | `examples/guardrails_example.py`, `examples/guardrails_config/` | `[guardrails]` |

`kibo check-examples` ignore ceux qui exigent une infrastructure externe
(`guardrails_example.py`, `mtls_example.py`, `oauth_server_azure.py`,
`obo_server_azure.py`) et marque comme `SKIP` ceux qui échouent à cause d'un
extra non installé.

## Ce qui peut échouer

- **Un exemple ne démarre pas à cause de `ModuleNotFoundError`** : installez
  l'extra indiqué dans le tableau ; `check-examples` le signale par
  `SKIP (No module named ...)`.
- **Les avertissements de l'IDE sur les imports** : extras non installés dans
  cet environnement ; ils n'affectent pas l'exécution.
