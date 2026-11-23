# 10 · CI local y releases

`kibo-fwk` sigue [semver](https://semver.org/lang/es/) y se publica en PyPI.
Todo el CI/CD se ejecuta en local: el repositorio no tiene workflows de GitHub.

## CI local

```bash
scripts/ci.sh
```

Ejecuta ruff (formato y lint), ty, import-linter, los límites de
`[tool.kibo.limits]`, `kibo complexity`, `kibo duplication`, `kibo security`,
`kibo secrets`, la suite de tests con cobertura mínima y gitleaks sobre todo el
historial (con Docker). Pásalo antes de cada push.

## Publicar una versión

1. Sube `version` en `pyproject.toml`, documenta el cambio en `CHANGELOG.md` y
   haz commit en `main`.
2. Publica:

   ```bash
   UV_PUBLISH_TOKEN=pypi-... scripts/release.sh
   ```

El script comprueba que el árbol está limpio y en `main`, ejecuta
`scripts/ci.sh`, construye sdist y wheel, los valida con `twine check`, crea y
empuja la etiqueta `vX.Y.Z` y publica con `uv publish`. El token de PyPI solo
vive en la variable de entorno de esa ejecución: nunca se guarda en el
repositorio.
