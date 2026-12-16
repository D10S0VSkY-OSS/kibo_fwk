# CI local e releases

O `kibo-fwk` segue o [semver](https://semver.org/lang/es/) e é publicado no PyPI.
O CI roda localmente antes de cada push; o GitHub só entra para publicar.

## CI local

```bash
scripts/ci.sh
```

Executa ruff (formatação e lint), ty, import-linter, os limites de
`[tool.kibo.limits]`, `kibo complexity`, `kibo duplication`, `kibo security`,
`kibo secrets`, a suíte de testes com cobertura mínima e o gitleaks sobre todo o
histórico (com Docker). Rode-o antes de cada push.

## Publicar uma versão

A versão, o changelog e a tag saem de um único comando:

```bash
scripts/release.sh          # ou: patch, minor, major
```

Sem argumento, os commits desde a última tag decidem: `feat:` ou uma mudança
incompatível (`!`, `BREAKING CHANGE:`) incrementa minor; o resto, patch. A partir da 1.0,
uma mudança incompatível incrementa major. Se as verificações falharem, corrija, faça
commit e execute de novo: ele retoma a mesma versão.

O script verifica se a árvore está limpa e na `main`, executa `scripts/ci.sh`
e envia a tag `vX.Y.Z`. Ao recebê-la, o `.github/workflows/release.yml` repete
o CI, gera o sdist e o wheel e os publica.

Não há token do PyPI em lugar nenhum: o PyPI confia nesse workflow (Trusted
Publishing). A configuração é feita uma vez no PyPI, em *Publishing*, com o proprietário
`D10S0VSkY-OSS`, o repositório `kibo_fwk`, o workflow `release.yml` e o
ambiente `pypi`.
