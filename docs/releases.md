# Local CI and releases

`kibo-fwk` follows [semver](https://semver.org/lang/es/) and is published on PyPI.
CI runs locally before every push; GitHub is only involved in publishing.

## Local CI

```bash
scripts/ci.sh
```

It runs ruff (format and lint), ty, import-linter, the limits in
`[tool.kibo.limits]`, `kibo complexity`, `kibo duplication`, `kibo security`,
`kibo secrets`, the test suite with a minimum coverage, and gitleaks over the
whole history (with Docker). Run it before every push.

## Publishing a release

1. Bump `version` in `pyproject.toml`, document the change in `CHANGELOG.md`
   and commit to `main`.
2. Tag and push:

   ```bash
   scripts/release.sh
   ```

The script checks that the tree is clean and on `main`, runs `scripts/ci.sh`,
and pushes the `vX.Y.Z` tag. When the tag arrives, `.github/workflows/release.yml`
repeats the CI, builds the sdist and wheel, and publishes them.

There is no PyPI token anywhere: PyPI trusts that workflow (Trusted
Publishing). You set it up once on PyPI, under *Publishing*, with the owner
`D10S0VSkY-OSS`, the repository `kibo_fwk`, the workflow `release.yml` and the
environment `pypi`.
