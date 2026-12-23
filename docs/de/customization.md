# Anpassung

Das Framework legt das HTTP-Envelope und die Sicherheit fest; fast alles andere
gehört dir: die Form von `input` und `output`, zusätzliche Routen, ASGI-Server,
Guardrails oder eigene Metriken. Dieses Kapitel zählt diese Erweiterungspunkte
auf und katalogisiert die Beispiele in `examples/`.

## Wie du anpasst, ohne das Framework zu verlassen

### 1. Die interne Form von `input`

Das Frontend behält das Envelope (`{"input": ...}`); den Inhalt bestimmst du:
`{"input": {"prompt": "..."}}`, `{"input": {"messages": [...]}}` oder
`{"input": {"my_domain_payload": {...}}}`.

### 2. Das Format von `output`

Der Handler gibt eine beliebige JSON-serialisierbare Struktur zurück. Mit
Pydantic gibst du `model_dump()` zurück oder deklarierst `output_schema=` im
Entrypoint.

### 3. Zusätzliche Felder

Die Envelopes (`InvokeRequest`, `BatchRequest`, …) verwenden `extra="allow"`:
zusätzliche Metadaten stören nicht.

### 4. Kompatibilitätsadapter

Stelle zusätzliche Routen bereit (`/agents/run_kibo_agent`,
`/v1/chat/completions`) und mappe diesen Vertrag auf deinen internen Ablauf, wie
in `examples/stream_server_example.py` und `examples/openai_compat_app.py`.

```python
@app.route("/v1/chat/completions", methods=["POST"])
async def openai_compat(request, context):
    ...
```

### 5. Sync- und Async-Handler

Beide werden unterstützt. Für Clients sowie Netzwerk- oder Festplattenzugriffe
nimm async.

### 6. Binärdateien

`@app.upload("name")` empfängt Bilder, Audio oder Dokumente per
`multipart/form-data`. Siehe `examples/multipart_example.py` und
[rest.md](rest.md).

### 7. ASGI-Server

```python
app.run(server="uvicorn")    # Standard
app.run(server="hypercorn")  # HTTP/2, HTTP/3
```

### 8. Guardrails

```python
from kibo_fwk.guardrails import GuardrailsMiddleware, create_rails

guard = GuardrailsMiddleware(create_rails("openai/gpt-4o-mini"))


@app.entrypoint
@guard
async def invoke(payload, context):
    ...  # Eingabe validiert, Ausgabe bereinigt
```

Eigene Colang-Regeln oder Konfiguration von der Festplatte:
[evaluation.md](evaluation.md).

### 9. Eigene Metriken in Eval

```python
from deepeval.metrics import AnswerRelevancyMetric
from kibo_fwk.eval import deepeval_evaluate

custom = AnswerRelevancyMetric(threshold=0.9, model="gpt-4o")
results = deepeval_evaluate(test_cases=[tc], metrics=[custom])
```

### 10. Service-Sicherheit

Für einen Service mit Nutzern und Berechtigungen verwendest du statt
`KiboFwkRestApp` die Funktion `create_service_app` mit deinen Resolvern
(`SessionCookieResolver`, `BearerResolver`, `InternalKeyResolver`,
`ServiceKeyResolver` oder einem eigenen, der `Resolver` implementiert) und
`Security(current_principal, scopes=[...])` an jedem Endpoint. Details in
[install.md](install.md).

Die Header-Namen sind konfigurierbar, damit sie mit bereits bestehenden Clients
zusammenarbeiten:
`InternalKeyResolver(expected, header="X-Mein-Key", also=("X-Alter-Key",))` und
`ServiceKeyResolver(keys, header=..., on_behalf_of_header=..., also=..., on_behalf_of_also=...)`.
`header` ist der Hauptname; `also` sind die früheren Namen, die weiterhin
akzeptiert werden. Dasselbe gilt für die Session: `CookiePolicy(name=...)` und
`RedisSessionStore(redis, idle_seconds, prefix=...)` behalten das Cookie und die
Redis-Keys eines früheren Deployments bei, sodass bei der Migration niemand
seine Session verliert.

### 11. Eigene Konfiguration

Erweitere `KiboSettings` um deine Felder mit expliziten Aliasen; kein
`os.environ` im Business-Code ([configuration.md](configuration.md)).

## Tabelle der Beispiele

Alle liegen in `examples/` und werden mit `uv run python examples/<Datei>`
gestartet (oder `uv run kibo start examples/<Datei>`). `uv run kibo check-examples`
startet jeden Server der Tabelle und prüft `/ping`.

| Fall | Datei | Extra |
|---|---|---|
| REST-Server (Custom Bot, ohne LLM) | `examples/rest_server_example.py` | core |
| REST-Client (typisiert und raw) | `examples/rest_client_example.py` | core |
| REST-Server mit Hypercorn | `examples/rest_hypercorn_example.py` | `[hypercorn]` |
| Stream-Server (echtes LLM) | `examples/stream_server_example.py` | `[examples]` |
| Interaktiver Stream-Client | `examples/stream_client_example.py` | core |
| Eigene Route und eigener Stream | `examples/custom_route_example.py`, `examples/custom_stream_example.py` (+ Clients) | core |
| Lang laufender Task mit Abbruch | `examples/async_task_example.py` | core |
| Entfernter Agent-zu-Agent-Aufruf | `examples/remote_agent_example.py` | core |
| OpenAI-kompatibler Endpoint | `examples/openai_compat_app.py`, `examples/openai_compat_client.py` | `[examples]` |
| Multipart-Upload | `examples/multipart_example.py` | core |
| OAuth lokal (Server und Client) | `examples/oauth_server_local.py`, `examples/oauth_client_local.py` | core |
| OAuth Azure (Server und Client) | `examples/oauth_server_azure.py`, `examples/oauth_client_azure.py` | core |
| OAuth OBO zu Graph | `examples/obo_server_azure.py` | core |
| mTLS | `examples/mtls_example.py` | core |
| A2A Server und Client | `examples/a2a_server_example.py`, `examples/a2a_client_example.py` | `[a2a]` |
| MCP Server und Client | `examples/mcp_server_example.py`, `examples/mcp_client_example.py` | `[mcp]` |
| MCP SSE mit State | `examples/mcp_server_stateful_sse_example.py`, `examples/mcp_client_stateful_sse_example.py` | `[mcp]` |
| MCP JSON ohne State | `examples/mcp_server_stateless_json_example.py`, `examples/mcp_client_stateless_json_example.py` | `[mcp]` |
| MCP mit Skills, Prompts, Events und Fragen | `examples/mcp_features_server.py`, `examples/mcp_features_client.py` | `[mcp-events]` |
| AG-UI Server | `examples/agui_server_example.py` | `[agui]` |
| AG-UI als Route in FastAPI | `examples/agui_fastapi_route_example.py` | `[agui]` |
| CopilotKit-Frontend (Next.js) | `examples/copilotkit_ui/` | Node |
| Multiprotokoll (AG-UI + A2A + MCP) | `examples/multiprotocol_agent/` | `[agui]` `[a2a]` `[mcp]` |
| Langfuse (Observability) | `examples/langfuse_example.py` | `[langfuse]` |
| Versionierte Prompts | `examples/prompts_example.py` | `[langfuse]` |
| Instructor | `examples/instructor_example.py` | `[instructor]` |
| Kurz- und Langzeitgedächtnis | `examples/memory_example.py` | `[memory]` |
| Lokaler Cache und Redis | `examples/cache_example.py` | `[cache]` |
| Kombinierte Eval (DeepEval + RAGAS) | `examples/eval_example.py` | `[eval]` |
| RAGAS (pytest) | `examples/ragas_example.py` | `[ragas]` |
| Guardrails NeMo | `examples/guardrails_example.py`, `examples/guardrails_config/` | `[guardrails]` |

`kibo check-examples` überspringt die Beispiele, die externe Infrastruktur
brauchen (`guardrails_example.py`, `mtls_example.py`, `oauth_server_azure.py`,
`obo_server_azure.py`), und markiert die als `SKIP`, die an einem nicht
installierten Extra scheitern.

## Was schiefgehen kann

- **Ein Beispiel startet nicht wegen `ModuleNotFoundError`**: Installiere das
  Extra aus der Tabelle; `check-examples` meldet es als
  `SKIP (No module named ...)`.
- **IDE-Warnungen zu Imports**: Extras, die in dieser Umgebung nicht installiert
  sind; sie beeinflussen die Ausführung nicht.
