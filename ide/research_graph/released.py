"""The newest released version of the product and whether the one running was withdrawn, for `/api/about`."""
from __future__ import annotations

from collections.abc import Callable
import json
import re
import threading
import time
from urllib.request import Request, urlopen

# The release list (deploy/release-list.md), oldest first, which the entry container upgrades by too: a deployment older
# than its newest version that is not withdrawn is told so (`/api/about`).
RELEASES = "https://raw.githubusercontent.com/qOeOp/atelier/main/releases.json"
RELEASE_SECONDS = 3600.0
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")  # deploy.release_host.FORM; ide imports no product package


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


class Released:
    """The newest released version ("0.4.3"), read anonymously at most once every RELEASE_SECONDS by
    whichever request comes due; None until a read succeeds, and a failed read keeps the last one. A request never
    waits on another's read."""

    def __init__(self, url: str = RELEASES, every: float = RELEASE_SECONDS, opener: Callable = urlopen):
        self.url, self.every, self.opener = url, every, opener
        self.value: str | None = None
        self.listed: dict[tuple[int, ...], bool] = {}  # version -> withdrawn
        self.due = 0.0
        self.lock = threading.Lock()

    def __call__(self) -> str | None:
        if time.monotonic() >= self.due and self.lock.acquire(blocking=False):
            try:
                self.due = time.monotonic() + self.every
                request = Request(self.url, headers={"User-Agent": "trade-ide"})
                with self.opener(request, timeout=10) as response:
                    releases = json.load(response)["releases"]
                kept = [str(item["version"]) for item in releases if not item["withdrawn"]]
                self.value = kept[-1] if kept and VERSION.fullmatch(kept[-1]) else None
                self.listed = {_parts(item["version"]): item["withdrawn"] for item in releases}
            except Exception:
                pass  # unknown this hour: the page says nothing rather than something wrong
            finally:
                self.lock.release()
        return self.value

    def about(self, version: str | None) -> dict:
        """What `/api/about` says of the release list for a deployment that runs `version`."""
        return {"released": self(), "withdrawn": self.withdrawn(version)}

    def withdrawn(self, version: str | None) -> bool:
        """Whether the list, as read last, withdraws `version` and names no newer one of its line to move to by itself:
        research then waits (entry/server.py _release_refusal). False while unknown."""
        if version is None or not VERSION.fullmatch(version):
            return False
        own = _parts(version)
        line = own[:1] if own[0] else own[:2]  # entry/releases.py line
        return self.listed.get(own, False) and not any(
            other > own and other[:len(line)] == line and not gone for other, gone in self.listed.items())
