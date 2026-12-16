#!/usr/bin/env bash
# Sube la versión, escribe el CHANGELOG, comprueba, etiqueta y sube; GitHub publica en
# PyPI (.github/workflows/release.yml). Uso: scripts/release.sh [patch|minor|major]
# Sin argumento la decide por los commits: feat o cambio incompatible, minor; resto, patch.
# Desde la 1.0, un cambio incompatible sube major.
set -euo pipefail
cd "$(dirname "$0")/.."

[ -z "$(git status --porcelain)" ] || { echo "hay cambios sin commitear" >&2; exit 1; }
[ "$(git rev-parse --abbrev-ref HEAD)" = main ] || { echo "la release sale de main" >&2; exit 1; }

current="$(uv version --short)"
# Si la versión actual aún no tiene etiqueta, una release anterior se quedó a medias: se retoma.
if git rev-parse -q --verify "refs/tags/v$current" >/dev/null; then
  subjects="$(git log --no-merges --format=%s "v$current..HEAD")"
  [ -n "$subjects" ] || { echo "no hay cambios desde v$current" >&2; exit 1; }
  bump="${1:-}"
  if [ -z "$bump" ]; then
    bump=patch
    if grep -qE '^feat(\(.+\))?:' <<<"$subjects"; then bump=minor; fi
    if grep -qE '^[a-z]+(\(.+\))?!:' <<<"$subjects" ||
      git log --format=%b "v$current..HEAD" | grep -E '^BREAKING CHANGE:' >/dev/null; then
      bump=major
      [[ "$current" == 0.* ]] && bump=minor
    fi
  fi
  uv version --bump "$bump" --no-sync >/dev/null
  next="$(uv version --short)"
  { printf '# Changelog\n\n## %s\n\n' "$next"; sed 's/^/- /' <<<"$subjects"; tail -n +2 CHANGELOG.md; } >CHANGELOG.new
  mv CHANGELOG.new CHANGELOG.md
  git commit -qm "chore: release $next" -- pyproject.toml uv.lock CHANGELOG.md
  echo "v$current -> v$next ($bump)"
fi

tag="v$(uv version --short)"
scripts/ci.sh
git tag -a "$tag" -m "$tag"
git push origin main "$tag"
