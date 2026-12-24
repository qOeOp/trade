"""Paper and Live: open interest and long/short ratios read from Binance's public REST, as the engine.strategy.Metrics
row a replay streams from its export (market.export, the rule binance-metrics-visible-v3) at the same stamps
(docs/plans/binance-metrics-rest-parity.zh.md). Outside the replay image: a replay never imports it.

A row describes ts_event, REST's timestamp (the archive's create_time), and reaches the strategy at ts_init,
10 minutes later; a source that declares METRICS = "1-HOUR" gets the row of minute 35 alone, 20 minutes later
(engine.config.METRICS_RHYTHMS, docs/plans/metrics-pool-20261224.zh.md). The export gives the values REST shows, so REST's row of a timestamp is the replay's: open interest
equal, the ratios equal but where the archive's 6 or 8 decimals sit at a tie of REST's 4 (probe 2026-11-15, four
contracts over 27 days: 141 of 31,104 position ratios off by 0.0001, 2 of each account ratio).

No credential: ``futures/data/*`` is public. REST publishes a row 23 to 183 s after its timestamp (probes 2026-10-31
and 2026-11-14), within the 10 minutes the rule allows; Paper and Live read it from PUBLISHED_NS after ts_event and
again every RETRY_NS for what is still missing, keep what they read, and hand the row over on the first tick at or
after ts_init, never before. A row still incomplete then is not waited for: one without open interest is skipped, and a
ratio still missing is None, as the archive leaves an empty one.

REST allows an IP 1 000 requests in 5 minutes and a row costs 4, so a process reads each row once for all its sources
(ROWS), every contract's row a first time before any a second; a source following more contracts than its rhythm leaves
requests for is refused as it subscribes (METRICS_OVER_LIMIT, engine.strategy.Subscriptions).
"""
from __future__ import annotations

import time
import urllib.parse
from datetime import timedelta
from decimal import Decimal
from typing import Any

from nautilus_trader.model import CustomData, InstrumentId
from nautilus_trader.trading import Strategy

from engine import history, klines, rest_pace, warmup_venue
from engine.config import METRICS_RHYTHMS, MINUTE_NS, MetricsRhythm
from engine.strategy import Metrics, metrics_data_type

RETRY_NS = 30 * 1_000_000_000
# A row's first read, this long after its timestamp: REST has published it by then (above), and a row it has not yet is
# read again RETRY_NS later and at ts_init. Reading at ts_init instead handed it over a read and a tick late (1 to 2 s,
# 2026-11-15 Paper trial).
PUBLISHED_NS = 4 * MINUTE_NS
STEP_NS = 5 * MINUTE_NS  # REST's rows
PAGE = 500  # the most rows a request gives
UNASKED_NS = 5 * 1_000_000_000  # a row no source asked for in this long is no longer waited for (its source stopped)
TICK = timedelta(seconds=1)
TIMER = "runner-metrics"  # the Feed's own timer on the source's clock, not a source timer (engine.paper_session)
EXACT = Decimal("1e-16")  # the export's decimal128(38, 16): a value reads back with 16 places in either mode
# The Metrics field each public endpoint gives, and the endpoint's field holding it.
ENDPOINTS = {"sum_open_interest": ("openInterestHist", "sumOpenInterest"),
             "count_toptrader_long_short_ratio": ("topLongShortAccountRatio", "longShortRatio"),
             "sum_toptrader_long_short_ratio": ("topLongShortPositionRatio", "longShortRatio"),
             "count_long_short_ratio": ("globalLongShortAccountRatio", "longShortRatio")}


def read(instrument_id, ts_event: int, wanted, proxy_url: str | None, get=klines.get_json) -> dict:
    """The fields of `wanted` (ENDPOINTS keys) that REST holds for its row stamped ts_event, as exact decimals. An
    endpoint's failure loses its own field only, a second ends the read (each may take the request's whole timeout); it is
    raised where the row's open interest is still wanted."""
    symbol = str(instrument_id).split("-PERP.")[0]
    stamp = ts_event // klines.NS_PER_MS
    found, failure = {}, None
    for name in wanted:
        endpoint, field = ENDPOINTS[name]
        query = {"symbol": symbol, "period": "5m", "startTime": stamp, "endTime": stamp, "limit": 1}
        try:
            rows = get(f"{klines.REST_BASE}/futures/data/{endpoint}?{urllib.parse.urlencode(query)}", proxy_url)
            row = next((row for row in rows if int(row["timestamp"]) == stamp), None)
            if row is not None and row.get(field) not in (None, ""):
                found[name] = Decimal(str(row[field])).quantize(EXACT)
        except Exception as exc:
            if failure:
                break
            failure = exc
    if failure and "sum_open_interest" in wanted and "sum_open_interest" not in found:
        raise failure
    return found


# (instrument ID, ts_event) -> what the process read of that row: the values found, the running or last read, when to read
# again, why the last read failed, and whether a pre-read already saw what REST will ever give.
ROWS: dict[tuple[str, int], dict] = {}
UNREAD: dict[tuple[str, int], int] = {}  # the rows due for a first read, not sent yet -> when a source last asked
history.CLEARS.extend((ROWS.clear, UNREAD.clear))


def row_of(instrument_id: str, ts_event: int) -> dict:
    return ROWS.setdefault((instrument_id, ts_event), {"found": {}, "thread": None, "retry_ns": 0, "error": "", "final": False})


def preread(contracts, after_ns: int, rhythm: MetricsRhythm, proxy_url: str | None, *, passes: int = 1, stopped=lambda: False,
            get=klines.get_json, clock=time.time_ns) -> int:
    """Read into ROWS what a Paper recovery owes: of each of `contracts` every row of `rhythm` due after `after_ns` that REST
    has published, a request an endpoint (up to PAGE rows of five minutes), on POOL within the limit; the requests sent. A
    pool's takes minutes: a second pass takes the row published meanwhile, of the contracts read before it. Once `stopped`
    it waits for the limit no longer. A read that fails or a stop leaves its rows to the back-fill (engine.paper_session)."""
    first = next_row(after_ns - rhythm.visible_ns + 1, rhythm)
    through, sent = dict.fromkeys(contracts, 0), 0

    def newest(now: int) -> int:  # the last row REST has published by now
        return next_row(now - PUBLISHED_NS + 1, rhythm) - rhythm.period_ns

    def work(contract: str, now: int) -> None:
        found: dict[int, dict] = {}
        until = min(now, first + (PAGE - 1) * STEP_NS)
        for name, (endpoint, field) in ENDPOINTS.items():
            query = {"symbol": contract.split("-PERP.")[0], "period": "5m", "startTime": first // klines.NS_PER_MS,
                     "endTime": until // klines.NS_PER_MS, "limit": PAGE}
            for row in get(f"{klines.REST_BASE}/futures/data/{endpoint}?{urllib.parse.urlencode(query)}", proxy_url):
                if row.get(field) not in (None, ""):
                    found.setdefault(int(row["timestamp"]) * klines.NS_PER_MS, {})[name] = Decimal(str(row[field])).quantize(EXACT)
        for ts_event in range(first, until + 1, rhythm.period_ns):
            row = row_of(contract, ts_event)
            row["found"].update(found.get(ts_event, {}))
            # An hour on, REST has all it will give; before, a row without open interest may still come.
            row["final"] = ts_event <= newest(now) and ("sum_open_interest" in row["found"] or now - ts_event > 60 * MINUTE_NS)
    for _ in range(passes):
        reads = []
        for contract in contracts:
            if newest(clock()) < max(first, through[contract] + 1):
                continue
            if not rest_pace.reserve(klines.REST_BASE, len(ENDPOINTS), wait=True, stopped=stopped):
                return sent
            now = clock()
            through[contract], sent = newest(now), sent + len(ENDPOINTS)
            reads.append(warmup_venue.POOL.submit(work, contract, now))
        for read_ in reads:
            read_.exception()
    return sent


def preread_ns(contracts: int) -> int:
    """About how long a pass of preread over `contracts` takes: a window of the limit for each 1 000 requests past the first."""
    return (contracts * len(ENDPOINTS) - 1) // rest_pace.FUTURES_DATA_PER_5_MINUTES * 5 * MINUTE_NS + MINUTE_NS


def next_row(at_ns: int, rhythm: MetricsRhythm) -> int:
    """The ts_event of the first row of `rhythm` stamped at or after `at_ns`."""
    return -(-(at_ns - rhythm.offset_ns) // rhythm.period_ns) * rhythm.period_ns + rhythm.offset_ns


class Feed:
    """Paper and Live: a source's Metrics subscription (engine.strategy.Subscriptions) served from REST on the runner's
    clock, each row handed to the source's on_data as the replay hands it. `_metrics_setup(read, rhythm)` comes first;
    `read` is `read` above with the run's proxy bound, `rhythm` what the source declares."""

    on_data: Any  # the strategy's
    log: Any

    def _metrics_setup(self, reader, rhythm: str = "5-MINUTE") -> None:
        self._metrics_read = reader
        self._metrics_rhythm = METRICS_RHYTHMS[rhythm]
        self._metrics_followed: dict[str, dict] = {}

    def _metrics_clock(self):
        return Strategy.clock.__get__(self, type(self))  # the runner's, not the source's guarded clock

    def _metrics_follow(self, instrument_id: str, after_ns: int | None = None) -> None:
        """From the first row the replay would still deliver: stamped at or after the instance's input start
        (engine.strategy.guard_callback) and due after now, or after `after_ns` (a Paper recovery's checkpoint cut:
        the rows due since then are back-filled, engine.paper_session)."""
        if instrument_id in self._metrics_followed:
            return
        clock = self._metrics_clock()
        after = clock.timestamp_ns() if after_ns is None else after_ns
        start = max(getattr(self, "_replay_input_start_ns", 0), after - self._metrics_rhythm.visible_ns + 1)
        self._metrics_followed[instrument_id] = {"instrument_id": instrument_id,
                                                 "ts_event": next_row(start, self._metrics_rhythm)}
        if TIMER not in clock.timer_names():
            clock.set_timer(TIMER, TICK, callback=self._metrics_tick)

    def _metrics_unfollow(self, instrument_id: str) -> None:
        self._metrics_followed.pop(instrument_id, None)
        if not self._metrics_followed and TIMER in self._metrics_clock().timer_names():
            self._metrics_clock().cancel_timer(TIMER)

    def _metrics_owed(self, now: int) -> list[dict]:
        """The followed contracts' states whose next row is due by `now` and not yet handed over."""
        return [state for state in self._metrics_followed.values()
                if state["ts_event"] + self._metrics_rhythm.visible_ns <= now]

    def _metrics_tick(self, _event=None) -> None:
        """Each followed contract's due rows; none once the source unfollowed it, even from a row's own on_data."""
        now = self._metrics_clock().timestamp_ns()
        for state in list(self._metrics_followed.values()):
            while self._metrics_followed.get(state["instrument_id"]) is state and self._metrics_step(state, now):
                pass

    def _metrics_step(self, state: dict, now: int) -> bool:
        """Advance one followed contract; True when it moved on to its next row. A row is read from PUBLISHED_NS after its
        timestamp and handed over on the first tick at or after due, as read by then: a read still running is not waited for."""
        key = instrument_id, ts_event = state["instrument_id"], state["ts_event"]
        if now < ts_event + PUBLISHED_NS:
            return False
        due, row = ts_event + self._metrics_rhythm.visible_ns, row_of(instrument_id, ts_event)
        thread = row["thread"]
        if thread is not None and not thread.done() and now < due:
            return False
        complete = len(row["found"]) == len(ENDPOINTS)
        if now >= due and (complete or thread is not None or row["error"]):
            self._metrics_hand(state)
            return True
        if not complete and now >= row["retry_ns"]:
            if thread is None:
                UNREAD[key] = now
            elif any(now - asked < UNASKED_NS for asked in UNREAD.values()):
                return False  # every row a first time before any a second
            wanted = [name for name in ENDPOINTS if name not in row["found"]]
            if not rest_pace.reserve(klines.REST_BASE, len(wanted)):  # a later tick reads it, or the row is skipped
                row["error"] = " (past Binance's 1 000 futures/data requests in 5 minutes)"
                return False
            UNREAD.pop(key, None)
            row["error"] = ""

            def work():
                try:
                    row["found"].update(self._metrics_read(instrument_id, ts_event, wanted))
                except Exception as exc:  # the network or an answer REST changed: try again until the deadline
                    row["error"] = f" ({type(exc).__name__}: {exc})"
            row["retry_ns"] = now + RETRY_NS
            row["thread"] = warmup_venue.POOL.submit(work)  # a few threads for every contract (engine.warmup_venue.POOL)
        return False

    def _metrics_hand(self, state: dict) -> None:
        """Hand the state's row over as read (one without open interest is skipped) and move on to the next row."""
        instrument_id, ts_event, rhythm = state["instrument_id"], state["ts_event"], self._metrics_rhythm
        read_, state["ts_event"] = row_of(instrument_id, ts_event), ts_event + rhythm.period_ns
        UNREAD.pop((instrument_id, ts_event), None)
        ROWS.pop((instrument_id, ts_event - rhythm.period_ns), None)  # every source of the contract has had that one
        found = read_["found"]
        if "sum_open_interest" in found:
            row = Metrics(InstrumentId.from_str(instrument_id), found["sum_open_interest"],
                          found.get("count_toptrader_long_short_ratio"),
                          found.get("sum_toptrader_long_short_ratio"), found.get("count_long_short_ratio"),
                          ts_event, ts_event + rhythm.visible_ns)
            self.on_data(CustomData(metrics_data_type(instrument_id), row))
        else:
            self.log.warning(f"metrics of {instrument_id} at {ts_event} were not read in time{read_['error']}; skipped")
