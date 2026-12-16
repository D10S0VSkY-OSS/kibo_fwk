# CI locale et releases

`kibo-fwk` suit [semver](https://semver.org/lang/fr/) et est publié sur PyPI.
La CI s'exécute en local avant chaque push ; GitHub n'intervient que pour publier.

## CI locale

```bash
scripts/ci.sh
```

Le script exécute ruff (formatage et lint), ty, import-linter, les limites de
`[tool.kibo.limits]`, `kibo complexity`, `kibo duplication`, `kibo security`,
`kibo secrets`, la suite de tests avec une couverture minimale et gitleaks sur
tout l'historique (avec Docker). Lancez-le avant chaque push.

## Publier une version

La version, le changelog et l'étiquette viennent d'une seule commande :

```bash
scripts/release.sh          # ou : patch, minor, major
```

Sans argument, les commits depuis la dernière étiquette décident : `feat:` ou un
changement incompatible (`!`, `BREAKING CHANGE:`) incrémente minor, le reste patch. À
partir de la 1.0, un changement incompatible incrémente major. Si les vérifications
échouent, corrigez, faites un commit et relancez : la même version est reprise.

Le script vérifie que l'arbre de travail est propre et sur `main`, exécute
`scripts/ci.sh` et pousse le tag `vX.Y.Z`. À la réception du tag,
`.github/workflows/release.yml` rejoue la CI, construit le sdist et la wheel,
puis les publie.

Aucun token PyPI n'est stocké nulle part : PyPI fait confiance à ce workflow
(Trusted Publishing). La configuration se fait une seule fois sur PyPI, dans
*Publishing*, avec le propriétaire `D10S0VSkY-OSS`, le dépôt `kibo_fwk`, le
workflow `release.yml` et l'environnement `pypi`.
