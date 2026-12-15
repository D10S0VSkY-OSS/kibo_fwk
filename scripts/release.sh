#!/usr/bin/env bash
# Etiqueta la versión de pyproject.toml; GitHub la comprueba y la publica en PyPI
# (.github/workflows/release.yml). Uso: scripts/release.sh
set -euo pipefail
cd "$(dirname "$0")/.."

[ -z "$(git status --porcelain)" ] || { echo "hay cambios sin commitear" >&2; exit 1; }
[ "$(git rev-parse --abbrev-ref HEAD)" = main ] || { echo "la release sale de main" >&2; exit 1; }

tag="v$(uv version --short)"
git rev-parse -q --verify "refs/tags/$tag" >/dev/null && { echo "$tag ya existe" >&2; exit 1; }

scripts/ci.sh
git tag -a "$tag" -m "$tag"
git push origin main "$tag"
