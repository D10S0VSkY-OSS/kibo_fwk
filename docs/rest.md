# HTTP/REST

`KiboFwkRestApp` exposes an agent over HTTP with LangServe-compatible
envelopes: `/invoke`, `/stream`, `/stream_log`, `/batch`, `/upload/{name}`,
schemas, health, tasks and WebSocket. This chapter describes the contract of
each endpoint, how to customize input, output and authentication, and the
examples.

## Use cases

### A minimal server

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))


@app.entrypoint
async def invoke(payload: dict, context) -> dict:
    return {"response": f"Hello, {payload.get('prompt', '')}", "called_by": context.client_id}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
```

### Typed client

```python
from kibo_fwk import KiboFwkRestClient, HttpClientConfig

async with KiboFwkRestClient(config=HttpClientConfig(base_url="http://localhost:8080",
                                                     api_key="sk-frontend-abc")) as client:
    result = await client.invoke({"prompt": "Hello"})
    async for event in client.stream({"prompt": "Tell me a joke"}):
        print(event)
```

## Endpoint contract

### 1) `POST /invoke`

Request:

```json
{ "input": { "prompt": "What is the capital of France?" }, "config": {}, "kwargs": {} }
```

Response:

```json
{
  "output": {
    "response": "The capital of France is Paris.",
    "called_by": "web-app",
    "llm_usage": { "model": "gpt-4o-mini", "provider": "openai",
                   "input_tokens": 12, "output_tokens": 9, "total_tokens": 21 }
  },
  "callback_events": [],
  "metadata": { "run_id": "...", "feedback_tokens": [] }
}
```

### 2) `POST /stream` (SSE)

Request `{"input": {"prompt": "Tell me a short joke"}}`. The response is sent as
typed SSE events:

```text
event: data
data: {"token":"Why"}

event: data
data: {"token":" did"}

event: metadata
data: {"run_id":"..."}

event: end
data: {}
```

### 3) `POST /stream_log` (SSE with intermediate steps)

Same request; the response uses the JSON Patch operations format:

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
{ "inputs": [ { "prompt": "Hello" }, { "prompt": "Capital of Japan?" } ], "config": {} }
```

```json
{
  "output": [ { "response": "Hello!" }, { "response": "The capital of Japan is Tokyo." } ],
  "callback_events": [],
  "metadata": { "run_ids": ["...", "..."], "feedback_tokens": [] }
}
```

The number of inputs and the concurrency are limited with `batch_inputs_limit`
and `batch_max_concurrency` (see [configuration.md](configuration.md)).

### 5) `POST /upload/{name}` (multipart)

Upload images, audio or documents with `multipart/form-data`. You register one
handler per name; you can have `/upload/image`, `/upload/audio`,
`/upload/document`, and so on.

```python
@app.upload("image")
async def handle_image(payload: dict, context) -> dict:
    file_info = payload["files"]["file"]
    prompt = payload["fields"].get("prompt", "Describe this image")
    return {"description": "A sunny beach", "filename": file_info["filename"]}
```

```bash
curl -X POST http://localhost:8080/upload/image -H "X-Kibo-Api-Key: sk-frontend-abc" \
     -F "file=@foto.jpg" -F "prompt=Describe this image in detail"
```

```javascript
const form = new FormData();
form.append("file", fileInput.files[0]);
form.append("prompt", "Describe this image");
const res = await fetch("/upload/image", { method: "POST", body: form });
```

What the handler receives depends on the strategy (`upload_strategy`):

```python
# memory (compatibility)
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": 123456,
                    "data": b"...", "data_b64": "..."}}, "fields": {"prompt": "..."}}
# tempfile (default)
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": 123456,
                    "path": "/tmp/tmpabcd1234", "data_b64": "..."}}, "fields": {...}}
# stream
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": None,
                    "file": <UploadFile>}}, "fields": {...}}
```

The response uses the same envelope as `/invoke` (`output`, `callback_events`,
`metadata`).

### 6) Schemas and health

- `GET /input_schema`, `GET /output_schema`, `GET /config_schema`: JSON Schema
  published from `@app.entrypoint(input_schema=..., output_schema=...)`.
- `GET /ping` → `{"status": "Healthy"}` or `{"status": "Busy"}`.

### 7) Tasks

- `GET /tasks`: active tasks.
- `DELETE /tasks/{task_id}`: cancels a task owned by the caller.

Example of a long-running task with cancellation: `examples/async_task_example.py`.

### 8) WebSocket

`WS /ws` for your own WebSocket handler. With `api_keys`
or OAuth, the connection needs the same credential in its headers; without it, it is
closed with code 1008.

## Customization

### Input and output

Declare Pydantic contracts on the entrypoint; the framework publishes them at
`/input_schema` and `/output_schema`:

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

The outer envelope is stable (`{"input": ...}`, `{"inputs": [...]}` in batch);
you decide the format inside `input`. Envelopes accept extra fields
(`extra="allow"`), so additional metadata does not break anything.

### API key authentication

```python
app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))
```

The key travels in the `X-Kibo-Api-Key` header and the associated identifier
ends up in `context.client_id`. `/ping` is exempt.

### OAuth (Azure Entra ID or local)

Enable it with `oauth=OAuthConfig(...)` in `HttpServerParams`:

- `mode="azure"`: validates Entra ID tokens (issuer and audience, RS256 with JWKS).
- `mode="local"`: decodes without verifying the signature; for development only.

A request without a bearer token gets a 401, on HTTP and on the WebSocket;
`/ping`, `/health` and `/.well-known/` stay public. With `required=False`
(`KIBO_OAUTH_REQUIRED`) it goes through without identity: use that only behind a
gateway that already authenticates. If you also set `api_keys`, the key is enough.

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.oauth.config import OAuthConfig

app = KiboFwkRestApp(HttpServerParams(oauth=OAuthConfig(
    enabled=True, mode="azure",
    tenant_id="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx", audience="api://your-api",
    client_id="00000000-0000-0000-0000-000000000000", client_secret="...",  # only for OBO
)))


@app.entrypoint
async def invoke(payload, context):
    return {"response": "ok", "user_email": context.user_email}
```

The email ends up in `context.user_email` and the full claims in
`context.oauth_claims`. Examples: `examples/oauth_server_local.py` +
`examples/oauth_client_local.py`, `examples/oauth_server_azure.py` +
`examples/oauth_client_azure.py`; the On-Behalf-Of flow to Microsoft Graph is in
`examples/obo_server_azure.py`.

### Request context

Handlers receive a `context` with `request_id`, `session_id` (the
`X-Session-Id` header), `client_id`, `headers`, `user_email` and `oauth_claims`
(if OAuth is enabled). To attach LLM usage to the logs:
`context._llm_usage = usage`.

### mTLS

Server and client accept `mtls=True` or an `MTLSConfig`. See
`examples/mtls_example.py`.

### Custom routes and streams

Besides the entrypoint you can register routes with your own contract, for
example the `POST /agents/run_kibo_agent` endpoint from the chat examples:

```python
from kibo_fwk.schemas import AgentParams, ChatCompletionRequest, sse_stream_response


@app.route("/agents/run_kibo_agent", methods=["POST"],
           input_schema=ChatCompletionRequest[AgentParams])
async def run_agent(request: ChatCompletionRequest[AgentParams], context):
    return await sse_stream_response(my_stream(request))
```

Examples: `examples/custom_route_example.py`, `examples/custom_stream_example.py`
with their clients `custom_route_client.py` and `custom_stream_client.py`.

## REST examples

All of them use `ChatCompletionRequest[AgentParams]` on `POST /agents/run_kibo_agent`.

```bash
uv run python examples/rest_server_example.py       # no LLM; /agents/run_kibo_agent, /ping, /health, /docs
uv run python examples/rest_client_example.py       # typed client and a "raw" camelCase client
OPENAI_API_KEY=sk-... uv run python examples/stream_server_example.py   # with a real LLM
uv run python examples/stream_client_example.py     # interactive client
```

With curl:

```bash
curl -N -X POST http://127.0.0.1:8080/agents/run_kibo_agent \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-4",
    "messages": [{"role": "user", "content": "Hello"}],
    "agentParams": {
      "sessionId": "550e8400-e29b-41d4-a716-446655440000",
      "userId": "user-1",
      "kiboModelId": "660e8400-e29b-41d4-a716-446655440000",
      "userEmail": "user@example.com",
      "userName": "Test user",
      "customBotId": "770e8400-e29b-41d4-a716-446655440000",
      "collectionName": "demo_collection"
    }
  }'
```

SSE format emitted by all the examples:

```text
data: ["values", {"agent_start": true, "model": "gpt-4"}]

data: ["messages", {"content": "Hello ", "type": "AIMessageChunk"}]

data: ["values", {"output": "Hello, world!"}]
```

Agent-to-agent delegation across three terminals
(`examples/remote_agent_example.py` with `specialist`, `orchestrator` and
`client`): see the example itself.

## What can go wrong

- **401 on `/invoke`**: `X-Kibo-Api-Key` is missing or the key is not in
  `api_keys`. With OAuth enabled, the bearer token does not validate (issuer,
  audience or signature).
- **413 / 422 when uploading files**: `max_upload_file_mb`,
  `max_upload_total_mb` or `max_upload_files` is exceeded; with
  `reject_on_limit=False` the framework truncates instead of rejecting.
- **504 on `/invoke`**: the handler did not finish within `invoke_timeout_s`.
- **The stream is cut at 300 s**: `stream_timeout_s`; raise it for long
  responses or mobile clients.
- **Empty `data_b64`**: the file exceeds `upload_b64_max_mb`; use `path`
  (`tempfile` strategy) or `file` (`stream` strategy).
- **`/docs` does not appear**: it is only published in debug mode.
