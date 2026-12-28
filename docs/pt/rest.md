# HTTP/REST

O `KiboFwkRestApp` expõe um agente por HTTP com envelopes compatíveis com
LangServe: `/invoke`, `/stream`, `/stream_log`, `/batch`, `/upload/{name}`,
schemas, health, tarefas e WebSocket. Este capítulo descreve o contrato de cada
endpoint, como personalizar entrada, saída e autenticação, e os exemplos.

## Casos de uso

### Um servidor mínimo

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))


@app.entrypoint
async def invoke(payload: dict, context) -> dict:
    return {"response": f"Olá, {payload.get('prompt', '')}", "called_by": context.client_id}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
```

### Cliente tipado

```python
from kibo_fwk import KiboFwkRestClient, HttpClientConfig

async with KiboFwkRestClient(config=HttpClientConfig(base_url="http://localhost:8080",
                                                     api_key="sk-frontend-abc")) as client:
    result = await client.invoke({"prompt": "Olá"})
    async for event in client.stream({"prompt": "Conte uma piada"}):
        print(event)
```

## Contrato dos endpoints

### 1) `POST /invoke`

Request:

```json
{ "input": { "prompt": "Qual é a capital da França?" }, "config": {}, "kwargs": {} }
```

Response:

```json
{
  "output": {
    "response": "A capital da França é Paris.",
    "called_by": "web-app",
    "llm_usage": { "model": "gpt-4o-mini", "provider": "openai",
                   "input_tokens": 12, "output_tokens": 9, "total_tokens": 21 }
  },
  "callback_events": [],
  "metadata": { "run_id": "...", "feedback_tokens": [] }
}
```

### 2) `POST /stream` (SSE)

Request `{"input": {"prompt": "Conte uma piada curta"}}`. A resposta vem como
eventos SSE tipados:

```text
event: data
data: {"token":"Por"}

event: data
data: {"token":" que"}

event: metadata
data: {"run_id":"..."}

event: end
data: {}
```

### 3) `POST /stream_log` (SSE com passos intermediários)

Mesmo request; a resposta usa o formato de operações JSON Patch:

```text
event: data
data: {"ops":[{"op":"replace","path":"","value":{"city":{"name":"Tóquio"}}}]}

event: metadata
data: {"run_id":"..."}

event: end
data: {}
```

### 4) `POST /batch`

```json
{ "inputs": [ { "prompt": "Olá" }, { "prompt": "Qual é a capital do Japão?" } ], "config": {} }
```

```json
{
  "output": [ { "response": "Olá!" }, { "response": "A capital do Japão é Tóquio." } ],
  "callback_events": [],
  "metadata": { "run_ids": ["...", "..."], "feedback_tokens": [] }
}
```

O número de entradas e a concorrência são limitados por `batch_inputs_limit` e
`batch_max_concurrency` (veja [configuration.md](configuration.md)).

### 5) `POST /upload/{name}` (multipart)

Envie imagens, áudio ou documentos com `multipart/form-data`. Registre um
handler por nome; você pode ter `/upload/image`, `/upload/audio`,
`/upload/document`, etc.

```python
@app.upload("image")
async def handle_image(payload: dict, context) -> dict:
    file_info = payload["files"]["file"]
    prompt = payload["fields"].get("prompt", "Descreva esta imagem")
    return {"description": "Uma praia ensolarada", "filename": file_info["filename"]}
```

```bash
curl -X POST http://localhost:8080/upload/image -H "X-Kibo-Api-Key: sk-frontend-abc" \
     -F "file=@foto.jpg" -F "prompt=Descreva esta imagem em detalhes"
```

```javascript
const form = new FormData();
form.append("file", fileInput.files[0]);
form.append("prompt", "Descreva esta imagem");
const res = await fetch("/upload/image", { method: "POST", body: form });
```

O que o handler recebe depende da estratégia (`upload_strategy`):

```python
# memory (compatibilidade)
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": 123456,
                    "data": b"...", "data_b64": "..."}}, "fields": {"prompt": "..."}}
# tempfile (padrão)
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": 123456,
                    "path": "/tmp/tmpabcd1234", "data_b64": "..."}}, "fields": {...}}
# stream
{"files": {"file": {"filename": "foto.jpg", "content_type": "image/jpeg", "size": None,
                    "file": <UploadFile>}}, "fields": {...}}
```

A resposta traz o mesmo envelope do `/invoke` (`output`, `callback_events`,
`metadata`).

### 6) Schemas e health

- `GET /input_schema`, `GET /output_schema`, `GET /config_schema`: JSON Schema
  publicado a partir de `@app.entrypoint(input_schema=..., output_schema=...)`.
- `GET /ping` → `{"status": "Healthy"}` ou `{"status": "Busy"}`.

### 7) Tarefas

- `GET /tasks`: tarefas ativas.
- `DELETE /tasks/{task_id}`: cancela uma tarefa do proprietário.

Exemplo de tarefa longa com cancelamento: `examples/async_task_example.py`.

### 8) WebSocket

`WS /ws` para um handler WebSocket próprio. Com `api_keys`
ou OAuth, a ligação precisa da mesma credencial nos cabeçalhos; sem ela, é fechada com
o código 1008.

## Personalização

### Entrada e saída

Declare contratos Pydantic no entrypoint; o framework os publica em
`/input_schema` e `/output_schema`:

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

O envelope externo é estável (`{"input": ...}`, `{"inputs": [...]}` no batch);
dentro de `input`, o formato é você quem decide. Os envelopes aceitam campos
extras (`extra="allow"`), então metadados adicionais não quebram nada.

### Autenticação por API key

```python
app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))
```

A chave viaja no header `X-Kibo-Api-Key` e o identificador associado
fica em `context.client_id`. O `/ping` é isento.

### OAuth (Azure Entra ID ou local)

É ativado com `oauth=OAuthConfig(...)` em `HttpServerParams`:

- `mode="azure"`: valida tokens do Entra ID (issuer e audience, RS256 com JWKS).
- `mode="local"`: decodifica sem verificar a assinatura; apenas para desenvolvimento.

Um pedido sem bearer recebe um 401, por HTTP e pelo WebSocket; `/ping`, `/health` e
`/.well-known/` continuam públicos. Com `required=False` (`KIBO_OAUTH_REQUIRED`) passa
sem identidade: use-o apenas atrás de um gateway que já autentique. Se também definir
`api_keys`, basta a chave.

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.oauth.config import OAuthConfig

app = KiboFwkRestApp(HttpServerParams(oauth=OAuthConfig(
    enabled=True, mode="azure",
    tenant_id="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx", audience="api://your-api",
    client_id="00000000-0000-0000-0000-000000000000", client_secret="...",  # apenas para OBO
)))


@app.entrypoint
async def invoke(payload, context):
    return {"response": "ok", "user_email": context.user_email}
```

O e-mail fica em `context.user_email` e os claims completos em
`context.oauth_claims`. Exemplos: `examples/oauth_server_local.py` +
`examples/oauth_client_local.py`, `examples/oauth_server_azure.py` +
`examples/oauth_client_azure.py`; fluxo On-Behalf-Of para o Microsoft Graph em
`examples/obo_server_azure.py`.

### Contexto do request

Os handlers recebem um `context` com `request_id`, `session_id` (header
`X-Session-Id`), `client_id`, `headers`, `user_email` e `oauth_claims` (se o
OAuth estiver ativo). Para anexar o uso do LLM aos logs:
`context._llm_usage = usage`.

### mTLS

Servidor e cliente aceitam `mtls=True` ou um `MTLSConfig`. Veja
`examples/mtls_example.py`.

### Rotas e streams próprios

Além do entrypoint, você pode registrar rotas com contrato próprio, por exemplo
o endpoint `POST /agents/run_kibo_agent` dos exemplos de chat:

```python
from kibo_fwk.schemas import AgentParams, ChatCompletionRequest, sse_stream_response


@app.route("/agents/run_kibo_agent", methods=["POST"],
           input_schema=ChatCompletionRequest[AgentParams])
async def run_agent(request: ChatCompletionRequest[AgentParams], context):
    return await sse_stream_response(my_stream(request))
```

Exemplos: `examples/custom_route_example.py`, `examples/custom_stream_example.py`
com seus clientes `custom_route_client.py` e `custom_stream_client.py`.

## Exemplos REST

Todos usam `ChatCompletionRequest[AgentParams]` em `POST /agents/run_kibo_agent`.

```bash
uv run python examples/rest_server_example.py       # sem LLM; /agents/run_kibo_agent, /ping, /health, /docs
uv run python examples/rest_client_example.py       # cliente tipado e cliente "raw" em camelCase
OPENAI_API_KEY=sk-... uv run python examples/stream_server_example.py   # com LLM real
uv run python examples/stream_client_example.py     # cliente interativo
```

Com curl:

```bash
curl -N -X POST http://127.0.0.1:8080/agents/run_kibo_agent \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-4",
    "messages": [{"role": "user", "content": "Olá"}],
    "agentParams": {
      "sessionId": "550e8400-e29b-41d4-a716-446655440000",
      "userId": "user-1",
      "kiboModelId": "660e8400-e29b-41d4-a716-446655440000",
      "userEmail": "user@example.com",
      "userName": "Usuário de teste",
      "customBotId": "770e8400-e29b-41d4-a716-446655440000",
      "collectionName": "demo_collection"
    }
  }'
```

Formato SSE emitido por todos os exemplos:

```text
data: ["values", {"agent_start": true, "model": "gpt-4"}]

data: ["messages", {"content": "Olá ", "type": "AIMessageChunk"}]

data: ["values", {"output": "Olá, mundo!"}]
```

Delegação agente a agente em três terminais (`examples/remote_agent_example.py`
com `specialist`, `orchestrator` e `client`): veja o próprio exemplo.

## O que pode dar errado

- **401 no `/invoke`**: falta o `X-Kibo-Api-Key` ou a chave não está em
  `api_keys`. Com OAuth ativo, o bearer não valida (issuer, audience ou assinatura).
- **413 / 422 ao enviar arquivos**: `max_upload_file_mb`,
  `max_upload_total_mb` ou `max_upload_files` foi excedido; com `reject_on_limit=False` o
  framework trunca em vez de rejeitar.
- **504 no `/invoke`**: o handler não terminou dentro de `invoke_timeout_s`.
- **O stream é cortado aos 300 s**: é o `stream_timeout_s`; aumente-o para
  respostas longas ou clientes mobile.
- **`data_b64` vazio**: o arquivo excede `upload_b64_max_mb`; use `path`
  (estratégia `tempfile`) ou `file` (estratégia `stream`).
- **`/docs` não aparece**: só é publicado em modo debug.
