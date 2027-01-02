"""The pace of this process's public Binance REST reads, per host (docs/plans/paced-two-phase-warmup-20261203.zh.md).

Binance limits an IP to 2 400 request weight a minute on ``fapi/v1`` and to 500 ``fundingRate`` and ``fundingInfo``
requests in 5 minutes, and to 100 of the ``fundingRate`` ones that ask for more than 200 rows (USDⓈ-M general info, "Limits";
Get Funding Rate History, read 2027-01-02). A read waits until it fits half of each, over a sliding window,
so another run on the same host keeps the rest: a warm-up of hundreds of contracts then spreads over minutes instead of
drawing a ban (#4143). Live's account reads (engine.live_venue, #4225) are paced in the same weight budget, but up to
ACCOUNT_WEIGHT_PER_MINUTE (the brake's: BRAKE_WEIGHT_PER_MINUTE): an entry's or a connection's must answer within 30 s, so a
warm-up's reads leave them at least 450.
``futures/data`` (engine.metrics) has 1 000 requests in 5 minutes, and all of them: every contract's row falls due at
the same moment, so half would skip rows of runs Binance serves whole (reserve). The index klines (engine.index_read), as
many at once but light, share the weight budget and start STARTS a second. engine.binance_ban still holds a host
Binance banned.
"""
from __future__ import annotations

import collections
import threading
import time
import urllib.parse

WEIGHT_PER_MINUTE = 1200
# What is left of the minute is for Nautilus's own requests, which this module does not see but for entries' account refreshes
# (sent). The most of each in 60 seconds: its checks of open orders and positions (engine.live_node), 340, in the rarest minute
# 375, also while reads fail; open orders read again as the user stream reconnects, 80, or 200 while those reads fail; the account
# refresh every 60 seconds, 15 with repeats; the repeats of failed refreshes not counted here, 5 for each account read that
# succeeds beside one, 65; cancels (a dropped stream withdraws every entry that rests), single orders and instruments, 1 each.
# All of them in one minute, with the 10 an entry's refreshes may put past the limits below, leave 55 for the cancels (#6687). Not in
# this sum: trades its position check reads (5 a contract that differs), and a second refresh for an entry's read that failed first.
# Past 2 400 Binance refuses every request of the IP, closes and stops too (#6596), so an entry's read also waits for
# what Binance has counted for the IP (engine.live_venue.BinanceReadOnly.crowded): other processes and all of these.
ACCOUNT_WEIGHT_PER_MINUTE = 1650
BRAKE_WEIGHT_PER_MINUTE = 1680  # the drawdown brake's reads, 24 a minute if none fails: entries wait below it (#6687)
FUNDING_PER_5_MINUTES = 250
FUNDING_ROWS = 200  # a fundingRate request for more draws on the budget below instead (#7029)
FUNDING_PAGES_PER_5_MINUTES = 50
FUNDING_PATHS = ("/fapi/v1/fundingRate", "/fapi/v1/fundingInfo")
FUTURES_DATA_PER_5_MINUTES = 1000
STARTS, STARTS_WINDOW = 10, 0.95  # reserved reads of klines: a feed's ticks are a second apart, now and then less
KLINE_PATHS = ("/fapi/v1/klines", "/fapi/v1/premiumIndexKlines", "/fapi/v1/indexPriceKlines")
# Binance's published weights of the reads that weigh more than 1: (with a symbol, without one).
WEIGHTS = {"/fapi/v2/account": (5, 5), "/fapi/v1/accountConfig": (5, 5), "/fapi/v1/symbolConfig": (5, 5),
           "/fapi/v2/positionRisk": (5, 5), "/fapi/v3/positionRisk": (5, 5), "/fapi/v1/commissionRate": (20, 20),
           "/fapi/v1/openOrders": (1, 40),
           "/fapi/v1/openAlgoOrders": (1, 40), "/fapi/v1/premiumIndex": (1, 10), "/fapi/v1/aggTrades": (20, 20),
           "/fapi/v1/allOrders": (5, 5), "/fapi/v1/allAlgoOrders": (5, 5), "/fapi/v1/userTrades": (5, 5)}


def kline_weight(limit: int) -> int:
    """Binance's weight of a klines request of `limit` rows."""
    return 1 if limit < 100 else 2 if limit < 500 else 5 if limit <= 1000 else 10


def cost(url: str) -> tuple[str, int, float, int] | None:
    """(budget, units, window seconds, budget size) a read of `url` draws on; None for one not paced."""
    parts = urllib.parse.urlsplit(url)
    if parts.path in FUNDING_PATHS and int(urllib.parse.parse_qs(parts.query).get("limit", ["100"])[0]) > FUNDING_ROWS:
        return f"{parts.netloc} funding pages", 1, 300.0, FUNDING_PAGES_PER_5_MINUTES
    if parts.path in FUNDING_PATHS:
        return f"{parts.netloc} funding", 1, 300.0, FUNDING_PER_5_MINUTES
    if not parts.path.startswith("/fapi/"):
        return None
    if parts.path in KLINE_PATHS:
        limit = int(urllib.parse.parse_qs(parts.query).get("limit", ["500"])[0])
        return f"{parts.netloc} weight", kline_weight(limit), 60.0, WEIGHT_PER_MINUTE
    return f"{parts.netloc} weight", weight(parts.path, "symbol" in urllib.parse.parse_qs(parts.query)), 60.0, \
        WEIGHT_PER_MINUTE


def weight(path: str, symbol: bool) -> int:
    """Binance's weight of a ``/fapi/`` read other than klines, with or without a symbol."""
    return WEIGHTS.get(path, (1, 1))[0 if symbol else 1]


_spent: dict[str, collections.deque[tuple[float, int]]] = {}
_lock = threading.Lock()


def take(url: str, clock=None, sleep=None, *, account: bool = False, brake: bool = False) -> None:
    """Wait until a read of `url` fits its budget, then count it; an `account` read fits ACCOUNT_WEIGHT_PER_MINUTE, the brake's its own."""
    found = cost(url)
    if found is not None:
        budget, units, window, size = found
        size = BRAKE_WEIGHT_PER_MINUTE if brake else ACCOUNT_WEIGHT_PER_MINUTE if account else size
        _wait(budget, units, window, size, clock or time.monotonic, sleep or time.sleep, count=True)


def sent(url: str) -> None:
    """Count a read of `url` another client of this process sends, now, without waiting: later reads leave it room."""
    found = cost(url)
    if found is not None:
        with _lock:
            _spent.setdefault(found[0], collections.deque()).append((time.monotonic(), found[1]))


def spent(origin: str, since: float) -> int:
    """The weight counted for `origin` from `since` (monotonic), at most the last minute's."""
    with _lock:
        return sum(units for at, units in _spent.get(f"{urllib.parse.urlsplit(origin).netloc} weight", ()) if at >= since)


def room(origin: str, units: int, clock=None, sleep=None, *, account: bool = True, brake: bool = False,
         stopped=lambda: False) -> None:
    """Wait until `origin`'s weight budget has `units` free (all of it, for more), without counting them. For account
    reads: the reads of one account observation then wait before the first one, not between them. Else for the reads
    that must all be answered in one minute (engine.warmup_read.start). Once `stopped` it waits no longer."""
    size = BRAKE_WEIGHT_PER_MINUTE if brake else ACCOUNT_WEIGHT_PER_MINUTE if account else WEIGHT_PER_MINUTE
    _wait(f"{urllib.parse.urlsplit(origin).netloc} weight", min(units, size), 60.0, size, clock or time.monotonic,
          sleep or time.sleep, count=False, stopped=stopped)


def funding_room(origin: str, pages: int, others: int, stopped=lambda: False) -> None:
    """Wait until `origin` may be asked for `pages` fundingRate pages of more than FUNDING_ROWS and `others` funding reads
    (at most the whole of their budget), without counting them."""
    for budget, units, size in (("funding pages", pages, FUNDING_PAGES_PER_5_MINUTES), ("funding", others, FUNDING_PER_5_MINUTES)):
        _wait(f"{urllib.parse.urlsplit(origin).netloc} {budget}", min(units, size), 300.0, size, time.monotonic, time.sleep,
              count=False, stopped=stopped)


def fits(origin: str, units: int) -> bool:
    """Whether `units` of weight for public reads of `origin` fit now, all of them. It counts nothing: each is, as it goes out
    (sent)."""
    if units > WEIGHT_PER_MINUTE:
        return False
    with _lock:
        return not _room(f"{urllib.parse.urlsplit(origin).netloc} weight", units, 60.0, WEIGHT_PER_MINUTE, time.monotonic(),
                         count=False)


def _wait(budget: str, units: int, window: float, size: int, clock, sleep, *, count: bool,
          stopped=lambda: False) -> None:
    while not stopped():
        with _lock:
            wait = _room(budget, units, window, size, clock(), count=count)
        if not wait:
            return
        sleep(max(wait if count else min(wait, 1), 0.05))


def reserve(url: str, units: int = 1, *, wait: bool = False, stopped=None, clock=None, sleep=None) -> bool:
    """Count one read of a paced `url` (its weight, and STARTS a second), or else `units` futures/data reads at `url`'s host,
    once they fit; False, counting nothing, if they
    do not fit now and `wait` is not set (engine.feed must not hold one of the reads' few shared threads,
    engine.warmup_venue.POOL, and tries again on a later tick) or `stopped` says to wait no longer."""
    host, paced = urllib.parse.urlsplit(url).netloc, cost(url)
    draws = [(f"{host} futures data", units, 300.0, FUTURES_DATA_PER_5_MINUTES)] if paced is None else [
        (f"{host} starts", 1, STARTS_WINDOW, STARTS), paced]
    while True:
        with _lock:
            now = (clock or time.monotonic)()
            left = next((found for draw in draws if (found := _room(*draw, now, count=False))), 0)
            if not left:
                for draw in draws:
                    _room(*draw, now, count=True)
        if not left:
            return True
        if not wait or stopped is not None and stopped():
            return False
        (sleep or time.sleep)(max(left if stopped is None else min(left, 1), 0.05))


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

