# 08 · Personalización, Chainlit y tabla de ejemplos

El framework fija el envelope HTTP y la seguridad; casi todo lo demás es tuyo:
la forma de `input` y `output`, rutas adicionales, servidor ASGI, guardrails o
métricas propias. Este capítulo enumera esos puntos de extensión, muestra la
UI de Chainlit y cataloga los ejemplos de `examples/`.

## Chainlit como UI de pruebas

```bash
uv add "kibo-fwk[examples]"
OPENAI_API_KEY=sk-... uv run python examples/stream_server_example.py   # 1) servidor de streaming
uv run chainlit run examples/chainlit_example.py                         # 2) UI en http://localhost:8000
```

`chainlit_example.py` consume el stream SSE de `/agents/run_kibo_agent` y
pinta los tokens a medida que llegan. Es la forma más rápida de probar un
agente sin montar un frontend.

## Cómo personalizar sin salirte del framework

### 1. La forma interna de `input`

El frontend mantiene el envelope (`{"input": ...}`); tú decides el contenido:
`{"input": {"prompt": "..."}}`, `{"input": {"messages": [...]}}` o
`{"input": {"my_domain_payload": {...}}}`.

### 2. El formato de `output`

El handler devuelve cualquier estructura serializable a JSON. Con Pydantic,
devuelve `model_dump()` o declara `output_schema=` en el entrypoint.

### 3. Campos extra

Los envelopes (`InvokeRequest`, `BatchRequest`, …) usan `extra="allow"`:
metadatos adicionales no rompen.

### 4. Adaptadores de compatibilidad

Expón rutas adicionales (`/agents/run_kibo_agent`, `/v1/chat/completions`)
y mapea ese contrato a tu flujo interno, como en
`examples/stream_server_example.py` y `examples/openai_compat_app.py`.

```python
@app.route("/v1/chat/completions", methods=["POST"])
async def openai_compat(request, context):
    ...
```

### 5. Handlers sync y async

Ambos se admiten. Para clientes y operaciones de red o disco, async.

### 6. Ficheros binarios

`@app.upload("name")` recibe imágenes, audio o documentos por
`multipart/form-data`. Ver `examples/multipart_example.py` y
[02-http-rest.md](02-http-rest.md).

### 7. Servidor ASGI

```python
app.run(server="uvicorn")    # por defecto
app.run(server="hypercorn")  # HTTP/2, HTTP/3
```

### 8. Guardrails

```python
from kibo_fwk.guardrails import GuardrailsMiddleware, create_rails

guard = GuardrailsMiddleware(create_rails("openai/gpt-4o-mini"))


@app.entrypoint
@guard
async def invoke(payload, context):
    ...  # entrada validada, salida saneada
```

Reglas Colang propias o configuración desde disco: [07-eval-guardrails.md](07-eval-guardrails.md).

### 9. Métricas propias en eval

```python
from deepeval.metrics import AnswerRelevancyMetric
from kibo_fwk.eval import deepeval_evaluate

custom = AnswerRelevancyMetric(threshold=0.9, model="gpt-4o")
results = deepeval_evaluate(test_cases=[tc], metrics=[custom])
```

### 10. Seguridad de servicio

Para un servicio con usuarios y permisos, en vez de `KiboFwkRestApp` usa
`create_service_app` con tus resolutores (`SessionCookieResolver`,
`BearerResolver`, `InternalKeyResolver`, `ServiceKeyResolver` o uno propio
que implemente `Resolver`) y `Security(current_principal, scopes=[...])` en
cada endpoint. Detalle en [01-instalacion.md](01-instalacion.md).

Los nombres de cabecera son configurables para convivir con clientes que ya
existían: `InternalKeyResolver(expected, header="X-Mi-Clave", also=("X-Clave-Antigua",))`
y `ServiceKeyResolver(keys, header=..., on_behalf_of_header=..., also=..., on_behalf_of_also=...)`.
`header` es el nombre principal; `also` son los nombres anteriores, que se
siguen aceptando. Igual con la sesión: `CookiePolicy(name=...)` y
`RedisSessionStore(redis, idle_seconds, prefix=...)` mantienen la cookie y las
claves de Redis de un despliegue anterior, así nadie pierde la sesión al migrar.

### 11. Configuración propia

Extiende `KiboSettings` con tus campos y alias explícitos; nada de
`os.environ` en el código de negocio ([03-configuracion.md](03-configuracion.md)).

## Tabla de ejemplos

Todos viven en `examples/` y se lanzan con `uv run python examples/<fichero>`
(o `uv run kibo start examples/<fichero>`). `uv run kibo check-examples`
arranca cada servidor de la tabla y comprueba `/ping`.

| Caso | Fichero | Extra |
|---|---|---|
| Servidor REST (custom bot, sin LLM) | `examples/rest_server_example.py` | core |
| Cliente REST (tipado y raw) | `examples/rest_client_example.py` | core |
| Servidor REST con Hypercorn | `examples/rest_hypercorn_example.py` | `[hypercorn]` |
| Stream server (LLM real) | `examples/stream_server_example.py` | `[examples]` |
| Stream client interactivo | `examples/stream_client_example.py` | core |
| Ruta y stream personalizados | `examples/custom_route_example.py`, `examples/custom_stream_example.py` (+ clientes) | core |
| Tarea larga con cancelación | `examples/async_task_example.py` | core |
| Agente a agente remoto | `examples/remote_agent_example.py` | core |
| Endpoint compatible OpenAI | `examples/openai_compat_app.py`, `examples/openai_compat_client.py` | `[examples]` |
| Subida multipart | `examples/multipart_example.py` | core |
| OAuth local (servidor y cliente) | `examples/oauth_server_local.py`, `examples/oauth_client_local.py` | core |
| OAuth Azure (servidor y cliente) | `examples/oauth_server_azure.py`, `examples/oauth_client_azure.py` | core |
| OAuth OBO hacia Graph | `examples/obo_server_azure.py` | core |
| mTLS | `examples/mtls_example.py` | core |
| A2A servidor y cliente | `examples/a2a_server_example.py`, `examples/a2a_client_example.py` | `[a2a]` |
| MCP servidor y cliente | `examples/mcp_server_example.py`, `examples/mcp_client_example.py` | `[mcp]` |
| MCP SSE con estado | `examples/mcp_server_stateful_sse_example.py`, `examples/mcp_client_stateful_sse_example.py` | `[mcp]` |
| MCP JSON sin estado | `examples/mcp_server_stateless_json_example.py`, `examples/mcp_client_stateless_json_example.py` | `[mcp]` |
| AG-UI servidor | `examples/agui_server_example.py` | `[agui]` |
| AG-UI como ruta en FastAPI | `examples/agui_fastapi_route_example.py` | `[agui]` |
| Frontend CopilotKit (Next.js) | `examples/copilotkit_ui/` | Node |
| Multi-protocolo (AG-UI + A2A + MCP) | `examples/multiprotocol_agent/` | `[agui]` `[a2a]` `[mcp]` |
| Langfuse (observabilidad) | `examples/langfuse_example.py` | `[langfuse]` |
| Prompts versionados | `examples/prompts_example.py` | `[langfuse]` |
| Instructor | `examples/instructor_example.py` | `[instructor]` |
| Memoria corta y larga | `examples/memory_example.py` | `[memory]` |
| Caché local y Redis | `examples/cache_example.py` | `[cache]` |
| Eval combinado (DeepEval + RAGAS) | `examples/eval_example.py` | `[eval]` |
| RAGAS (pytest) | `examples/ragas_example.py` | `[ragas]` |
| Guardrails NeMo | `examples/guardrails_example.py`, `examples/guardrails_config/` | `[guardrails]` |
| Chainlit UI | `examples/chainlit_example.py` | `[examples]` |

`kibo check-examples` omite los que exigen infraestructura externa
(`guardrails_example.py`, `mtls_example.py`, `oauth_server_azure.py`,
`obo_server_azure.py`) y marca como `SKIP` los que fallan por un extra no
instalado.

## Qué puede fallar

- **Un ejemplo no arranca por `ModuleNotFoundError`**: instala el extra de la
  tabla; `check-examples` lo reporta como `SKIP (No module named ...)`.
- **Chainlit no conecta**: el servidor de streaming debe estar en el puerto
  8080 antes de abrir la UI.
- **Los avisos del IDE sobre imports**: extras no instalados en ese entorno;
  no afectan a la ejecución.
