# 10 · Versionado y releases

`kibo-fwk` sigue [semver](https://semver.org/lang/es/) y se publica en PyPI.

## Publicar una versión

1. Sube `version` en `pyproject.toml` y documenta el cambio en `CHANGELOG.md`.
2. Comprueba en local:

   ```bash
   uv run kibo verify
   uv build && uvx twine check dist/*
   ```

3. Etiqueta y empuja:

   ```bash
   git tag -a v0.2.0 -m "v0.2.0" && git push origin v0.2.0
   ```

El workflow `publish.yml` construye el sdist y la wheel y los publica en PyPI
con *trusted publishing* (OIDC): no hay ningún token de PyPI en el repositorio.
Antes de la primera publicación hay que registrar el repositorio como
*trusted publisher* del proyecto `kibo-fwk` en PyPI (workflow `publish.yml`,
entorno `pypi`).

## CI

`ci.yml` ejecuta en cada pull request ruff (formato y lint), ty, import-linter,
los límites de `[tool.kibo.limits]` y la suite de tests con cobertura mínima,
en Python 3.12 y 3.13, además de gitleaks sobre todo el historial.
