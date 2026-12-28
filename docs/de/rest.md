# HTTP/REST

`KiboFwkRestApp` stellt einen Agenten per HTTP bereit, mit LangServe-kompatiblen
Envelopes: `/invoke`, `/stream`, `/stream_log`, `/batch`, `/upload/{name}`,
Schemas, Health, Tasks und WebSocket. Dieses Kapitel beschreibt den Vertrag
jedes Endpoints, wie du Eingabe, Ausgabe und Authentifizierung anpasst, und die
Beispiele.

## Anwendungsfälle

### Ein minimaler Server

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))


@app.entrypoint
async def invoke(payload: dict, context) -> dict:
    return {"response": f"Hallo, {payload.get('prompt', '')}", "called_by": context.client_id}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
```

### Typisierter Client

```python
from kibo_fwk import KiboFwkRestClient, HttpClientConfig

async with KiboFwkRestClient(config=HttpClientConfig(base_url="http://localhost:8080",
                                                     api_key="sk-frontend-abc")) as client:
    result = await client.invoke({"prompt": "Hallo"})
    async for event in client.stream({"prompt": "Erzähl mir einen Witz"}):
        print(event)
```

## Endpoint-Vertrag

### 1) `POST /invoke`

Request:

```json
{ "input": { "prompt": "Was ist die Hauptstadt von Frankreich?" }, "config": {}, "kwargs": {} }
```

Response:

```json
{
  "output": {
    "response": "Die Hauptstadt von Frankreich ist Paris.",
    "called_by": "web-app",
    "llm_usage": { "model": "gpt-4o-mini", "provider": "openai",
                   "input_tokens": 12, "output_tokens": 9, "total_tokens": 21 }
  },
  "callback_events": [],
  "metadata": { "run_id": "...", "feedback_tokens": [] }
}
```

### 2) `POST /stream` (SSE)

Request `{"input": {"prompt": "Erzähl mir einen kurzen Witz"}}`. Die Antwort
kommt als typisierte SSE-Events:

```text
event: data
data: {"token":"Warum"}

event: data
data: {"token":" nicht"}

event: metadata
data: {"run_id":"..."}

event: end
data: {}
```

### 3) `POST /stream_log` (SSE mit Zwischenschritten)

Gleicher Request; die Antwort verwendet das Format der JSON-Patch-Operationen:

```text
event: data
data: {"ops":[{"op":"replace","path":"","value":{"city":{"name":"Tokio"}}}]}

event: metadata
data: {"run_id":"..."}

event: end
data: {}
```

### 4) `POST /batch`

```json
{ "inputs": [ { "prompt": "Hallo" }, { "prompt": "Hauptstadt von Japan?" } ], "config": {} }
```

```json
{
  "output": [ { "response": "Hallo!" }, { "response": "Die Hauptstadt von Japan ist Tokio." } ],
  "callback_events": [],
  "metadata": { "run_ids": ["...", "..."], "feedback_tokens": [] }
}
```

Die Anzahl der Eingaben und die Nebenläufigkeit begrenzt du mit
`batch_inputs_limit` und `batch_max_concurrency` (siehe
[configuration.md](configuration.md)).

### 5) `POST /upload/{name}` (Multipart)

Lädt Bilder, Audio oder Dokumente per `multipart/form-data` hoch. Du
registrierst einen Handler pro Name; du kannst `/upload/image`,
`/upload/audio`, `/upload/document` usw. haben.

```python
@app.upload("image")
async def handle_image(payload: dict, context) -> dict:
    file_info = payload["files"]["file"]
    prompt = payload["fields"].get("prompt", "Beschreibe dieses Bild")
    return {"description": "Ein sonniger Strand", "filename": file_info["filename"]}
```

```bash
curl -X POST http://localhost:8080/upload/image -H "X-Kibo-Api-Key: sk-frontend-abc" \
     -F "file=@foto.jpg" -F "prompt=Beschreibe dieses Bild im Detail"
```

```javascript
const form = new FormData();
form.append("file", fileInput.files[0]);
form.append("prompt", "Beschreibe dieses Bild");
const res = await fetch("/upload/image", { method: "POST", body: form });
```

Was der Handler erhält, hängt von der Strategie (`upload_strategy`) ab:

```python
# memory (Kompatibilität)
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": 123456,
                    "data": b"...", "data_b64": "..."}}, "fields": {"prompt": "..."}}
# tempfile (Standard)
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": 123456,
                    "path": "/tmp/tmpabcd1234", "data_b64": "..."}}, "fields": {...}}
# stream
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": None,
                    "file": <UploadFile>}}, "fields": {...}}
```

Die Antwort hat dasselbe Envelope wie `/invoke` (`output`, `callback_events`,
`metadata`).

### 6) Schemas und Health

- `GET /input_schema`, `GET /output_schema`, `GET /config_schema`: JSON Schema,
  veröffentlicht auf Basis von `@app.entrypoint(input_schema=..., output_schema=...)`.
- `GET /ping` → `{"status": "Healthy"}` oder `{"status": "Busy"}`.

### 7) Tasks

- `GET /tasks`: aktive Tasks.
- `DELETE /tasks/{task_id}`: bricht einen Task des Eigentümers ab.

Beispiel für einen lang laufenden Task mit Abbruch: `examples/async_task_example.py`.

### 8) WebSocket

`WS /ws` für einen eigenen WebSocket-Handler. Mit `api_keys`
oder OAuth braucht die Verbindung dieselben Zugangsdaten in ihren Headern; ohne sie
wird sie mit Code 1008 geschlossen.

## Anpassung

### Eingabe und Ausgabe

Deklariere Pydantic-Verträge im Entrypoint; das Framework veröffentlicht sie
unter `/input_schema` und `/output_schema`:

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

Das äußere Envelope ist stabil (`{"input": ...}`, bei Batch `{"inputs": [...]}`);
das Format innerhalb von `input` bestimmst du selbst. Die Envelopes erlauben
zusätzliche Felder (`extra="allow"`), zusätzliche Metadaten stören also nicht.

### Authentifizierung per API-Key

```python
app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))
```

Der Key wird im Header `X-Kibo-Api-Key` übertragen, und der zugehörige
Bezeichner landet in `context.client_id`. `/ping` ist ausgenommen.

### OAuth (Azure Entra ID oder lokal)

Aktiviert wird es mit `oauth=OAuthConfig(...)` in `HttpServerParams`:

- `mode="azure"`: validiert Tokens von Entra ID (Issuer und Audience, RS256 mit JWKS).
- `mode="local"`: dekodiert ohne Prüfung der Signatur; nur für die Entwicklung.

Eine Anfrage ohne Bearer-Token erhält 401, über HTTP und über den WebSocket; `/ping`,
`/health` und `/.well-known/` bleiben öffentlich. Mit `required=False`
(`KIBO_OAUTH_REQUIRED`) wird sie ohne Identität durchgelassen: nur hinter einem Gateway
verwenden, das bereits authentifiziert. Sind auch `api_keys` gesetzt, genügt der Key.

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.oauth.config import OAuthConfig

app = KiboFwkRestApp(HttpServerParams(oauth=OAuthConfig(
    enabled=True, mode="azure",
    tenant_id="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx", audience="api://your-api",
    client_id="00000000-0000-0000-0000-000000000000", client_secret="...",  # nur für OBO
)))


@app.entrypoint
async def invoke(payload, context):
    return {"response": "ok", "user_email": context.user_email}
```

Die E-Mail-Adresse landet in `context.user_email` und die vollständigen Claims
in `context.oauth_claims`. Beispiele: `examples/oauth_server_local.py` +
`examples/oauth_client_local.py`, `examples/oauth_server_azure.py` +
`examples/oauth_client_azure.py`; der On-Behalf-Of-Flow zu Microsoft Graph in
`examples/obo_server_azure.py`.

### Request-Kontext

Die Handler erhalten `context` mit `request_id`, `session_id` (Header
`X-Session-Id`), `client_id`, `headers`, `user_email` und `oauth_claims` (wenn
OAuth aktiv ist). Um die LLM-Nutzung an die Logs anzuhängen:
`context._llm_usage = usage`.

### mTLS

Server und Client akzeptieren `mtls=True` oder eine `MTLSConfig`. Siehe
`examples/mtls_example.py`.

### Eigene Routen und Streams

Neben dem Entrypoint kannst du Routen mit eigenem Vertrag registrieren, zum
Beispiel den Endpoint `POST /agents/run_kibo_agent` aus den Chat-Beispielen:

```python
from kibo_fwk.schemas import AgentParams, ChatCompletionRequest, sse_stream_response


@app.route("/agents/run_kibo_agent", methods=["POST"],
           input_schema=ChatCompletionRequest[AgentParams])
async def run_agent(request: ChatCompletionRequest[AgentParams], context):
    return await sse_stream_response(my_stream(request))
```

Beispiele: `examples/custom_route_example.py`, `examples/custom_stream_example.py`
mit ihren Clients `custom_route_client.py` und `custom_stream_client.py`.

## REST-Beispiele

Alle verwenden `ChatCompletionRequest[AgentParams]` auf `POST /agents/run_kibo_agent`.

```bash
uv run python examples/rest_server_example.py       # ohne LLM; /agents/run_kibo_agent, /ping, /health, /docs
uv run python examples/rest_client_example.py       # typisierter Client und "Raw"-Client in camelCase
OPENAI_API_KEY=sk-... uv run python examples/stream_server_example.py   # mit echtem LLM
uv run python examples/stream_client_example.py     # interaktiver Client
```

Mit curl:

```bash
curl -N -X POST http://127.0.0.1:8080/agents/run_kibo_agent \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-4",
    "messages": [{"role": "user", "content": "Hallo"}],
    "agentParams": {
      "sessionId": "550e8400-e29b-41d4-a716-446655440000",
      "userId": "user-1",
      "kiboModelId": "660e8400-e29b-41d4-a716-446655440000",
      "userEmail": "user@example.com",
      "userName": "Testbenutzer",
      "customBotId": "770e8400-e29b-41d4-a716-446655440000",
      "collectionName": "demo_collection"
    }
  }'
```

SSE-Format, das alle Beispiele ausgeben:

```text
data: ["values", {"agent_start": true, "model": "gpt-4"}]

data: ["messages", {"content": "Hallo ", "type": "AIMessageChunk"}]

data: ["values", {"output": "Hallo, Welt!"}]
```

Delegation von Agent zu Agent in drei Terminals (`examples/remote_agent_example.py`
mit `specialist`, `orchestrator` und `client`): siehe das Beispiel selbst.

## Was schiefgehen kann

- **401 auf `/invoke`**: `X-Kibo-Api-Key` fehlt oder der Key steht nicht in
  `api_keys`. Bei aktivem OAuth wird das Bearer-Token nicht validiert (Issuer,
  Audience oder Signatur).
- **413 / 422 beim Hochladen von Dateien**: `max_upload_file_mb`,
  `max_upload_total_mb` oder `max_upload_files` wurde überschritten; mit
  `reject_on_limit=False` kürzt das Framework, statt abzulehnen.
- **504 auf `/invoke`**: der Handler wurde nicht innerhalb von `invoke_timeout_s` fertig.
- **Der Stream bricht nach 300 s ab**: `stream_timeout_s`; erhöhe den Wert für
  lange Antworten oder mobile Clients.
- **`data_b64` ist leer**: Die Datei überschreitet `upload_b64_max_mb`; nutze
  `path` (Strategie `tempfile`) oder `file` (Strategie `stream`).
- **`/docs` erscheint nicht**: wird nur im Debug-Modus veröffentlicht.
