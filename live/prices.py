"""Binance's public prices for the Live pages (docs/plans/remote-execution-plane-only-20261207.zh.md S1), each from the
venue of the run's own environment, so a Demo run is drawn at Demo's prices: the mark prices of the contracts that
Live's runs not yet ended trade, for their unrealised P&L and stop distances, read by the serving control in its own
thread only while its listing is read (a page, or the release tick's health probe) and kept in memory; and a
contract's one-minute klines over a window, for a run's chart, since Live records no bars of its own. They are a
glance, never the input of a check, an order or a record."""

from __future__ import annotations

from collections import OrderedDict
import math
import threading
import time
import urllib.request

from engine import binance_ban, contract_terms
from engine.live_errors import LiveRefusal
from engine.live_venue import VENUES, BinanceReadOnly, _NoRedirect, _Passing
from live.runs import ENDED

PREMIUM_INDEX, KLINES, EXCHANGE_INFO = "/fapi/v1/premiumIndex", "/fapi/v1/klines", "/fapi/v1/exchangeInfo"
REFRESH_SECONDS = 10
# No page asked for this long: no more reads until one asks again.
IDLE_SECONDS = 60
# A mark older than this is not shown: a failing read leaves the page without a price, never with an old one.
SHOWN_SECONDS = 60


# A chart's window: at most three days of minutes, read 1500 a page; the last KEPT windows that have ended are kept.
MAX_MINUTES, PAGE, MINUTE_MS, KEPT = 3 * 24 * 60, 1500, 60_000, 32


class _PublicRead(BinanceReadOnly):
    """Public reads only: no credential is held or sent."""

    PUBLIC = frozenset({PREMIUM_INDEX, KLINES, EXCHANGE_INFO})
    PRIVATE = frozenset()

    def __init__(self, origin: str):
        self.origin = origin
        self.opener = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))


def not_trading(symbols: list[str]) -> dict[str, str] | None:
    """The contracts of `symbols` the real venue does not trade now, with its status (engine.contract_terms.not_trading),
    which a page does not offer; None when Binance does not answer. One attempt, as the page waits for it; the account
    check refuses such a contract all the same."""
    venue = _PublicRead(VENUES["live"]["rest"])
    try:
        return None if binance_ban.left(venue.origin) else contract_terms.not_trading(
            venue._get_once(EXCHANGE_INFO, {})["symbols"], symbols)
    except (_Passing, LiveRefusal, KeyError, TypeError, AttributeError):
        return None


def premium_index(environment: str) -> dict[str, str]:
    """Every contract's mark price in `environment`, as Binance writes it (one read, weight 10)."""
    rows = _PublicRead(VENUES[environment]["rest"]).get(PREMIUM_INDEX)
    if not isinstance(rows, list):
        raise LiveRefusal("LIVE_ACCOUNT_RESPONSE", "Binance did not list mark prices")
    return {row["symbol"]: row["markPrice"] for row in rows
            if isinstance(row, dict) and isinstance(row.get("symbol"), str) and isinstance(row.get("markPrice"), str)}


_kept: OrderedDict[tuple, list[list[float]]] = OrderedDict()
_kept_lock = threading.Lock()


def minutes(environment: str, symbol: str, start: int, end: int, now_ms=lambda: time.time_ns() // 10**6) -> list:
    """`symbol`'s one-minute klines in `environment` opening from `start` up to `end` (ms, left out), oldest first, as
    [open ms, open, high, low, close, volume]; the last may still be forming."""
    if environment not in VENUES or not 0 < end - start <= MAX_MINUTES * MINUTE_MS:
        raise LiveRefusal("LIVE_CONFIG", f"a window of at most {MAX_MINUTES} minutes in live or demo")
    key = (environment, symbol, start, end)
    with _kept_lock:
        if key in _kept:
            return _kept[key]
    done, found, at, read = end + MINUTE_MS <= now_ms(), [], start, _PublicRead(VENUES[environment]["rest"])
    while at < end:
        # As many as the window still holds: Binance weighs a request by its limit.
        limit = min(PAGE, -(-(end - at) // MINUTE_MS))
        rows = read.get(KLINES, symbol=symbol, interval="1m", startTime=at, endTime=end - 1, limit=limit)
        if not isinstance(rows, list):
            raise LiveRefusal("LIVE_ACCOUNT_RESPONSE", "Binance did not list klines")
        try:
            page = [[int(opened), *map(float, (o, h, low, close, volume))] for opened, o, h, low, close, volume, *_ in rows]
            if not all(row[0] >= at and all(map(math.isfinite, row)) for row in page):
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            raise LiveRefusal("LIVE_ACCOUNT_RESPONSE", "Binance listed a kline that cannot be read or was not asked for") from None
        found += page
        if len(rows) < limit:
            break
        at = int(page[-1][0]) + MINUTE_MS
    if done:
        with _kept_lock:
            _kept[key] = found
            while len(_kept) > KEPT:
                _kept.popitem(last=False)
    return found


def wanted(listing: dict) -> dict[str, frozenset[str]]:
    """The contracts of the listing's runs that have not ended, by environment: an interrupted or unresolved run, or
    one whose state cannot be read now, may still hold a position."""
    found: dict[str, set[str]] = {}
    for run in listing.get("runs", []):
        environment = (run.get("config") or {}).get("environment")
        if (run.get("host") or {}).get("state") not in ENDED and environment in VENUES:
            found.setdefault(environment, set()).update(run.get("symbols") or [])
    return {environment: frozenset(symbols) for environment, symbols in found.items()}


class Marks:
    def __init__(self, read=premium_index, clock=time.monotonic, now_ns=time.time_ns) -> None:
        self.read, self.clock, self.now_ns = read, clock, now_ns
        self.lock = threading.Lock()
        self.asked: dict[str, frozenset[str]] = {}
        self.asked_at = float("-inf")
        self.found: dict[str, dict[str, tuple[float, str, int]]] = {}  # environment -> symbol -> (read at, mark, ns)

    def view(self, contracts: dict[str, frozenset[str]]) -> dict[str, dict[str, dict]]:
        """The fresh marks of `contracts` ({environment: {symbol: {mark, observed_ns}}}); asking keeps them read."""
        now = self.clock()
        with self.lock:
            self.asked, self.asked_at = contracts, now
            result: dict[str, dict[str, dict]] = {}
            for environment, symbols in contracts.items():
                kept = self.found.get(environment, {})
                result[environment] = {symbol: {"mark": kept[symbol][1], "observed_ns": str(kept[symbol][2])}
                                       for symbol in sorted(symbols)
                                       if symbol in kept and now - kept[symbol][0] < SHOWN_SECONDS}
            return result

    def refresh(self) -> None:
        """One pass: each asked environment's marks once, unless no page asked lately. A failed read keeps nothing new."""
        with self.lock:
            if self.clock() - self.asked_at >= IDLE_SECONDS:
                return
            contracts = dict(self.asked)
        for environment, symbols in contracts.items():
            if not symbols:
                continue
            try:
                marks = self.read(environment)
            except (LiveRefusal, KeyError, TypeError):
                continue
            read_at, ns = self.clock(), self.now_ns()
            with self.lock:
                # Only the asked contracts stay: a run that ended leaves no marks behind.
                self.found[environment] = {symbol: (read_at, marks[symbol], ns) for symbol in symbols if symbol in marks}
