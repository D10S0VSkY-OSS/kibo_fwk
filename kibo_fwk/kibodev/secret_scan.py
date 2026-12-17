"""Run detect-secrets over every file of the project, tracked by git or not.

On its own, ``detect-secrets scan`` only reads tracked files and matches them
against paths relative to the repository root. A new file, or a project that
lives in a subfolder of its repository, was skipped and reported as clean.

``kibo secrets`` runs this module as ``python -m kibo_fwk.kibodev.secret_scan``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from detect_secrets.main import main as detect_secrets
from detect_secrets.util import git

from kibo_fwk.kibodev.ratchet import _git

# Without a repository there is no .gitignore to tell dependencies from code.
_DEPENDENCIES = r"(^|[/\\])(\.venv|venv|node_modules|__pycache__|\.[a-z]+_cache)[/\\]"


def project_files(_repository_root: str = "") -> set[str] | None:
    """Files below the current directory that git does not ignore.

    ``None`` when the directory is not inside a git repository.
    """
    listed = _git(["ls-files", "-z", "--cached", "--others", "--exclude-standard"], Path.cwd())
    if listed is None:
        return None
    return {os.path.normpath(name) for name in listed.split("\0") if name}


def main(argv: list[str]) -> int:
    if project_files() is None:
        print("→ Not a git repository — scanning every file …", file=sys.stderr)
        argv = [*argv, "--all-files", "--exclude-files", _DEPENDENCIES]
    setattr(git, "get_tracked_files", project_files)
    return detect_secrets(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
