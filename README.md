# kibo_fwk

English · [Español](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/README.es.md)

Python framework to build **governed services** (FastAPI closed by default, one
permission per scope) and expose AI agents over **HTTP/REST**, **A2A**, **MCP**
and **AG-UI** (CopilotKit). Optional extras add observability with Langfuse,
structured output with Instructor, short and long-term memory, an in-memory or
Redis cache, evaluation with DeepEval and RAGAS, and guardrails with NVIDIA
NeMo. It includes the `kibo` quality CLI.

**Documentation:** <https://docs.kibo-fwk.kiboup.com/>, in English, Spanish,
French, German and Portuguese.

## Install

```bash
uv add "kibo-fwk[uvicorn]"        # or: pip install "kibo-fwk[uvicorn]"
```

Available extras: `[uvicorn]`, `[a2a]`, `[mcp]`, `[mcp-events]`, `[mcp-sdk]`, `[agui]`,
`[langfuse]`, `[instructor]`, `[memory]`, `[cache]`, `[resilience]`,
`[hypercorn]`, `[deepeval]`, `[ragas]`, `[eval]`, `[guardrails]`, `[examples]`,
`[all]`. See [Installation](https://docs.kibo-fwk.kiboup.com/install.html).

## REST quickstart

```python
from kibo_fwk import KiboFwkRestApp, HttpServerParams

# Without api_keys, the server answers anyone.
app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))


@app.entrypoint
async def invoke(payload: dict, context) -> dict:
    return {"response": f"Hello, {payload.get('prompt', '')}", "client": context.client_id}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
```

```bash
curl -X POST http://127.0.0.1:8080/invoke -H "X-Kibo-Api-Key: sk-frontend-abc" \
     -H "Content-Type: application/json" -d '{"input": {"prompt": "world"}}'
```

## Quality: `kibo verify`

One command runs the whole pipeline before every commit and in CI:
`secrets → format → type-check → lint-fix → architecture → limits → complexity →
duplication → security → tests`. Duplication, security and complexity compare
against a baseline: inherited debt does not fail, new debt does.

```bash
uv run kibo verify          # the whole pipeline, stops at the first failure
uv run kibo security        # ruff S (bandit), Semgrep and pip-audit
uv run kibo ratchet         # the coverage threshold can only go up
```

## Architecture: layers that are checked

`kibo verify` runs [import-linter](https://import-linter.readthedocs.io/) when
`pyproject.toml` declares contracts. A `layers` contract keeps the dependencies
of each bounded context pointing inward; the list goes from the outermost layer
to the innermost, and each layer may import only the ones after it:

```toml
[[tool.importlinter.contracts]]
name = "Layers point inward"
type = "layers"
layers = ["infrastructure", "application", "domain"]
containers = ["myapp.billing", "myapp.identity"]
```

See [Layers](https://docs.kibo-fwk.kiboup.com/cli.html) for the full example and how to confirm that it protects a context.

## Documentation

| Chapter | Contents |
|---|---|
| [Installation](https://docs.kibo-fwk.kiboup.com/install.html) | Extras and your first governed service in 10 minutes |
| [HTTP/REST](https://docs.kibo-fwk.kiboup.com/rest.html) | `/invoke`, `/stream`, `/batch`, `/upload`, health, tasks, WebSocket |
| [Configuration](https://docs.kibo-fwk.kiboup.com/configuration.html) | pydantic-settings, `.env`, `KIBO_*` variables, logging |
| [Protocols](https://docs.kibo-fwk.kiboup.com/protocols.html) | AG-UI/CopilotKit, several protocols at once, Uvicorn or Hypercorn, A2A, MCP |
| [Extras](https://docs.kibo-fwk.kiboup.com/extras.html) | Cache, Langfuse, prompts, Instructor, memory |
| [Evaluation and guardrails](https://docs.kibo-fwk.kiboup.com/evaluation.html) | DeepEval, RAGAS, NeMo Guardrails |
| [Customization](https://docs.kibo-fwk.kiboup.com/customization.html) | How to extend the framework, and the table of examples |
| [`kibo` CLI](https://docs.kibo-fwk.kiboup.com/cli.html) | Commands, `verify`, `security`, `ratchet`, `[tool.kibo.limits]` |
| [CI and releases](https://docs.kibo-fwk.kiboup.com/releases.html) | `scripts/ci.sh` and publishing to PyPI |

How to contribute: [CONTRIBUTING.md](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/CONTRIBUTING.md).

## License

[MIT](https://github.com/D10S0VSkY-OSS/kibo_fwk/blob/main/LICENSE).
