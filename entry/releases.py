"""The release list (deploy/release-list.md) as the entry container reads it: versions, lines, the newest release of a
line and of any line, and the time a call has left to read it."""

from __future__ import annotations

import contextvars
from dataclasses import dataclass
import json
import re
import time
import urllib.request

RELEASES = "https://raw.githubusercontent.com/qOeOp/atelier/main/releases.json"  # deploy/release-list.md
RELEASE_SECONDS = 600  # one read of the release list serves the calls of the next ten minutes
# A list entry's fields but `withdrawn`: the release the setup container installs (deploy/setup.py KEYS).
RELEASE_KEYS = ("version", "revision", "line", "TRADE_IDE_IMAGE", "TRADE_SERVICE_IMAGE", "TRADE_RUNTIME_IMAGE")
LIST_SECONDS = 15  # a read of the release list, at most; less when the call has less time left
# When the call in progress must have answered (a time.monotonic() value): the Docker join and the release read cap
# their socket timeouts at the time left, so a thread a timed-out call leaves behind ends with it (anyio copies this
# into the worker thread). A DNS lookup takes no timeout and can outlast it.
DEADLINE: contextvars.ContextVar[float | None] = contextvars.ContextVar("deadline", default=None)
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")  # deploy.release_host.FORM; entry imports no product package


def parse(version: str) -> tuple[int, int, int]:
    found = VERSION.fullmatch(version.strip())
    if found is None:
        raise ValueError(f"not a release version: {version!r}")
    major, minor, patch = (int(part) for part in found.groups())
    return major, minor, patch


def line(version: tuple[int, int, int]) -> tuple[int, ...]:
    """A version's line, as deploy/generation.py line: the minor version before 1.0, the major from 1.0."""
    return version[:2] if version[0] == 0 else version[:1]


def line_name(version: tuple[int, int, int]) -> str:
    """A line as the release list names it: v0.<minor> before 1.0, v<major> from 1.0."""
    return "v" + ".".join(map(str, line(version)))


class Unlisted(ValueError):
    """The release list was read and names no release of this version's line."""


class Withdrawn(ValueError):
    """The release list was read and withdraws this version: research refuses on it (§15.3)."""


def _left(cap: float) -> float:
    """`cap` seconds, or the time the call in progress has left when that is less; TimeoutError when none is."""
    deadline = DEADLINE.get()
    if deadline is None:
        return cap
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("the call has no time left")
    return min(cap, left)


@dataclass(frozen=True)
class Release:
    """One entry of the release list."""
    version: tuple[int, int, int]
    release: dict  # what the setup container installs: the entry's RELEASE_KEYS
    withdrawn: bool

    @property
    def text(self) -> str:
        return ".".join(map(str, self.version))


def releases(url: str = RELEASES) -> list[Release]:
    """The release list (deploy/release-list.md), oldest first; ValueError for one not of its format, read whole."""
    request = urllib.request.Request(url, headers={"User-Agent": "trade-entry"})
    with urllib.request.urlopen(request, timeout=_left(LIST_SECONDS)) as response:
        listed = json.load(response)
    items = listed.get("releases") if isinstance(listed, dict) and set(listed) == {"releases"} else None
    if not isinstance(items, list) or not items:
        raise ValueError("the release list names no release")
    found = []
    for item in items:
        if (not isinstance(item, dict) or set(item) != {*RELEASE_KEYS, "withdrawn"}
                or not isinstance(item["withdrawn"], bool) or not isinstance(item["version"], str)):
            raise ValueError(f"the release list holds an entry not of its format: {str(item)[:200]}")
        version = parse(item["version"])
        if item["line"] != line_name(version):
            raise ValueError(f"the release list names line {item['line']!r} for version {item['version']}")
        found.append(Release(version, {key: item[key] for key in RELEASE_KEYS}, item["withdrawn"]))
    return found


def newest(found: list[Release], version: str | None) -> tuple[Release, Release]:
    """The newest release of `version`'s line (None: of any) and of any line, withdrawn ones left out
    (deploy/release-list.md)."""
    kept = [release for release in found if not release.withdrawn]
    own = None if version is None else line(parse(version))
    same = [release for release in kept if own in (None, line(release.version))]
    if not same:  # a list that names nothing of this line cannot say this version is its newest
        raise Unlisted("the release list names no release " + (f"of version {version}'s line" if own else "to run"))
    return max(same, key=lambda release: release.version), max(kept, key=lambda release: release.version)


def later(found: list[Release], services: str) -> list[Release]:
    """What the services of version `services` may move to, first the newest of their line, then the newest of a later
    line, which only the user's confirmation moves to."""
    running = parse(services)
    newer = sorted((release for release in found if not release.withdrawn and release.version > running),
                   key=lambda release: release.version)
    return [group[-1] for own in (True, False)
            if (group := [release for release in newer if (line(release.version) == line(running)) is own])]


def beyond(found: list[Release], services: str) -> Release | None:
    """The newest release of a later line than that of version `services`; None without one."""
    return next((release for release in later(found, services) if line(release.version) != line(parse(services))), None)
