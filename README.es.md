# kibo_fwk

[English](README.md) · Español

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

Extras disponibles: `[uvicorn]`, `[a2a]`, `[mcp]`, `[mcp-events]`, `[mcp-sdk]`, `[agui]`,
`[langfuse]`, `[instructor]`, `[memory]`, `[cache]`, `[resilience]`,
`[hypercorn]`, `[deepeval]`, `[ragas]`, `[eval]`, `[guardrails]`, `[examples]`,
`[all]`. Detalle en [la documentación](https://docs.kibo-fwk.kiboup.com/es/install.html).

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

## Arquitectura: capas que se comprueban

`kibo verify` ejecuta [import-linter](https://import-linter.readthedocs.io/)
cuando el `pyproject.toml` declara contratos. Un contrato `layers` mantiene las
dependencias de cada contexto apuntando hacia dentro; la lista va de la capa más
externa a la más interna, y cada capa solo puede importar las que tiene después:

```toml
[[tool.importlinter.contracts]]
name = "Layers point inward"
type = "layers"
layers = ["infrastructure", "application", "domain"]
containers = ["myapp.billing", "myapp.identity"]
```

El ejemplo completo y cómo confirmar que protege un contexto están en [Capas](https://docs.kibo-fwk.kiboup.com/es/cli.html).

## Documentación

En <https://docs.kibo-fwk.kiboup.com/es/>.

| Capítulo | Contenido |
|---|---|
| [Instalación](https://docs.kibo-fwk.kiboup.com/es/install.html) | Extras y tu primer servicio gobernado en 10 minutos |
| [HTTP/REST](https://docs.kibo-fwk.kiboup.com/es/rest.html) | Contrato `/invoke`, `/stream`, `/batch`, `/upload`, health, tareas, WebSocket |
| [Configuración](https://docs.kibo-fwk.kiboup.com/es/configuration.html) | pydantic-settings, `.env`, variables `KIBO_*`, logging |
| [Protocolos](https://docs.kibo-fwk.kiboup.com/es/protocols.html) | AG-UI/CopilotKit, multi-protocolo, Uvicorn vs Hypercorn, A2A, MCP |
| [Extras](https://docs.kibo-fwk.kiboup.com/es/extras.html) | Caché, Langfuse, prompts, Instructor, memoria |
| [Eval y guardrails](https://docs.kibo-fwk.kiboup.com/es/evaluation.html) | DeepEval, RAGAS, NeMo Guardrails |
| [Personalización](https://docs.kibo-fwk.kiboup.com/es/customization.html) | Cómo extender el framework y tabla de ejemplos |
| [CLI `kibo`](https://docs.kibo-fwk.kiboup.com/es/cli.html) | Subcomandos, `verify`, `security`, `ratchet`, `[tool.kibo.limits]` |
| [CI local y releases](https://docs.kibo-fwk.kiboup.com/es/releases.html) | `scripts/ci.sh` y publicación en PyPI |

Cómo contribuir: [CONTRIBUTING.md](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/CONTRIBUTING.md).

## Licencia

[MIT](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/LICENSE).
