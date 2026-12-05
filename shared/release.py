"""Running from a release bundle (`shared.release.commit`, `shared.release.runtime`;
docs/plans/release-bundle-runs-20261205.zh.md).

Nothing in this repository makes a bundle: its generator lives outside it (the Agensi pack build) and owns setting
both variables. A release bundle is a generated script that unpacks the product's files of one release tag, without `.git`, and runs
`python -m cli.main` there with two environment variables set: COMMIT, the release's 40-hex commit, and RUNTIME, the
digest reference of its replay image. The owner decided that a bundle is not checked: 「允许发布版本」 (research may run
from any release) and 「发布包不校验吧 发布什么用户就永什么 不需要知道最新吧 正在用的就是我发布的就是最新的」 (what is
released is what the user uses; the one in use is the newest). So a bundle's runs record the commit it states, its
research and validation gates pass without git, and nothing asks GitHub. Live keeps its own checks in a bundle.

Release mode holds exactly when the product root has no `.git` and COMMIT holds a 40-hex commit. A root with `.git`
is a checkout and keeps every checkout rule whatever the environment says; a root with neither keeps the checkout
rules' refusal.
"""

from __future__ import annotations

import os
from pathlib import Path
import re


COMMIT = "TRADE_RELEASE_COMMIT"
RUNTIME = "TRADE_RELEASE_RUNTIME"
REVISION = re.compile(r"[0-9a-f]{40}\Z")


def commit(root: Path) -> str | None:
    """The commit a release bundle at `root` states, None outside release mode."""
    stated = os.environ.get(COMMIT, "")
    if os.path.lexists(Path(root) / ".git") or not REVISION.fullmatch(stated):
        return None
    return stated


def runtime() -> str | None:
    """The replay image reference a release bundle states, None when it states none."""
    return os.environ.get(RUNTIME) or None
