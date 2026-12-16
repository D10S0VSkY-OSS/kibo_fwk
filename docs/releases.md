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

The version, the changelog and the tag come from one command:

```bash
scripts/release.sh          # or: patch, minor, major
```

Without an argument, the commits since the last tag decide the version: `feat:` or an
incompatible change (`!`, `BREAKING CHANGE:`) bumps the minor, anything else the patch.
From 1.0 on, an incompatible change bumps the major. If the checks fail, fix the problem,
commit and run it again: it resumes the same version.

The script checks that the tree is clean and on `main`, writes the version and
`CHANGELOG.md`, runs `scripts/ci.sh`,
and pushes the `vX.Y.Z` tag. When the tag arrives, `.github/workflows/release.yml`
repeats the CI, builds the sdist and wheel, and publishes them.

There is no PyPI token anywhere: PyPI trusts that workflow (Trusted
Publishing). You set it up once on PyPI, under *Publishing*, with the owner
`D10S0VSkY-OSS`, the repository `kibo_fwk`, the workflow `release.yml` and the
environment `pypi`.
