# Changelog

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
