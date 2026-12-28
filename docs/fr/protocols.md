# Protocoles

Un même agent peut être exposé en REST, AG-UI (CopilotKit), A2A et MCP, séparément
ou combinés sur un unique serveur FastAPI. Ce chapitre explique chaque protocole,
comment les combiner et comment choisir le serveur ASGI.

## AG-UI / CopilotKit

`KiboFwkAgui` expose un agent via le protocole ouvert [AG-UI](https://ag-ui.com) :
des événements SSE typés (`RUN_STARTED`, `TEXT_MESSAGE_*`, `TOOL_CALL_*`,
`STATE_SNAPSHOT`, `RUN_FINISHED`…). N'importe quel frontend AG-UI, en particulier
CopilotKit, peut s'y connecter.

```
CopilotKit (React)  ──CopilotRuntime + HttpAgent──▶  KiboFwkAgui  ──AG-UI SSE──▶  client
```

Le handler est un **générateur asynchrone**. Chaque valeur qu'il émet est soit
du texte (`str` ou dict), traduit en `TEXT_MESSAGE_*`, soit un événement de
`ag_ui.core`, retransmis tel quel (*passthrough* : tool calls, état, UI
générative). Le serveur encadre chaque run avec `RUN_STARTED`/`RUN_FINISHED` et
signale les échecs par `RUN_ERROR`. Il est agnostique du moteur : LangGraph ou
d'autres émettent depuis `@app.agent`.

```python
from kibo_fwk.agui import AguiServerParams, RunAgentInput, StateSnapshotEvent
from kibo_fwk.agui.server import KiboFwkAgui

app = KiboFwkAgui(AguiServerParams(name="My Agent", api_keys={"sk-agui-xyz": "ui"}))


@app.agent
async def run(run_input: RunAgentInput, context):
    yield "Bonjour"                               # texte → TEXT_MESSAGE_*
    yield {"content": " monde"}                   # dict avec du texte
    yield StateSnapshotEvent(snapshot={"k": 1})   # passthrough


app.run()   # endpoint AG-UI sur POST /
```

Pour l'intégrer à un FastAPI existant comme route native (il partage `/docs` et
les middlewares) : `add_agui_route(api, app, path="/copilotkit")`. Comme
sous-app isolée : `mount_agui(...)`.

> **CopilotKit Python n'est pas nécessaire.** CopilotKit consomme l'endpoint
> AG-UI natif depuis son runtime Node (`CopilotRuntime` + `HttpAgent`). Le paquet
> Python `copilotkit` obligerait à relever la version de `pydantic` et couple à
> LangGraph.

Exemples : `examples/agui_server_example.py` (backend),
`examples/agui_fastapi_route_example.py` (route dans un FastAPI existant),
`examples/copilotkit_ui/` (frontend Next.js + CopilotKit complet) et
`examples/multiprotocol_agent/` (AG-UI + A2A + client MCP avec clé d'API).

## Multi-protocole : tout depuis un seul serveur

`KiboFwkRestApp` est l'hôte (FastAPI) et le framework compose les autres
protocoles dessus. Chaque `attach_*` partage la même gate de clé d'API, les
docs OpenAPI et le lifespan (y compris celui du session-manager de MCP, qui est
fusionné automatiquement) :

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-...": "ui"}))


@app.entrypoint                       # REST   POST /invoke
async def invoke(payload, ctx): ...


app.attach_agui(agui, path="/agui")   # AG-UI  (CopilotKit)
app.attach_a2a(a2a, path="/a2a")      # A2A    (fixe l'url de l'AgentCard)
app.attach_mcp(mcp, path="/mcp")      # MCP    (fusionne le lifespan)

app.run()   # un seul serveur expose REST + AG-UI + A2A + MCP
```

Chaque protocole peut toujours être démarré séparément (`KiboFwkAgui`,
`KiboFwkAgentA2A`, `KiboFwkMcp`, `KiboFwkRestApp`). Exemple complet avec deux
agents (UI → AG-UI → Agent A → A2A → Agent B → MCP public) :
`examples/multiprotocol_agent/`.

## Serveur ASGI : Uvicorn ou Hypercorn

Le framework est agnostique du serveur ASGI ; on le choisit avec `server=` dans `run()`.

### Uvicorn (par défaut)

```python
app.run(host="0.0.0.0", port=8080, server="uvicorn")
app.run(host="0.0.0.0", port=8080, server="uvicorn", show_banner=False)  # sans bannière
app.run(port=8080, workers=4)     # multiprocessus
app.run(port=8080, reload=True)   # rechargement en développement
```

```bash
uv run uvicorn examples.rest_server_example:app --host 0.0.0.0 --port 8080 --workers 4
```

Avantages : performances avec `uvloop`, écosystème mature, `--reload` et
`--workers` natifs. C'est l'option pour le cas général.

### Hypercorn

Prise en charge native de HTTP/2 et HTTP/3 (QUIC) et de Trio en plus d'asyncio.

```bash
uv add "kibo-fwk[hypercorn]"
OPENAI_API_KEY=sk-... uv run python examples/rest_hypercorn_example.py
```

```python
app.run(host="0.0.0.0", port=8080, reload=True, server="hypercorn")
```

Choisissez Hypercorn si vous avez besoin du multiplexage HTTP/2, de clients
mobiles sur des réseaux instables (HTTP/3) ou de Trio. Restez sur Uvicorn dans
les autres cas. Les endpoints, les contrats et les clients sont identiques avec
les deux.

## A2A (Agent-to-Agent)

Protocole A2A 1.0 via JSON-RPC (SDK 1.x). Pour exposer des tâches que votre
application stocke déjà, utilisez `kibo_fwk.a2a.gateway.a2a_routes` : vous
implémentez `A2AGateway` et l'authentification est obligatoire. Si vous
implémentez aussi `stream_message` et `subscribe_to_task`
(`A2AStreamingGateway`), il traite `SendStreamingMessage` et `SubscribeToTask`
par SSE ; sans eux, il les rejette. Si vous venez de la 0.3 : `new_agent_text_message` devient
`new_text_message` et les types sont protobuf (`TaskState.TASK_STATE_WORKING`).

`KiboFwkAgentA2A` publie un Agent Card et traite les tâches ; `KiboFwkA2AClient`
les envoie.

```bash
uv add "kibo-fwk[a2a]"
OPENAI_API_KEY=sk-... uv run python examples/a2a_server_example.py   # KIBO_A2A_PORT, 8000 par défaut
uv run python examples/a2a_client_example.py
```

- Le card est publié sur `http://localhost:8000/.well-known/agent-card.json`.
- Le client résout `agent_card` ; `client.send("...")` renvoie le dernier
  événement sérialisé et `client.send_stream("...")` permet de les consommer tous.
- Quand vous le composez avec `attach_a2a(a2a, path="/a2a")`, le framework
  fixe l'URL de l'Agent Card sur celle de l'hôte.

```python
from kibo_fwk import KiboFwkA2AClient, A2AClientConfig

async with KiboFwkA2AClient(config=A2AClientConfig(base_url="http://localhost:8000")) as client:
    print(await client.send("Quelle est la capitale de la France ?"))
    async for event in client.send_stream("Raconte-moi l'histoire de Rome"):
        print(event)
```

## MCP

`KiboFwkMcp` expose des outils avec `@app.tool()` ; `KiboFwkMcpClient` les
liste et les invoque.

```bash
uv add "kibo-fwk[mcp]"
OPENAI_API_KEY=sk-... uv run python examples/mcp_server_example.py    # KIBO_MCP_PORT, KIBO_MCP_TRANSPORT
uv run python examples/mcp_client_example.py
```

```python
from kibo_fwk import KiboFwkMcp, McpServerParams

app = KiboFwkMcp(McpServerParams(name="tools"))


@app.tool()
async def ask(question: str) -> str:
    return f"Réponse à : {question}"


app.run()
```

```python
from kibo_fwk import KiboFwkMcpClient, McpClientConfig

async with KiboFwkMcpClient(config=McpClientConfig(url="http://localhost:8000/mcp")) as client:
    tools = await client.list_tools()          # aussi list_tools_raw()
    result = await client.call_tool("ask", {"question": "Capitale de la France ?"})
```

Transports : streamable HTTP avec ou sans état (`KIBO_MCP_STATELESS_HTTP`,
`KIBO_MCP_JSON_RESPONSE`) et SSE (`KIBO_MCP_TRANSPORT=sse`). Exemples par
transport : `mcp_server_stateful_sse_example.py`,
`mcp_server_stateless_json_example.py` et leurs clients. Pour protéger le
serveur MCP avec JWT : `mcp_jwt_verifier_from_env()` dans `kibo_fwk.oauth`.

### Skills, prompts, ressources, événements et questions

À partir de la 0.3, l'extra `mcp` fonctionne avec FastMCP 4 et la version
2026-07-28 du protocole. En plus des outils, un serveur propose :

| Quoi | Serveur | Client |
|---|---|---|
| Prompts | `@app.prompt()` | `list_prompts()`, `get_prompt(name, args)` |
| Ressources | `@app.resource("uri")` | `list_resources()`, `read_resource(uri)` |
| Skills | `app.add_skill(...)`, `app.add_skills_directory(path)` | `list_skills()`, `read_skill(uri)` |
| Événements (extra `mcp-events`, expérimental) | `@app.event("name")`, `await app.emit(payload)` | `list_events()`, `subscribe_events(name)` |
| Progression et logs | `ctx.report_progress(...)`, `ctx.info(...)` | `progress_handler=`, `log_handler=` |
| Questions à l'utilisateur | `await ask(ctx, message, Model)` | `elicitation_handler=` |

```python
from pydantic import BaseModel

from kibo_fwk import KiboFwkMcp
from kibo_fwk.mcp import Context, InputRequired, ask

app = KiboFwkMcp(name="Release desk")
app.add_skill(
    name="release-notes",
    description="Write release notes from the merged changes.",
    instructions="# Release notes\n\nGroup the changes by theme.\n",
)


@app.event("release.published")
class ReleasePublished(BaseModel):
    version: str
    channel: str


class Channel(BaseModel):
    channel: str


@app.tool()
async def publish(version: str, ctx: Context) -> str | InputRequired:
    answer = await ask(ctx, f"Which channel gets {version}?", Channel)
    if isinstance(answer, InputRequired):
        return answer
    if answer.action != "accept":
        return f"{version} not published"
    await ctx.info(f"{version}: push the tag")
    await ctx.report_progress(1, 1, "push the tag")
    await app.emit(ReleasePublished(version=version, channel=answer.data.channel))
    return f"{version} published to {answer.data.channel}"
```

```python
async def choose(message, response_type, params, context):
    return response_type(channel="stable")


async with KiboFwkMcpClient(
    url, api_key=key, elicitation_handler=choose, log_handler=show_log, progress_handler=show_progress
) as client:
    skill = await client.read_skill((await client.list_skills())[0].uri)
    prompt = await client.get_prompt("announce", {"version": "1.4.0"})
    result = await client.call_tool("publish", {"version": "1.4.0"})
    async for event in client.subscribe_events("release.published"):
        ...
```

```bash
uv add "kibo-fwk[mcp-events]"
uv run python examples/mcp_features_server.py
KIBO_MCP_CLIENT_API_KEY=sk-mcp-demo uv run python examples/mcp_features_client.py
```

Avec le protocole 2026-07-28, un serveur ne peut pas envoyer de requête au
milieu d'un appel : l'outil renvoie la question et le client le rappelle avec
la réponse. `ask` s'en charge, et avec le protocole précédent il pose la
question directement. Deux règles en découlent : le type de retour de l'outil
inclut `InputRequired`, et le code placé avant `ask` s'exécute deux fois ;
posez donc la question d'abord et agissez ensuite.

Un serveur sans état ne garde aucune connexion ouverte : ses événements se
lisent par interrogation périodique,
`app.enable_events(push=False, poll_interval_ms=1000)`.

### Outils de soumission typés

Quand un agent qui tourne dans un autre runtime termine une tâche, il vaut
mieux qu'il remette le résultat en appelant un outil dont l'argument est un
modèle Pydantic, plutôt qu'en texte libre. `SubmitTool` (dans `kibo_fwk.mcp`,
sans dépendre du SDK MCP) valide le payload avec le modèle et avec une
vérification de domaine facultative ; en cas d'échec, il renvoie à l'agent les
erreurs sous la forme `champ: motif` (sans jamais répéter l'entrée) pour qu'il
corrige et réessaie, dans la limite d'un nombre maximal de tentatives par
tâche. C'est le patron de `kibo_fwk.instructor` porté à la frontière MCP.

```python
from kibo_fwk.mcp import SubmitTool

async def tables_exist(plan: Plan) -> list[str]:
    return [f"tables: unknown table {t}" for t in plan.tables if t not in known]

submit_plan = SubmitTool(
    Plan,
    accept=store_plan,          # async (task_id, plan) : enregistre le résultat
    validate=tables_exist,      # async (plan) -> liste d'erreurs
    reject=mark_failed,         # async (task_id, outcome) : outcome.exhausted à la fin
    attempts=draft_attempts,    # AttemptCounter adossé au registre de la tâche
    max_attempts=3,
)

@mcp.tool()
async def submit_load_plan(task_id: str, plan: dict) -> dict:
    return (await submit_plan.submit(task_id, plan)).as_answer()
```

`MemoryAttemptCounter` compte en mémoire (un processus, tests) ; en production,
le compteur vit dans le même registre que la tâche, pour que les tentatives
survivent à un redémarrage.

### Serveur avec des outils selon l'appelant

`GatedFastMCP` (`kibo_fwk.mcp.gated`, extra `mcp-sdk` : uniquement le SDK
officiel `mcp`, sans `fastmcp`) est un `FastMCP` dont la liste d'outils dépend
de l'appelant : chaque outil protégé par une porte n'est listé que si sa porte
(`async () -> bool`) répond oui ; une porte qui répond non ou qui échoue le
masque (fail-closed). Masquer n'est pas autoriser : chaque outil revérifie la
permission quand on l'appelle.

```python
from kibo_fwk.mcp.gated import GatedFastMCP

server = GatedFastMCP("kibo", gates={"run_workflow": caller_may_run})
```

Les tokens opaques sont stockés sous forme de hash avec
`kibo_fwk.security.hash_token` (SHA-256) ; le serveur d'autorisation MCP
l'utilise.

## Ce qui peut échouer

- **CopilotKit ne reçoit pas d'événements** : le runtime Node doit pointer vers
  l'endpoint AG-UI (`POST /` ou le `path` de `add_agui_route`) et envoyer la clé
  d'API. Si la clé manque ou n'est pas valide, le log du serveur l'indique. Si la
  réponse arrive d'un coup derrière nginx avec gzip, envoyez aussi
  `X-Accel-Buffering: no` depuis la route du runtime, comme `examples/copilotkit_ui`.
- **L'Agent Card pointe vers `localhost`** : le serveur ne peut pas connaître son
  adresse publique. Fixez `KIBO_A2A_RUN_URL` avec l'URL publique de l'hôte ; le
  chemin de `attach_a2a` y est ajouté. Au démarrage, un avertissement le rappelle.
- **`attach_mcp() was called after the server started`** : appelez-le avant
  `run()` ; le lifespan est fusionné au moment de l'attach.
- **`ctx.elicit` échoue après le passage à la 0.3** : le protocole 2026-07-28
  n'accepte pas de requêtes du serveur pendant un appel. Utilisez `ask` de
  `kibo_fwk.mcp`, qui fonctionne avec les deux versions du protocole.
- **`ImportError` à l'import d'un protocole** : l'extra manque (`[agui]`,
  `[a2a]`, `[mcp]`) ; le message contient la commande exacte.
