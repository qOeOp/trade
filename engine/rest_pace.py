"""The pace of this process's public Binance REST reads, per host (docs/plans/paced-two-phase-warmup-20261203.zh.md).

Binance limits an IP to 2 400 request weight a minute on ``fapi/v1`` and to 500 ``fundingRate`` and ``fundingInfo``
requests in 5 minutes (USDⓈ-M general info, "Limits"). A read waits until it fits half of each, over a sliding window,
so another run on the same host keeps the rest: a warm-up of hundreds of contracts then spreads over minutes instead of
drawing a ban (#4143). Live's account reads (engine.live_venue, #4225) are paced in the same weight budget, but up to
all of the minute's: an entry's or a connection's must answer within 30 s, so a warm-up's reads never hold them back.
``futures/data`` (engine.metrics) has 1 000 requests in 5 minutes, and all of them: every contract's row falls due at
the same moment, so half would skip rows of runs Binance serves whole (reserve). engine.binance_ban still holds a host
Binance banned.
"""
from __future__ import annotations

import collections
import concurrent.futures
import queue
import threading
import time
import urllib.parse
from collections.abc import Callable

WEIGHT_PER_MINUTE = 1200
FUNDING_PER_5_MINUTES = 250
FUNDING_PATHS = ("/fapi/v1/fundingRate", "/fapi/v1/fundingInfo")
FUTURES_DATA_PER_5_MINUTES = 1000
# Binance's published weights of the reads that weigh more than 1: (with a symbol, without one).
WEIGHTS = {"/fapi/v2/account": (5, 5), "/fapi/v1/accountConfig": (5, 5), "/fapi/v1/symbolConfig": (5, 5),
           "/fapi/v3/positionRisk": (5, 5), "/fapi/v1/commissionRate": (20, 20), "/fapi/v1/openOrders": (1, 40),
           "/fapi/v1/openAlgoOrders": (1, 40), "/fapi/v1/premiumIndex": (1, 10)}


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
    return f"{parts.netloc} weight", weight(parts.path, "symbol" in urllib.parse.parse_qs(parts.query)), 60.0, \
        WEIGHT_PER_MINUTE


def weight(path: str, symbol: bool) -> int:
    """Binance's weight of a ``/fapi/`` read other than klines, with or without a symbol."""
    return WEIGHTS.get(path, (1, 1))[0 if symbol else 1]


_spent: dict[str, collections.deque[tuple[float, int]]] = {}
_lock = threading.Lock()


def take(url: str, clock=None, sleep=None, *, account: bool = False) -> None:
    """Wait until a read of `url` fits its budget, then count it; an `account` read fits all of Binance's minute."""
    found = cost(url)
    if found is not None:
        budget, units, window, size = found
        _wait(budget, units, window, 2 * size if account else size, clock or time.monotonic, sleep or time.sleep,
              count=True)


def room(origin: str, units: int, clock=None, sleep=None) -> None:
    """Wait until `origin`'s weight budget has `units` free for account reads (all of it, for more), without counting
    them: the reads of one account observation then wait before the first one, not between them."""
    _wait(f"{urllib.parse.urlsplit(origin).netloc} weight", min(units, 2 * WEIGHT_PER_MINUTE), 60.0,
          2 * WEIGHT_PER_MINUTE, clock or time.monotonic, sleep or time.sleep, count=False)


def _wait(budget: str, units: int, window: float, size: int, clock, sleep, *, count: bool) -> None:
    while True:
        with _lock:
            wait = _room(budget, units, window, size, clock(), count=count)
        if not wait:
            return
        sleep(max(wait, 0.05))


def reserve(url: str, units: int, *, wait: bool = False, clock=None, sleep=None) -> bool:
    """Count `units` futures/data reads at `url`'s host once they fit; without `wait`, False, counting nothing, if they
    do not fit now: the metrics feed must not hold one of the reads' few shared threads (engine.history.POOL), and
    tries again on a later tick."""
    budget = f"{urllib.parse.urlsplit(url).netloc} futures data"
    while True:
        with _lock:
            left = _room(budget, units, 300.0, FUTURES_DATA_PER_5_MINUTES, (clock or time.monotonic)(), count=True)
        if not left:
            return True
        if not wait:
            return False
        (sleep or time.sleep)(max(left, 0.05))


def _room(budget: str, units: int, window: float, size: int, now: float, *, count: bool) -> float:
    """Return 0 if `units` fit `budget` at `now`, counting them if `count`; else the seconds until enough of the oldest
    reads leave the window. Under _lock."""
    spent = _spent.setdefault(budget, collections.deque())
    while spent and spent[0][0] <= now - window:
        spent.popleft()
    used = sum(units for _, units in spent)
    if used + units <= size or not spent:
        if count:
            spent.append((now, units))
        return 0
    freed = used + units - size
    for at, drawn in spent:
        freed -= drawn
        if freed <= 0:
            return at + window - now
    return window


def clear() -> None:
    with _lock:
        _spent.clear()


class Pool:
    """(engine.history.POOL) A few daemon threads running submitted reads, each answered by a concurrent.futures.Future: unlike a
    ThreadPoolExecutor's, they never hold the process's exit for the reads still queued or running."""

    def __init__(self, workers: int) -> None:
        self.workers = workers
        self.jobs: queue.SimpleQueue[tuple[concurrent.futures.Future, Callable, tuple]] = queue.SimpleQueue()
        self.threads: list[threading.Thread] = []
        self.lock = threading.Lock()

    def submit(self, fn: Callable, *args) -> concurrent.futures.Future:
        found: concurrent.futures.Future = concurrent.futures.Future()
        self.jobs.put((found, fn, args))
        with self.lock:
            if len(self.threads) < self.workers:
                thread = threading.Thread(target=self.work, name=f"binance-rest-{len(self.threads)}", daemon=True)
                self.threads.append(thread)
                thread.start()
        return found

    def work(self) -> None:
        while True:
            found, fn, args = self.jobs.get()
            if not found.set_running_or_notify_cancel():
                continue
            try:
                found.set_result(fn(*args))
            except BaseException as exc:  # handed to whoever waits on the future
                found.set_exception(exc)
