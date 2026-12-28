# Changelog

## 0.4.0

- fix!: close authentication gaps and repair evaluation, guardrails and examples (#5)

## 0.3.3

- fix: A2A installed on its own, and logs and events behind a proxy (#4)

## 0.3.2

- chore: refresh line numbers of the secrets baseline
- fix: failures that the docs only warned about (#3)

## 0.3.1

- docs: check the layers of each context with an import-linter contract

## 0.3.0

- docs: the mcp-events extra and the auth change of the MCP client
- fix(eval): run deepeval_evaluate on deepeval 4
- docs: skills, prompts, events and questions over MCP, in five languages
- feat(mcp)!: FastMCP 4 with skills, events and questions on both protocol versions

## 0.2.3

- fix(verify): report unconfigured steps as skipped instead of passed

## 0.2.2

- fix: make the getting-started guide, the MCP example and kibo secrets work as documented
- ci: decide the version from the commits and pin the release actions

## 0.2.1

- Documentación en inglés, español, francés, alemán y portugués.
- README en inglés; el español pasa a `README.es.md`.

## 0.2.0

- **Cambio incompatible:** A2A pasa a la versión 1.0 del protocolo.
- Gateway A2A autenticado (`kibo_fwk.a2a.gateway`) y seguimiento de tareas en vivo.
- Dependencias de los ejemplos sin vulnerabilidades conocidas (langgraph 1.2.25).
- Nuevo `kibo limits`: comprueba por separado los límites de tamaño.
- Las claves RSA de los certificados que genera pasan de 2048 a 3072 bits.

## 0.1.0

Primera versión pública.
