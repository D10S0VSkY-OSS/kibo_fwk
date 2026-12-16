# Lokale CI und Releases

`kibo-fwk` folgt [semver](https://semver.org/lang/es/) und wird auf PyPI
veröffentlicht. Die CI läuft vor jedem Push lokal; GitHub greift nur zum
Veröffentlichen ein.

## Lokale CI

```bash
scripts/ci.sh
```

Führt ruff (Format und Lint), ty, import-linter, die Limits aus
`[tool.kibo.limits]`, `kibo complexity`, `kibo duplication`, `kibo security`,
`kibo secrets`, die Test-Suite mit Mindestabdeckung und gitleaks über die
gesamte Historie aus (mit Docker). Führe das Skript vor jedem Push aus.

## Eine Version veröffentlichen

Version, Changelog und Tag entstehen mit einem einzigen Befehl:

```bash
scripts/release.sh          # oder: patch, minor, major
```

Ohne Argument entscheiden die Commits seit dem letzten Tag: `feat:` oder eine
inkompatible Änderung (`!`, `BREAKING CHANGE:`) erhöht minor, alles andere patch. Ab 1.0
erhöht eine inkompatible Änderung major. Schlagen die Prüfungen fehl, behebe das Problem,
committe und starte den Befehl erneut: Er setzt dieselbe Version fort.

Das Skript prüft, dass der Working Tree sauber ist und auf `main` liegt, führt
`scripts/ci.sh` aus und pusht den Tag `vX.Y.Z`. Sobald er eintrifft, wiederholt
`.github/workflows/release.yml` die CI, baut sdist und wheel und veröffentlicht
sie.

Nirgends gibt es ein PyPI-Token: PyPI vertraut diesem Workflow (Trusted
Publishing). Das wird einmalig auf PyPI unter *Publishing* eingerichtet, mit dem
Eigentümer `D10S0VSkY-OSS`, dem Repository `kibo_fwk`, dem Workflow
`release.yml` und dem Environment `pypi`.
