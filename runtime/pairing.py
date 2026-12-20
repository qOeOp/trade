"""Code identity in the service image (docs/plans/product-distribution-20261208.zh.md, section 7).

A checkout's research runs from its HEAD (ledger.metrics.product_commit) on a runtime image CI built
(`runtime.image.require_ci_build`, `require_main_build`). In the product images there is no writable checkout: the code
is the image, whose read-only `.git` names the commit a run records, and the replay runtime is the one the image pairs
with, which CI wrote into it when it built it (`/etc/trade/replay-runtime`, .github/scripts/replay-pair.py; empty when
the build paired none). Whether the running image is the newest release of its line is the entry container's check,
before it forwards registration, replay and the history test: it reads the release list (deploy/release-list.md),
while the services reach no network.
"""

from __future__ import annotations

import os
from pathlib import Path
import re

from runtime.identity import REVISION
from shared.refusals import refuse


CODE = "TRADE_CODE"  # deploy/Dockerfile sets it to `image` in the product images
PAIR = Path("/etc/trade/replay-runtime")  # deploy/Dockerfile writes it from the build's TRADE_REPLAY_RUNTIME
REFERENCE = re.compile(r"ghcr\.io/qoeop/trade-runtime@sha256:[0-9a-f]{64}\Z")


def in_image() -> bool:
    """Whether this code runs from a product image rather than a checkout."""
    return os.environ.get(CODE) == "image"


def paired() -> str:
    """The replay runtime this release pairs with: the digest reference research runs on in the image."""
    try:
        value = PAIR.read_text().strip()
    except OSError:
        value = ""
    if not REFERENCE.fullmatch(value):
        raise refuse("RUNTIME_UNPAIRED", f"this image has no paired replay runtime ({PAIR} holds "
                                         f"{value or 'nothing'}): its build paired none", missing=(str(PAIR),))
    return value


def require_pair() -> None:
    """Before registration, replay and the history test: in the image, refuse one whose build paired no runtime;
    nothing in a checkout."""
    if in_image():
        paired()


def check(identity: dict) -> None:
    """In the image, refuse a runtime other than the pair as soon as it is resolved, before any export or probe;
    nothing in a checkout."""
    if in_image():
        require_paired(identity)


def require_paired(identity: dict) -> str:
    """In the image, a replay runs only on the paired runtime; returns its build revision."""
    pair = paired()
    if identity.get("image_ref") != pair:
        raise refuse("RUNTIME_NOT_PAIRED", f"runtime image {identity.get('image_ref')} is not the replay runtime this "
                                           f"release pairs with, {pair}", expected=pair)
    revision = identity.get("build_revision")
    if not isinstance(revision, str) or not REVISION.fullmatch(revision):
        raise refuse("RUNTIME_NOT_PAIRED", f"the paired runtime {pair} has no build source revision label",
                     expected=pair)
    return revision
