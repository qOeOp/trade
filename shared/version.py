"""The product version and its line (docs/plans/main-is-the-ledger-in-use-20261123.zh.md).

pyproject.toml's version is the one source a release tag, CHANGELOG.md and the IDE's About name. Its line is what a
ledger belongs to: until 1.0 `v0.<minor>`, from 1.0 `v<major>`. A version raises its line exactly when the previous
version's ledger can no longer be used, so a line names one ledger; patch versions share their line's ledger. The
research repository's `main` holds the ledger in use, which names its line by the Dolt tag `line/<line>` on its first
commit (`tag`); a line's ledger moves to the branch named after the line when the next line replaces it on `main`.
A version's line (`line`) and a line's form, tag and order are the release host's (deploy.generation, which imports
no product package).
"""

from pathlib import Path
import tomllib

from deploy.generation import TAG, order


def product_version() -> str:
    return tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())["project"]["version"]


def tag(name: str) -> str:
    """The Dolt tag that names line `name` on its ledger's first commit."""
    order(name)
    return TAG + name
