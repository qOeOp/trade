"""The pace of this process's public Binance REST reads, per host (docs/plans/paced-two-phase-warmup-20261203.zh.md).

Binance limits an IP to 2 400 request weight a minute on ``fapi/v1`` and to 500 ``fundingRate`` and ``fundingInfo``
requests in 5 minutes (USDⓈ-M general info, "Limits"). A read waits until it fits half of each, over a sliding window,
so another run on the same host keeps the rest: a warm-up of hundreds of contracts then spreads over minutes instead of
drawing a ban (#4143). ``futures/data`` (engine.metrics) is not paced; engine.binance_ban still holds a host Binance
banned.
"""
from __future__ import annotations

import collections
import threading
import time
import urllib.parse

WEIGHT_PER_MINUTE = 1200
FUNDING_PER_5_MINUTES = 250
FUNDING_PATHS = ("/fapi/v1/fundingRate", "/fapi/v1/fundingInfo")


def kline_weight(limit: int) -> int:
    """Binance's weight of a klines request of `limit` rows."""
    return 1 if limit < 100 else 2 if limit < 500 else 5 if limit <= 1000 else 10


def cost(url: str) -> tuple[str, int, float, int] | None:
    """(budget, units, window seconds, budget size) a read of `url` draws on; None for one not paced."""
    parts = urllib.parse.urlsplit(url)
    if parts.path in FUNDING_PATHS:
        return f"{parts.netloc} funding", 1, 300.0, FUNDING_PER_5_MINUTES
    if not parts.path.startswith("/fapi/"):
        return None
    if parts.path == "/fapi/v1/klines":
        limit = int(urllib.parse.parse_qs(parts.query).get("limit", ["500"])[0])
        return f"{parts.netloc} weight", kline_weight(limit), 60.0, WEIGHT_PER_MINUTE
    return f"{parts.netloc} weight", 1, 60.0, WEIGHT_PER_MINUTE


_spent: dict[str, collections.deque[tuple[float, int]]] = {}
_lock = threading.Lock()


def take(url: str, clock=time.monotonic, sleep=time.sleep) -> None:
    """Wait until a read of `url` fits its budget, then count it."""
    found = cost(url)
    if found is None:
        return
    budget, units, window, size = found
    while True:
        with _lock:
            now = clock()
            spent = _spent.setdefault(budget, collections.deque())
            while spent and spent[0][0] <= now - window:
                spent.popleft()
            used = sum(units for _, units in spent)
            if used + units <= size or not spent:
                spent.append((now, units))
                return
            # wait until enough of the oldest reads leave the window
            freed, wait = used + units - size, window
            for at, count in spent:
                freed -= count
                if freed <= 0:
                    wait = at + window - now
                    break
        sleep(max(wait, 0.05))


def clear() -> None:
    with _lock:
        _spent.clear()
