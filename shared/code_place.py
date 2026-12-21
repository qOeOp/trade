"""Where the running code comes from: a product image or a checkout (standard library only; runtime.pairing and
shared.page_steps read it, and so may the IDE)."""

from __future__ import annotations

import os


CODE = "TRADE_CODE"  # deploy/Dockerfile sets it to `image` in the product images


def in_image() -> bool:
    """Whether this code runs from a product image rather than a checkout."""
    return os.environ.get(CODE) == "image"
