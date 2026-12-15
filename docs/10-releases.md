# 10 · CI local y releases

`kibo-fwk` sigue [semver](https://semver.org/lang/es/) y se publica en PyPI.
El CI se ejecuta en local antes de cada push; GitHub solo interviene para publicar.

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
2. Etiqueta y sube:

   ```bash
   scripts/release.sh
   ```

El script comprueba que el árbol está limpio y en `main`, ejecuta `scripts/ci.sh`
y sube la etiqueta `vX.Y.Z`. Al recibirla, `.github/workflows/release.yml` repite
el CI, construye sdist y wheel y los publica.

No hay token de PyPI en ningún sitio: PyPI confía en ese workflow (Trusted
Publishing). Se configura una vez en PyPI, en *Publishing*, con el propietario
`D10S0VSkY-OSS`, el repositorio `kibo_fwk`, el workflow `release.yml` y el
entorno `pypi`.
