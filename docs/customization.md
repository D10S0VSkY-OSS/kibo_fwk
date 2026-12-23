# Customization

The framework fixes the HTTP envelope and security; almost everything else is
yours: the shape of `input` and `output`, additional routes, the ASGI server,
guardrails or your own metrics. This chapter lists those extension points and
catalogs the examples in `examples/`.

## How to customize without leaving the framework

### 1. The inner shape of `input`

The frontend keeps the envelope (`{"input": ...}`); you decide the content:
`{"input": {"prompt": "..."}}`, `{"input": {"messages": [...]}}` or
`{"input": {"my_domain_payload": {...}}}`.

### 2. The `output` format

The handler returns any JSON-serializable structure. With Pydantic, return
`model_dump()` or declare `output_schema=` on the entrypoint.

### 3. Extra fields

The envelopes (`InvokeRequest`, `BatchRequest`, …) use `extra="allow"`:
additional metadata does not break anything.

### 4. Compatibility adapters

Expose additional routes (`/agents/run_kibo_agent`, `/v1/chat/completions`)
and map that contract to your internal flow, as in
`examples/stream_server_example.py` and `examples/openai_compat_app.py`.

```python
@app.route("/v1/chat/completions", methods=["POST"])
async def openai_compat(request, context):
    ...
```

### 5. Sync and async handlers

Both are supported. Use async for clients and for network or disk operations.

### 6. Binary files

`@app.upload("name")` receives images, audio or documents over
`multipart/form-data`. See `examples/multipart_example.py` and
[rest.md](rest.md).

### 7. ASGI server

```python
app.run(server="uvicorn")    # default
app.run(server="hypercorn")  # HTTP/2, HTTP/3
```

### 8. Guardrails

```python
from kibo_fwk.guardrails import GuardrailsMiddleware, create_rails

guard = GuardrailsMiddleware(create_rails("openai/gpt-4o-mini"))


@app.entrypoint
@guard
async def invoke(payload, context):
    ...  # validated input, sanitized output
```

Custom Colang rules or configuration from disk: [evaluation.md](evaluation.md).

### 9. Custom eval metrics

```python
from deepeval.metrics import AnswerRelevancyMetric
from kibo_fwk.eval import deepeval_evaluate

custom = AnswerRelevancyMetric(threshold=0.9, model="gpt-4o")
results = deepeval_evaluate(test_cases=[tc], metrics=[custom])
```

### 10. Service security

For a service with users and permissions, use `create_service_app` instead of
`KiboFwkRestApp`, with your resolvers (`SessionCookieResolver`,
`BearerResolver`, `InternalKeyResolver`, `ServiceKeyResolver` or your own that
implements `Resolver`) and `Security(current_principal, scopes=[...])` on every
endpoint. Details in [install.md](install.md).

Header names are configurable so they can coexist with clients that already
exist: `InternalKeyResolver(expected, header="X-My-Key", also=("X-Old-Key",))`
and `ServiceKeyResolver(keys, header=..., on_behalf_of_header=..., also=..., on_behalf_of_also=...)`.
`header` is the primary name; `also` lists the previous names, which are still
accepted. The same goes for the session: `CookiePolicy(name=...)` and
`RedisSessionStore(redis, idle_seconds, prefix=...)` keep the cookie and the
Redis keys of a previous deployment, so nobody loses their session when you
migrate.

### 11. Your own configuration

Extend `KiboSettings` with your fields and explicit aliases; no
`os.environ` in business code ([configuration.md](configuration.md)).

## Examples table

All of them live in `examples/` and are launched with `uv run python examples/<file>`
(or `uv run kibo start examples/<file>`). `uv run kibo check-examples`
starts each server in the table and checks `/ping`.

| Case | File | Extra |
|---|---|---|
| REST server (custom bot, no LLM) | `examples/rest_server_example.py` | core |
| REST client (typed and raw) | `examples/rest_client_example.py` | core |
| REST server with Hypercorn | `examples/rest_hypercorn_example.py` | `[hypercorn]` |
| Stream server (real LLM) | `examples/stream_server_example.py` | `[examples]` |
| Interactive stream client | `examples/stream_client_example.py` | core |
| Custom route and stream | `examples/custom_route_example.py`, `examples/custom_stream_example.py` (+ clients) | core |
| Long task with cancellation | `examples/async_task_example.py` | core |
| Remote agent to agent | `examples/remote_agent_example.py` | core |
| OpenAI-compatible endpoint | `examples/openai_compat_app.py`, `examples/openai_compat_client.py` | `[examples]` |
| Multipart upload | `examples/multipart_example.py` | core |
| Local OAuth (server and client) | `examples/oauth_server_local.py`, `examples/oauth_client_local.py` | core |
| Azure OAuth (server and client) | `examples/oauth_server_azure.py`, `examples/oauth_client_azure.py` | core |
| OAuth OBO to Graph | `examples/obo_server_azure.py` | core |
| mTLS | `examples/mtls_example.py` | core |
| A2A server and client | `examples/a2a_server_example.py`, `examples/a2a_client_example.py` | `[a2a]` |
| MCP server and client | `examples/mcp_server_example.py`, `examples/mcp_client_example.py` | `[mcp]` |
| Stateful MCP SSE | `examples/mcp_server_stateful_sse_example.py`, `examples/mcp_client_stateful_sse_example.py` | `[mcp]` |
| Stateless MCP JSON | `examples/mcp_server_stateless_json_example.py`, `examples/mcp_client_stateless_json_example.py` | `[mcp]` |
| MCP skills, prompts, events and questions | `examples/mcp_features_server.py`, `examples/mcp_features_client.py` | `[mcp-events]` |
| AG-UI server | `examples/agui_server_example.py` | `[agui]` |
| AG-UI as a route in FastAPI | `examples/agui_fastapi_route_example.py` | `[agui]` |
| CopilotKit frontend (Next.js) | `examples/copilotkit_ui/` | Node |
| Multi-protocol (AG-UI + A2A + MCP) | `examples/multiprotocol_agent/` | `[agui]` `[a2a]` `[mcp]` |
| Langfuse (observability) | `examples/langfuse_example.py` | `[langfuse]` |
| Versioned prompts | `examples/prompts_example.py` | `[langfuse]` |
| Instructor | `examples/instructor_example.py` | `[instructor]` |
| Short and long memory | `examples/memory_example.py` | `[memory]` |
| Local and Redis cache | `examples/cache_example.py` | `[cache]` |
| Combined eval (DeepEval + RAGAS) | `examples/eval_example.py` | `[eval]` |
| RAGAS (pytest) | `examples/ragas_example.py` | `[ragas]` |
| NeMo guardrails | `examples/guardrails_example.py`, `examples/guardrails_config/` | `[guardrails]` |

`kibo check-examples` skips the ones that require external infrastructure
(`guardrails_example.py`, `mtls_example.py`, `oauth_server_azure.py`,
`obo_server_azure.py`) and marks as `SKIP` the ones that fail because of an
extra that is not installed.

## What can go wrong

- **An example does not start because of `ModuleNotFoundError`**: install the
  extra from the table; `check-examples` reports it as
  `SKIP (No module named ...)`.
- **IDE warnings about imports**: extras not installed in that environment;
  they do not affect execution.
