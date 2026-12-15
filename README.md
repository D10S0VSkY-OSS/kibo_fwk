# kibo_fwk

Framework Python para construir **servicios gobernados** (FastAPI cerrado por
defecto, permisos por scope) y exponer agentes de IA por **HTTP/REST**,
**A2A**, **MCP** y **AG-UI** (CopilotKit). Como extras opcionales trae
observabilidad con Langfuse, salidas estructuradas con Instructor, memoria
corta y larga, caché en memoria o Redis, evaluación con DeepEval y RAGAS y
guardrails con NVIDIA NeMo. Incluye la CLI de calidad `kibo`.

## Instalación

```bash
uv add "kibo-fwk[uvicorn]"        # o: pip install "kibo-fwk[uvicorn]"
```

Extras disponibles: `[uvicorn]`, `[a2a]`, `[mcp]`, `[mcp-sdk]`, `[agui]`,
`[langfuse]`, `[instructor]`, `[memory]`, `[cache]`, `[resilience]`,
`[hypercorn]`, `[deepeval]`, `[ragas]`, `[eval]`, `[guardrails]`, `[examples]`,
`[all]`. Detalle en [docs/01-instalacion.md](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/docs/01-instalacion.md).

## Quickstart REST

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))


@app.entrypoint
async def invoke(payload: dict, context) -> dict:
    return {"response": f"Hola, {payload.get('prompt', '')}", "client": context.client_id}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
```

```bash
curl -X POST http://127.0.0.1:8080/invoke -H "X-Kibo-Api-Key: sk-frontend-abc" \
     -H "Content-Type: application/json" -d '{"input": {"prompt": "mundo"}}'
```

## Calidad: `kibo verify`

Un solo comando ejecuta la tubería completa antes de cada commit y en CI:
`secrets → format → type-check → lint-fix → architecture → limits → complexity →
duplication → security → tests`. Los pasos de duplicación, seguridad y
complejidad funcionan como trinquete sobre una línea base: la deuda heredada no
falla, lo nuevo sí.

```bash
uv run kibo verify          # tubería completa, se detiene en el primer fallo
uv run kibo security        # ruff S (bandit), Semgrep y pip-audit
uv run kibo ratchet         # el umbral de cobertura solo puede subir
```

## Documentación

| Capítulo | Contenido |
|---|---|
| [01 · Instalación](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/docs/01-instalacion.md) | Extras y tu primer servicio gobernado en 10 minutos |
| [02 · HTTP/REST](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/docs/02-http-rest.md) | Contrato `/invoke`, `/stream`, `/batch`, `/upload`, health, tareas, WebSocket |
| [03 · Configuración](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/docs/03-configuracion.md) | pydantic-settings, `.env`, variables `KIBO_*`, logging |
| [04 · Protocolos](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/docs/04-protocolos.md) | AG-UI/CopilotKit, multi-protocolo, Uvicorn vs Hypercorn, A2A, MCP |
| [06 · Extras](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/docs/06-extras.md) | Caché, Langfuse, prompts, Instructor, memoria |
| [07 · Eval y guardrails](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/docs/07-eval-guardrails.md) | DeepEval, RAGAS, NeMo Guardrails |
| [08 · Personalización](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/docs/08-personalizacion.md) | Cómo extender el framework y tabla de ejemplos |
| [09 · CLI `kibo`](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/docs/09-cli-kibo.md) | Subcomandos, `verify`, `security`, `ratchet`, `[tool.kibo.limits]` |
| [10 · CI local y releases](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/docs/10-releases.md) | `scripts/ci.sh` y publicación en PyPI desde local |

Cómo contribuir: [CONTRIBUTING.md](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/CONTRIBUTING.md).

## Licencia

[MIT](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/LICENSE).
