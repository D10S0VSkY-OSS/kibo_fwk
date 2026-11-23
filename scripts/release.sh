#!/usr/bin/env bash
# Release local: CI, build, etiqueta y publicación en PyPI.
# Uso: UV_PUBLISH_TOKEN=pypi-... scripts/release.sh
# El token de PyPI solo vive en la variable de entorno de esta ejecución.
set -euo pipefail
cd "$(dirname "$0")/.."

: "${UV_PUBLISH_TOKEN:?define UV_PUBLISH_TOKEN con un token de PyPI del proyecto kibo-fwk}"
[ -z "$(git status --porcelain)" ] || { echo "hay cambios sin commitear" >&2; exit 1; }
[ "$(git rev-parse --abbrev-ref HEAD)" = main ] || { echo "la release sale de main" >&2; exit 1; }

version=$(uv run python -c "import tomllib;print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])")
tag="v$version"
git rev-parse -q --verify "refs/tags/$tag" >/dev/null && { echo "$tag ya existe" >&2; exit 1; }

scripts/ci.sh
rm -rf dist && uv build
uvx twine check dist/*

git tag -a "$tag" -m "$tag"
git push origin main "$tag"
uv publish
echo "publicado kibo-fwk $version"
