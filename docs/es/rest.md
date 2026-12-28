# HTTP/REST

`KiboFwkRestApp` expone un agente por HTTP con envelopes compatibles con
LangServe: `/invoke`, `/stream`, `/stream_log`, `/batch`, `/upload/{name}`,
schemas, health, tareas y WebSocket. Este capítulo describe el contrato de cada
endpoint, cómo personalizar entrada, salida y autenticación, y los ejemplos.

## Casos de uso

### Un servidor mínimo

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))


@app.entrypoint
async def invoke(payload: dict, context) -> dict:
    return {"response": f"Hola, {payload.get('prompt', '')}", "called_by": context.client_id}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
```

### Cliente tipado

```python
from kibo_fwk import KiboFwkRestClient, HttpClientConfig

async with KiboFwkRestClient(config=HttpClientConfig(base_url="http://localhost:8080",
                                                     api_key="sk-frontend-abc")) as client:
    result = await client.invoke({"prompt": "Hola"})
    async for event in client.stream({"prompt": "Cuéntame un chiste"}):
        print(event)
```

## Contrato de endpoints

### 1) `POST /invoke`

Request:

```json
{ "input": { "prompt": "¿Cuál es la capital de Francia?" }, "config": {}, "kwargs": {} }
```

Response:

```json
{
  "output": {
    "response": "La capital de Francia es París.",
    "called_by": "web-app",
    "llm_usage": { "model": "gpt-4o-mini", "provider": "openai",
                   "input_tokens": 12, "output_tokens": 9, "total_tokens": 21 }
  },
  "callback_events": [],
  "metadata": { "run_id": "...", "feedback_tokens": [] }
}
```

### 2) `POST /stream` (SSE)

Request `{"input": {"prompt": "Cuéntame un chiste corto"}}`. Respuesta como
eventos SSE tipados:

```text
event: data
data: {"token":"Por"}

event: data
data: {"token":" qué"}

event: metadata
data: {"run_id":"..."}

event: end
data: {}
```

### 3) `POST /stream_log` (SSE con pasos intermedios)

Mismo request; la respuesta usa el formato de operaciones JSON Patch:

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
{ "inputs": [ { "prompt": "Hola" }, { "prompt": "¿Capital de Japón?" } ], "config": {} }
```

```json
{
  "output": [ { "response": "¡Hola!" }, { "response": "La capital de Japón es Tokio." } ],
  "callback_events": [],
  "metadata": { "run_ids": ["...", "..."], "feedback_tokens": [] }
}
```

El número de entradas y la concurrencia se limitan con `batch_inputs_limit` y
`batch_max_concurrency` (ver [configuration.md](configuration.md)).

### 5) `POST /upload/{name}` (multipart)

Sube imágenes, audio o documentos con `multipart/form-data`. Registra un
handler por nombre; puedes tener `/upload/image`, `/upload/audio`,
`/upload/document`, etc.

```python
@app.upload("image")
async def handle_image(payload: dict, context) -> dict:
    file_info = payload["files"]["file"]
    prompt = payload["fields"].get("prompt", "Describe esta imagen")
    return {"description": "Una playa soleada", "filename": file_info["filename"]}
```

```bash
curl -X POST http://localhost:8080/upload/image -H "X-Kibo-Api-Key: sk-frontend-abc" \
     -F "file=@foto.jpg" -F "prompt=Describe esta imagen con detalle"
```

```javascript
const form = new FormData();
form.append("file", fileInput.files[0]);
form.append("prompt", "Describe esta imagen");
const res = await fetch("/upload/image", { method: "POST", body: form });
```

Lo que recibe el handler depende de la estrategia (`upload_strategy`):

```python
# memory (compatibilidad)
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": 123456,
                    "data": b"...", "data_b64": "..."}}, "fields": {"prompt": "..."}}
# tempfile (por defecto)
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": 123456,
                    "path": "/tmp/tmpabcd1234", "data_b64": "..."}}, "fields": {...}}
# stream
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": None,
                    "file": <UploadFile>}}, "fields": {...}}
```

La respuesta lleva el mismo envelope que `/invoke` (`output`, `callback_events`,
`metadata`).

### 6) Schemas y salud

- `GET /input_schema`, `GET /output_schema`, `GET /config_schema`: JSON Schema
  publicado a partir de `@app.entrypoint(input_schema=..., output_schema=...)`.
- `GET /ping` → `{"status": "Healthy"}` o `{"status": "Busy"}`.

### 7) Tareas

- `GET /tasks`: tareas activas.
- `DELETE /tasks/{task_id}`: cancela una tarea del propietario.

Ejemplo de tarea larga con cancelación: `examples/async_task_example.py`.

### 8) WebSocket

`WS /ws` para un handler WebSocket propio. Con `api_keys`
u OAuth, la conexión necesita la misma credencial en sus cabeceras; sin ella se
cierra con el código 1008.

## Personalización

### Entrada y salida

Declara contratos Pydantic en el entrypoint; el framework los publica en
`/input_schema` y `/output_schema`:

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

El envelope externo es estable (`{"input": ...}`, `{"inputs": [...]}` en batch);
dentro de `input` decides tú el formato. Los envelopes admiten campos extra
(`extra="allow"`), así que metadatos adicionales no rompen.

### Autenticación por API key

```python
app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))
```

La clave viaja en la cabecera `X-Kibo-Api-Key` y el identificador asociado
queda en `context.client_id`. `/ping` está exento.

### OAuth (Azure Entra ID o local)

Se activa con `oauth=OAuthConfig(...)` en `HttpServerParams`:

- `mode="azure"`: valida tokens de Entra ID (issuer y audience, RS256 con JWKS).
- `mode="local"`: decodifica sin verificar la firma; solo para desarrollo.

Una petición sin bearer recibe un 401, por HTTP y por el WebSocket; `/ping`,
`/health` y `/.well-known/` siguen siendo públicos. Con `required=False`
(`KIBO_OAUTH_REQUIRED`) pasa sin identidad: úsalo solo detrás de un gateway que ya
autentique. Si además defines `api_keys`, basta con la clave.

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.oauth.config import OAuthConfig

app = KiboFwkRestApp(HttpServerParams(oauth=OAuthConfig(
    enabled=True, mode="azure",
    tenant_id="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx", audience="api://your-api",
    client_id="00000000-0000-0000-0000-000000000000", client_secret="...",  # solo para OBO
)))


@app.entrypoint
async def invoke(payload, context):
    return {"response": "ok", "user_email": context.user_email}
```

El email queda en `context.user_email` y los claims completos en
`context.oauth_claims`. Ejemplos: `examples/oauth_server_local.py` +
`examples/oauth_client_local.py`, `examples/oauth_server_azure.py` +
`examples/oauth_client_azure.py`; flujo On-Behalf-Of hacia Microsoft Graph en
`examples/obo_server_azure.py`.

### Contexto de request

Los handlers reciben `context` con `request_id`, `session_id` (cabecera
`X-Session-Id`), `client_id`, `headers`, `user_email` y `oauth_claims` (si
OAuth está activo). Para adjuntar uso de LLM a los logs:
`context._llm_usage = usage`.

### mTLS

Servidor y cliente aceptan `mtls=True` o un `MTLSConfig`. Ver
`examples/mtls_example.py`.

### Rutas y streams propios

Además del entrypoint puedes registrar rutas con contrato propio, por ejemplo
el endpoint `POST /agents/run_kibo_agent` de los ejemplos de chat:

```python
from kibo_fwk.schemas import AgentParams, ChatCompletionRequest, sse_stream_response


@app.route("/agents/run_kibo_agent", methods=["POST"],
           input_schema=ChatCompletionRequest[AgentParams])
async def run_agent(request: ChatCompletionRequest[AgentParams], context):
    return await sse_stream_response(my_stream(request))
```

Ejemplos: `examples/custom_route_example.py`, `examples/custom_stream_example.py`
con sus clientes `custom_route_client.py` y `custom_stream_client.py`.

## Ejemplos REST

Todos usan `ChatCompletionRequest[AgentParams]` sobre `POST /agents/run_kibo_agent`.

```bash
uv run python examples/rest_server_example.py       # sin LLM; /agents/run_kibo_agent, /ping, /health, /docs
uv run python examples/rest_client_example.py       # cliente tipado y cliente "raw" en camelCase
OPENAI_API_KEY=sk-... uv run python examples/stream_server_example.py   # con LLM real
uv run python examples/stream_client_example.py     # cliente interactivo
```

Con curl:

```bash
curl -N -X POST http://127.0.0.1:8080/agents/run_kibo_agent \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-4",
    "messages": [{"role": "user", "content": "Hola"}],
    "agentParams": {
      "sessionId": "550e8400-e29b-41d4-a716-446655440000",
      "userId": "user-1",
      "kiboModelId": "660e8400-e29b-41d4-a716-446655440000",
      "userEmail": "user@example.com",
      "userName": "Usuario de prueba",
      "customBotId": "770e8400-e29b-41d4-a716-446655440000",
      "collectionName": "demo_collection"
    }
  }'
```

Formato SSE que emiten todos los ejemplos:

```text
data: ["values", {"agent_start": true, "model": "gpt-4"}]

data: ["messages", {"content": "Hola ", "type": "AIMessageChunk"}]

data: ["values", {"output": "¡Hola, mundo!"}]
```

Delegación agente a agente en tres terminales (`examples/remote_agent_example.py`
con `specialist`, `orchestrator` y `client`): ver el propio ejemplo.

## Qué puede fallar

- **401 en `/invoke`**: falta `X-Kibo-Api-Key` o la clave no está en
  `api_keys`. Con OAuth activo, el bearer no valida (issuer, audience o firma).
- **413 / 422 al subir ficheros**: se supera `max_upload_file_mb`,
  `max_upload_total_mb` o `max_upload_files`; con `reject_on_limit=False` el
  framework recorta en vez de rechazar.
- **504 en `/invoke`**: el handler no terminó dentro de `invoke_timeout_s`.
- **El stream se corta a los 300 s**: `stream_timeout_s`; súbelo para
  respuestas largas o clientes móviles.
- **`data_b64` vacío**: el fichero supera `upload_b64_max_mb`; usa `path`
  (estrategia `tempfile`) o `file` (estrategia `stream`).
- **`/docs` no aparece**: solo se publica en modo debug.
