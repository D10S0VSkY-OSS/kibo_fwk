#!/usr/bin/env bash
# CI local: lo mismo que debe pasar antes de cualquier push o release.
# Uso: scripts/ci.sh
set -euo pipefail
cd "$(dirname "$0")/.."

uv sync --locked --all-extras
uv run ruff format --check .
uv run ruff check .
uv run ty check
uv run lint-imports
uv run python -m kibo_fwk.kibodev.limits
uv run kibo complexity
uv run kibo duplication
uv run kibo security
uv run kibo secrets
uv run pytest
# gitleaks sobre todo el historial de git, con la lista de claves de ejemplo permitidas.
docker run --rm -v "$PWD":/repo:ro ghcr.io/gitleaks/gitleaks:v8.30.1 \
  git /repo --no-banner --redact -c /repo/.gitleaks.toml
echo "ci: todo en verde"
