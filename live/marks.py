"""The mark prices of the contracts that Live's runs not yet ended trade, for the pages' unrealised P&L and stop
distances (docs/plans/remote-execution-plane-only-20261207.zh.md S1): Binance's public premiumIndex of each run's own
environment, so a Demo run is marked at Demo's prices. The serving control reads them in its own thread, only while its
listing is read (a page, or the release tick's health probe), and keeps them in memory; they are a glance, never the
input of a check, an order or a record."""

from __future__ import annotations

import threading
import time
import urllib.request

from engine.live_errors import LiveRefusal
from engine.live_venue import VENUES, BinanceReadOnly, _NoRedirect
from live.runs import ENDED

PREMIUM_INDEX = "/fapi/v1/premiumIndex"
REFRESH_SECONDS = 10
# No page asked for this long: no more reads until one asks again.
IDLE_SECONDS = 60
# A mark older than this is not shown: a failing read leaves the page without a price, never with an old one.
SHOWN_SECONDS = 60


class _MarkRead(BinanceReadOnly):
    """Public reads only: no credential is held or sent."""

    PUBLIC = frozenset({PREMIUM_INDEX})
    PRIVATE = frozenset()

    def __init__(self, origin: str):
        self.origin = origin
        self.opener = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))


def premium_index(environment: str) -> dict[str, str]:
    """Every contract's mark price in `environment`, as Binance writes it (one read, weight 10)."""
    rows = _MarkRead(VENUES[environment]["rest"]).get(PREMIUM_INDEX)
    if not isinstance(rows, list):
        raise LiveRefusal("LIVE_ACCOUNT_RESPONSE", "Binance did not list mark prices")
    return {row["symbol"]: row["markPrice"] for row in rows
            if isinstance(row, dict) and isinstance(row.get("symbol"), str) and isinstance(row.get("markPrice"), str)}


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
