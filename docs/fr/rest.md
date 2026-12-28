# HTTP/REST

`KiboFwkRestApp` expose un agent via HTTP avec des envelopes compatibles avec
LangServe : `/invoke`, `/stream`, `/stream_log`, `/batch`, `/upload/{name}`,
schémas, health, tâches et WebSocket. Ce chapitre décrit le contrat de chaque
endpoint, comment personnaliser l'entrée, la sortie et l'authentification, et
donne des exemples.

## Cas d'usage

### Un serveur minimal

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))


@app.entrypoint
async def invoke(payload: dict, context) -> dict:
    return {"response": f"Bonjour, {payload.get('prompt', '')}", "called_by": context.client_id}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
```

### Client typé

```python
from kibo_fwk import KiboFwkRestClient, HttpClientConfig

async with KiboFwkRestClient(config=HttpClientConfig(base_url="http://localhost:8080",
                                                     api_key="sk-frontend-abc")) as client:
    result = await client.invoke({"prompt": "Bonjour"})
    async for event in client.stream({"prompt": "Raconte-moi une blague"}):
        print(event)
```

## Contrat des endpoints

### 1) `POST /invoke`

Requête :

```json
{ "input": { "prompt": "Quelle est la capitale de la France ?" }, "config": {}, "kwargs": {} }
```

Réponse :

```json
{
  "output": {
    "response": "La capitale de la France est Paris.",
    "called_by": "web-app",
    "llm_usage": { "model": "gpt-4o-mini", "provider": "openai",
                   "input_tokens": 12, "output_tokens": 9, "total_tokens": 21 }
  },
  "callback_events": [],
  "metadata": { "run_id": "...", "feedback_tokens": [] }
}
```

### 2) `POST /stream` (SSE)

Requête `{"input": {"prompt": "Raconte-moi une blague courte"}}`. La réponse
arrive sous forme d'événements SSE typés :

```text
event: data
data: {"token":"Pour"}

event: data
data: {"token":"quoi"}

event: metadata
data: {"run_id":"..."}

event: end
data: {}
```

### 3) `POST /stream_log` (SSE avec étapes intermédiaires)

Même requête ; la réponse utilise le format d'opérations JSON Patch :

```text
event: data
data: {"ops":[{"op":"replace","path":"","value":{"city":{"name":"Tokyo"}}}]}

event: metadata
data: {"run_id":"..."}

event: end
data: {}
```

### 4) `POST /batch`

```json
{ "inputs": [ { "prompt": "Bonjour" }, { "prompt": "Capitale du Japon ?" } ], "config": {} }
```

```json
{
  "output": [ { "response": "Bonjour !" }, { "response": "La capitale du Japon est Tokyo." } ],
  "callback_events": [],
  "metadata": { "run_ids": ["...", "..."], "feedback_tokens": [] }
}
```

Le nombre d'entrées et la concurrence sont limités par `batch_inputs_limit` et
`batch_max_concurrency` (voir [configuration.md](configuration.md)).

### 5) `POST /upload/{name}` (multipart)

Envoyez des images, de l'audio ou des documents avec `multipart/form-data`.
Vous enregistrez un handler par nom ; vous pouvez avoir `/upload/image`,
`/upload/audio`, `/upload/document`, etc.

```python
@app.upload("image")
async def handle_image(payload: dict, context) -> dict:
    file_info = payload["files"]["file"]
    prompt = payload["fields"].get("prompt", "Décris cette image")
    return {"description": "Une plage ensoleillée", "filename": file_info["filename"]}
```

```bash
curl -X POST http://localhost:8080/upload/image -H "X-Kibo-Api-Key: sk-frontend-abc" \
     -F "file=@foto.jpg" -F "prompt=Décris cette image en détail"
```

```javascript
const form = new FormData();
form.append("file", fileInput.files[0]);
form.append("prompt", "Décris cette image");
const res = await fetch("/upload/image", { method: "POST", body: form });
```

Ce que reçoit le handler dépend de la stratégie (`upload_strategy`) :

```python
# memory (compatibilité)
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": 123456,
                    "data": b"...", "data_b64": "..."}}, "fields": {"prompt": "..."}}
# tempfile (par défaut)
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": 123456,
                    "path": "/tmp/tmpabcd1234", "data_b64": "..."}}, "fields": {...}}
# stream
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": None,
                    "file": <UploadFile>}}, "fields": {...}}
```

La réponse porte la même envelope que `/invoke` (`output`, `callback_events`,
`metadata`).

### 6) Schémas et santé

- `GET /input_schema`, `GET /output_schema`, `GET /config_schema` : JSON Schema
  publié à partir de `@app.entrypoint(input_schema=..., output_schema=...)`.
- `GET /ping` → `{"status": "Healthy"}` ou `{"status": "Busy"}`.

### 7) Tâches

- `GET /tasks` : tâches actives.
- `DELETE /tasks/{task_id}` : annule une tâche de son propriétaire.

Exemple de tâche longue avec annulation : `examples/async_task_example.py`.

### 8) WebSocket

`WS /ws` pour un handler WebSocket personnalisé. Avec
`api_keys` ou OAuth, la connexion exige le même identifiant dans ses en-têtes ; sans
lui, elle est fermée avec le code 1008.

## Personnalisation

### Entrée et sortie

Déclarez des contrats Pydantic dans l'entrypoint ; le framework les publie sur
`/input_schema` et `/output_schema` :

```python
from pydantic import BaseModel


class Question(BaseModel):
    prompt: str


class Answer(BaseModel):
    response: str


@app.entrypoint(input_schema=Question, output_schema=Answer)
async def invoke(payload: Question, context) -> Answer:
    return Answer(response=payload.prompt.upper())
```

L'envelope externe est stable (`{"input": ...}`, `{"inputs": [...]}` en batch) ;
à l'intérieur de `input`, vous choisissez le format. Les envelopes acceptent des
champs supplémentaires (`extra="allow"`), donc des métadonnées en plus ne
cassent rien.

### Authentification par clé d'API

```python
app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))
```

La clé circule dans l'en-tête `X-Kibo-Api-Key` et l'identifiant associé se
retrouve dans `context.client_id`. `/ping` en est exempté.

### OAuth (Azure Entra ID ou local)

Il s'active avec `oauth=OAuthConfig(...)` dans `HttpServerParams` :

- `mode="azure"` : valide les tokens Entra ID (issuer et audience, RS256 avec JWKS).
- `mode="local"` : décode sans vérifier la signature ; uniquement pour le développement.

Une requête sans bearer reçoit un 401, en HTTP comme sur le WebSocket ; `/ping`,
`/health` et `/.well-known/` restent publics. Avec `required=False`
(`KIBO_OAUTH_REQUIRED`), elle passe sans identité : à n'utiliser que derrière une
passerelle qui authentifie déjà. Si vous définissez aussi `api_keys`, la clé suffit.

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.oauth.config import OAuthConfig

app = KiboFwkRestApp(HttpServerParams(oauth=OAuthConfig(
    enabled=True, mode="azure",
    tenant_id="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx", audience="api://your-api",
    client_id="00000000-0000-0000-0000-000000000000", client_secret="...",  # uniquement pour OBO
)))


@app.entrypoint
async def invoke(payload, context):
    return {"response": "ok", "user_email": context.user_email}
```

L'e-mail se trouve dans `context.user_email` et les claims complets dans
`context.oauth_claims`. Exemples : `examples/oauth_server_local.py` +
`examples/oauth_client_local.py`, `examples/oauth_server_azure.py` +
`examples/oauth_client_azure.py` ; le flux On-Behalf-Of vers Microsoft Graph se
trouve dans `examples/obo_server_azure.py`.

### Contexte de la requête

Les handlers reçoivent un `context` avec `request_id`, `session_id` (en-tête
`X-Session-Id`), `client_id`, `headers`, `user_email` et `oauth_claims` (si
OAuth est actif). Pour joindre l'usage du LLM aux logs :
`context._llm_usage = usage`.

### mTLS

Le serveur et le client acceptent `mtls=True` ou un `MTLSConfig`. Voir
`examples/mtls_example.py`.

### Routes et streams personnalisés

En plus de l'entrypoint, vous pouvez enregistrer des routes avec un contrat
propre, par exemple l'endpoint `POST /agents/run_kibo_agent` des exemples de
chat :

```python
from kibo_fwk.schemas import AgentParams, ChatCompletionRequest, sse_stream_response


@app.route("/agents/run_kibo_agent", methods=["POST"],
           input_schema=ChatCompletionRequest[AgentParams])
async def run_agent(request: ChatCompletionRequest[AgentParams], context):
    return await sse_stream_response(my_stream(request))
```

Exemples : `examples/custom_route_example.py`, `examples/custom_stream_example.py`
avec leurs clients `custom_route_client.py` et `custom_stream_client.py`.

## Exemples REST

Tous utilisent `ChatCompletionRequest[AgentParams]` sur `POST /agents/run_kibo_agent`.

```bash
uv run python examples/rest_server_example.py       # sans LLM ; /agents/run_kibo_agent, /ping, /health, /docs
uv run python examples/rest_client_example.py       # client typé et client « raw » en camelCase
OPENAI_API_KEY=sk-... uv run python examples/stream_server_example.py   # avec un vrai LLM
uv run python examples/stream_client_example.py     # client interactif
```

Avec curl :

```bash
curl -N -X POST http://127.0.0.1:8080/agents/run_kibo_agent \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-4",
    "messages": [{"role": "user", "content": "Bonjour"}],
    "agentParams": {
      "sessionId": "550e8400-e29b-41d4-a716-446655440000",
      "userId": "user-1",
      "kiboModelId": "660e8400-e29b-41d4-a716-446655440000",
      "userEmail": "user@example.com",
      "userName": "Utilisateur de test",
      "customBotId": "770e8400-e29b-41d4-a716-446655440000",
      "collectionName": "demo_collection"
    }
  }'
```

Format SSE émis par tous les exemples :

```text
data: ["values", {"agent_start": true, "model": "gpt-4"}]

data: ["messages", {"content": "Bonjour ", "type": "AIMessageChunk"}]

data: ["values", {"output": "Bonjour le monde !"}]
```

Pour la délégation d'agent à agent sur trois terminaux
(`examples/remote_agent_example.py` avec `specialist`, `orchestrator` et
`client`), voir l'exemple lui-même.

## Ce qui peut échouer

- **401 sur `/invoke`** : `X-Kibo-Api-Key` est absent ou la clé n'est pas dans
  `api_keys`. Avec OAuth actif, le bearer n'est pas valide (issuer, audience ou
  signature).
- **413 / 422 lors de l'envoi de fichiers** : `max_upload_file_mb`,
  `max_upload_total_mb` ou `max_upload_files` est dépassé ; avec
  `reject_on_limit=False`, le framework tronque au lieu de rejeter.
- **504 sur `/invoke`** : le handler n'a pas terminé dans le délai `invoke_timeout_s`.
- **Le stream est coupé à 300 s** : c'est `stream_timeout_s` ; augmentez-le
  pour les réponses longues ou les clients mobiles.
- **`data_b64` vide** : le fichier dépasse `upload_b64_max_mb` ; utilisez
  `path` (stratégie `tempfile`) ou `file` (stratégie `stream`).
- **`/docs` n'apparaît pas** : il n'est publié qu'en mode debug.
