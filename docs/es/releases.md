# CI local y releases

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

La versión, el changelog y la etiqueta salen de un solo comando:

```bash
scripts/release.sh          # o bien: patch, minor, major
```

Sin argumento, deciden los commits desde la última etiqueta: `feat:` o un cambio
incompatible (`!`, `BREAKING CHANGE:`) sube minor; el resto, patch. Desde la 1.0, un
cambio incompatible sube major. Si fallan las comprobaciones, corrige el problema, haz
commit y ejecútalo otra vez: retoma la misma versión.

El script comprueba que el árbol está limpio y en `main`, escribe la versión y
`CHANGELOG.md`, ejecuta `scripts/ci.sh`
y sube la etiqueta `vX.Y.Z`. Al recibirla, `.github/workflows/release.yml` repite
el CI, construye sdist y wheel y los publica.

No hay token de PyPI en ningún sitio: PyPI confía en ese workflow (Trusted
Publishing). Se configura una vez en PyPI, en *Publishing*, con el propietario
`D10S0VSkY-OSS`, el repositorio `kibo_fwk`, el workflow `release.yml` y el
entorno `pypi`.
