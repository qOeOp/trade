"""The end of a Binance ban, per REST host, that this process was given (#3995).

Binance answers a 418 (an IP ban) or a 429 (a limit reached) with Retry-After, the seconds before the IP may send again,
and lengthens a ban for an IP that keeps sending (USDⓈ-M general info, "Limits"). Every product read of that host in
this process (Live's account reads, engine.live_venue; the public REST of Paper and Live, engine.klines.get_json) sends
nothing before the end. Nautilus' own requests are not the product's to hold. The IDE overview pauses its own hosts the
same way (ide/overview/src/fetching.ts).
"""
from __future__ import annotations

import threading
import time
import urllib.parse

UNSTATED_SECONDS = {418: 120, 429: 1}  # without a usable Retry-After: Binance's shortest ban; one second

_ends: dict[str, float] = {}  # host -> time.monotonic() at which it may be read again
_bans: dict[str, float] = {}  # the same of its 418s alone
_limited: dict[str, float] = {}  # host -> time.monotonic() of its last answer that asked for fewer requests
_lock = threading.Lock()


def record(url: str, status: int, retry_after: str | None) -> None:
    """Keep the end a 418 or 429 answer of `url`'s host gives; any other answer gives none."""
    if status in (403, 418, 429) or retry_after is not None:  # 403: its firewall's limit
        with _lock:
            _limited[urllib.parse.urlsplit(url).netloc] = time.monotonic()
    if status not in (418, 429):
        return
    try:
        seconds = int(retry_after) if retry_after is not None else None
    except ValueError:
        seconds = None
    if seconds is None:
        seconds = UNSTATED_SECONDS[status]
    host, end = urllib.parse.urlsplit(url).netloc, time.monotonic() + seconds
    with _lock:
        for ends in (_ends, _bans) if status == 418 else (_ends,):
            ends[host] = max(end, ends.get(host, end))


def left(url: str, *, banned: bool = False) -> float:
    """The seconds before `url`'s host may be read again; 0 when it may be now. `banned`: those of an IP ban (418) alone,
    not of a limit reached."""
    with _lock:
        end = (_bans if banned else _ends).get(urllib.parse.urlsplit(url).netloc)
    return max(0.0, end - time.monotonic()) if end is not None else 0.0


def limited(url: str, since: float) -> bool:
    """Whether `url`'s host has asked for fewer requests (a 403, 418, 429 or a Retry-After) from `since` (time.monotonic()) on, or
    may not be read now: a failed read is then not sent again sooner than in its turn."""
    with _lock:
        last = _limited.get(urllib.parse.urlsplit(url).netloc)
    return last is not None and last >= since or left(url) > 0
