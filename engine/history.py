"""The runner's warm-up at T, one flow for replay, Paper and Live (docs/plans/r1-runtime-contract-20261110.zh.md, 5).

A runner class puts Warming before the source's class (Paper and Live: engine.warmup_venue.Warming, which adds the
steps marked Paper and Live and stays outside the replay image), and engine.strategy.deferred_start has moved the
source's on_start and on_historical_bars aside. At T the runner:

0. (Paper and Live) has read, before T was chosen, what had closed already (engine.warmup_read.preread), and from T - PRIME_LEAD_NS
   puts the one-minute bars of its requests up to T - 1 min into the native cache, then subscribes the first live
   minute's check (engine.warmup_read.fetch with `prime`; `_warming_prime`);
1. (Paper and Live) waits SETTLE_NS, while Binance can still revise the kline that closed at T (2026-11-11 probe:
   close, volume and trade count changed until 5 to 10 s after T, never later), then reads every bar its requests
   cover from Binance's public klines (engine.warmup_read.fetch) into the run's temporary Catalog, and the declared funding
   settlements from Binance's public funding-rate history (engine.klines.settlements), off the node's thread, until
   the settlement the contract's funding interval makes due at or before T is published (FundingPending; 2026-11-15
   probe: first answered 2 to 4 s after the settlement, while other answers still lacked it until 21 s after). A source
   that reads funding (on_funding_rate) starting on a whole hour has that history read too, declared or not, for the
   settlement of T's hour (step 6);
2. (nothing: a period's live bars are Binance's own klines, whole whenever T falls in their bucket);
3. requests each declared history for the source (engine.warmup.history_range); a Paper recovery that crossed a
   bucket boundary of P (`since`, engine.paper_session.Session) ends it before the bucket its checkpoint was cut in, and
   engine.paper_session.Session.backfill hands the source Binance's klines of the buckets closed since;
4. checks every response: the requested bars, ascending and adjacent, and (Paper and Live) exactly the bars written;
5. hands each history to the source's on_historical_bars once, a longer kline's trades and taker buys (engine.flow) right
   after it to its on_historical_data, if it has one, and the funding settlements (a replay's from its export,
   engine.warmup.funding_history) to its on_historical_funding_rates once; once every instance warming at T has
   warmed, it runs their on_start in the order they were set up (`_warming_begin`, `begin`), so no on_start runs
   before another's history has arrived, in replay, Paper and Live alike (#5323);
6. (Paper and Live) gives the settlement of T's hour that a replay streams after on_start to the source's
   on_funding_rate (`_warming_settled`), when the source subscribed to its contract's funding by the end of on_start;
   the live stream (engine.cadence) passed it before the source subscribed. A replay streams one stamped after T and
   never one stamped T itself, which a declared funding history holds.

Step 1 starts on a clock alert at T (T + SETTLE_NS when it reads Binance), also when the clock is at T already: the
native engine fires an alert after the data that arrives at its time, so a replay instance gets no data arriving at
T, whether T is the window's start or later (rc7 probe 2026-11-15: an alert set in on_start for the engine's start
time fires after that time's data, one set for a later time after that time's data too).

Until then the source's orders are refused (engine.order_rules.WARMING). A failure goes to `_warming_failed`: replay
and Paper record it and refuse the run, Live stops. Paper and Live refuse a start whose warm-up has not completed by
T + DEADLINE_NS (WARMUP_TIMEOUT), whose declared history Binance does not hold (WARMUP_INSUFFICIENT), or whose first
live minute is not the one that follows T (WARMUP_NOT_ADJACENT).
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from nautilus_trader.common import CacheConfig, DataActor
from nautilus_trader.trading import Strategy

from engine import flow, order_rules, warmup
from engine.config import MINUTE_NS

SECOND_NS = 1_000_000_000
HOUR_NS = 3600 * SECOND_NS
DAY_NS = 24 * HOUR_NS

# Per strategy ID: an instance's warm-up, out of the source's reach.
STATES: dict[str, dict] = {}
# Per strategy ID: an instance that has warmed and waits for the others warming at its T (`begin`).
WARMED: dict[str, Warming] = {}
ACTORS: list[WarmupActor] = []
# What Paper and Live hold for a process's run (engine.warmup_venue, engine.warmup_read: outside the replay image)
# registers here how clear drops it.
CLEARS: list[Callable[[], None]] = []


def kline_end(bar) -> int | None:
    """The close of a Binance kline longer than a minute (its ts_event is 1 ms before it); None for a minute bar."""
    return None if str(bar.bar_type).endswith("-1-MINUTE-LAST-EXTERNAL") else bar.ts_event + warmup.MILLISECOND_NS


def clear() -> None:
    STATES.clear()
    WARMED.clear()
    ACTORS.clear()
    for drop in CLEARS:
        drop()


def utc(ns: int) -> datetime:
    return datetime.fromtimestamp(ns // SECOND_NS, UTC) + timedelta(microseconds=ns % SECOND_NS // 1000)


def requests(at: int, declared, since: dict[str, int] | None = None) -> list[tuple[str, str, int, int]]:
    """(role, period, first, last) of every read at `at`: "history" for a declared history, the only role requested
    from the engine; `first` and `last` bound the ts_event read. `since` maps a period a Paper recovery back-fills to
    the start of the bucket its checkpoint was cut in: its history ends just before it, "backfill" reads its klines
    closing from that bucket's end through `at`, and "minutes" the one-minute bars from the earliest such bucket on,
    which the back-fill checks an order against (engine.paper_session.Session.submitted)."""
    since = since or {}
    found = [("history", period, *warmup.history_range(since.get(period, at), period, count))
             for period, count in declared if count]
    found += [("backfill", period, start + warmup.period_ns(period) - warmup.MILLISECOND_NS, at - warmup.MILLISECOND_NS)
              for period, start in since.items()]
    if since:
        found.append(("minutes", "1-MINUTE", min(since.values()) + MINUTE_NS - warmup.MILLISECOND_NS,
                      at - warmup.MILLISECOND_NS))
    return found


def begin(at: int) -> None:
    """Once every instance warming at T has warmed, start each in the order they were set up: its on_start
    (`_warming_begin`; Paper's also waits for engine.paper_session.Session.start's recovery checks), then drop what only
    its warm-up read. Paper and Live warm every instance at one T; a replay instance listed later, or whose history
    first holds later, warms at its own. A failed warm-up starts none of its T: the run is refused or stops
    (`_warming_failed`)."""
    peers = [(strategy_id, state) for strategy_id, state in STATES.items() if state["at"] == at and not state["begun"]]
    if any(strategy_id not in WARMED for strategy_id, _ in peers):
        return
    for strategy_id, state in peers:
        source, state["begun"] = WARMED.pop(strategy_id), True
        source._warming_begin()
        release(state)
        source._warming_over(completed=True)


def release(state: dict) -> None:
    """Drop what a completed warm-up no longer reads, held otherwise for the whole run (#4267, a replay's too: #4790): its
    histories, which the source and its journal (`_warming_begin`) have had, its settlements and its read's answer. A
    Paper recovery's back-fill reads (`requests`) stay for its back-fill (engine.paper_session.Session.backfill)."""
    state.update(received={}, delivered={}, settlements=None, thread=None,
                 flows={key: rows for key, rows in state["flows"].items() if key[0] != "history"},
                 expected={key: bars for key, bars in state["expected"].items() if key[0] != "history"})


def _same(found, expected) -> bool:
    """Whether the bars are equal as to_dict gives them (each price's and size's value and precision too), without
    to_dict: it decodes JSON, and a pool's warm-up answers compared that way took 40 % of a slow node's event loop."""
    return len(found) == len(expected) and all(map(_fields_equal, found, expected, strict=True))


def _fields_equal(one, other) -> bool:
    return (one.bar_type == other.bar_type and one.ts_event == other.ts_event and one.ts_init == other.ts_init
            and all(a.raw == b.raw and a.precision == b.precision for a, b in (
                (one.open, other.open), (one.high, other.high), (one.low, other.low), (one.close, other.close),
                (one.volume, other.volume))))


class Warming:
    """The runner's side of the warm-up, before the source's class. The runner's __init__ calls `_warming_setup`."""

    _source_on_start: Any
    _source_on_historical_bars: Any
    _source_on_historical_funding_rates: Any
    _source_on_historical_data: Any
    _runner_reads_flow: tuple[bool, bool] = (False, False)  # engine.strategy.deferred_start
    _warming_settled: Any  # (Paper and Live) gives the source the settlement of T's hour (step 6)

    def _warming_setup(self, strategy_id, instrument_id, at: int, declared, funding: int = 0,
                       fetch: Callable[..., tuple[list[list], list, list]] | None = None,
                       settlements: list | None = None, follows: bool = False, reads: bool = False,
                       since: dict[str, int] | None = None) -> None:
        """`fetch(instrument_id, at, declared, precisions, funding=funding, follow=..., since=...)` fills the run's
        Catalog and reads the settlements (Paper and Live; see engine.warmup_read.fetch); a replay gives the `settlements` of its export
        instead. `follows`: the Paper or Live source reads funding (on_funding_rate). `reads`: `fetch` reads at T even
        without a request (a Paper recovery's interruption klines, engine.paper_session.Session.read_downtime).
        `since`: the periods whose klines a Paper recovery back-fills (see requests)."""
        order_rules.WARMING.add(str(strategy_id))
        order_rules.CONTRACTS[str(strategy_id)] = instrument_id
        STATES[str(strategy_id)] = {
            "strategy_id": str(strategy_id), "at": at, "instrument_id": instrument_id, "declared": declared,
            "funding": funding, "fetch": fetch,
            "settlements": settlements if fetch is None else None, "pending": set(), "received": {}, "expected": {},
            "delivered": {}, "result": None, "thread": None, "priming": None, "primed": False, "requested": False, "done": False,
            "begun": False,
            "follow": fetch is not None and follows and at % HOUR_NS == 0, "subscribed": False, "following": [],
            "reads": fetch is not None and reads, "since": dict(since or {}), "flows": {}}

    def _warming_state(self) -> dict:
        return STATES[str(Strategy.strategy_id.__get__(self, type(self)))]

    def _warming_clock(self):
        return Strategy.clock.__get__(self, type(self))

    def on_start(self):
        """At T, on a clock alert (the module's docstring: also when the clock is at T already)."""
        state = self._warming_state()
        clock = self._warming_clock()
        if clock.timestamp_ns() > state["at"]:
            self._warming_go()
        else:
            clock.set_time_alert_ns("runner-warmup", state["at"], self._warming_go)

    def _warming_go(self, _event=None) -> None:
        state = self._warming_state()
        self._warming_request(requests(state["at"], state["declared"], state["since"]), None)

    def _warming_request(self, planned, answers) -> None:
        state = self._warming_state()
        state["requested"] = True
        self._warming_mark(state, "requested")
        instrument_id = state["instrument_id"]
        for index, (role, period, _, _) in enumerate(planned):
            if role == "history":
                state["pending"].add((role, period))
            if answers is not None:
                state["expected"][(role, period)] = answers[index]
        if ACTORS:
            ACTORS[0].follow(self, instrument_id, state["at"])
        for _, period, first, last in (request for request in planned if request[0] == "history"):
            Strategy.request_bars(self, warmup.bar_type(instrument_id, period),  # type: ignore[arg-type]
                                  start=utc(first), end=utc(last))
        if not state["pending"]:
            self._warming_complete()

    def on_historical_bars(self, bars):
        state = self._warming_state()
        if state["done"] or not bars:
            return None
        period = str(bars[0].bar_type).removeprefix(f"{state['instrument_id']}-").removesuffix("-LAST-EXTERNAL")
        key = ("history", period)
        if key not in state["pending"]:
            return None
        received = state["received"].setdefault(key, [])
        received.extend(bars)
        count = dict(state["declared"])[period]
        if len(received) < count:
            return None
        expected = state["expected"].get(key)
        if (len(received) != count or not warmup.adjacent([bar.ts_event for bar in received],
                                                          state["since"].get(period, state["at"]), period, count)
                or expected is not None and not _same(received, expected)):
            return self._warming_stop("WARMUP_NOT_ADJACENT", f"{Strategy.strategy_id.__get__(self, type(self))}: "
                                      f"{bars[0].bar_type} answered {len(received)} bars, not the {count} adjacent "
                                      "ones requested" + (" as written" if expected is not None else ""))
        state["pending"].discard(key)
        state["delivered"][period] = list(received)
        self._source_on_historical_bars(list(received))
        if self._runner_reads_flow[0] and period != "1-MINUTE":
            rows = self._warming_flow(period, received[0].bar_type, received[0].ts_event, received[-1].ts_event)
            if rows is None:  # stopped
                return None
            held = {row.data.ts_event for row in rows}
            if [row.data.ts_event for row in rows] != [bar.ts_event for bar in received if bar.ts_event in held] or flow.unheld(
                    len(received), len(rows)):
                return self._warming_stop("KLINE_FLOW_MISSING", f"{received[0].bar_type}: {len(rows)} of its warm-up's "
                                          f"{count} klines have their trades and taker buys")
            if rows:
                self._source_on_historical_data(rows)
        if not state["pending"]:
            self._warming_complete()
        return None

    def _warming_flow(self, period: str, bar_type, first: int, last: int) -> list | None:
        """The trades and taker buys (engine.flow) of a declared history's klines, which Paper and Live read with them; a
        replay's come from its export (engine.run)."""
        return self._warming_state()["flows"].get(("history", period), [])

    def _warming_complete(self) -> None:
        state = self._warming_state()
        settled = list(state["settlements"] or [])
        stamps = [update.ts_event for update in settled]
        if state["funding"] and (len(settled) != state["funding"] or stamps != sorted(set(stamps))
                                 or stamps[-1] > state["at"]):
            return self._warming_stop("WARMUP_INSUFFICIENT", f"{Strategy.strategy_id.__get__(self, type(self))}: "
                                      f"{len(settled)} funding settlements at or before {utc(state['at'])}, not the "
                                      f"{state['funding']} declared")
        state["done"] = True
        self._warming_mark(state, "complete")
        if state["thread"]:
            self._warming_clock().cancel_timer("runner-warmup-wait")
        if state["funding"]:
            state["delivered"][warmup.FUNDING] = settled
            self._source_on_historical_funding_rates(list(settled))
        WARMED[state["strategy_id"]] = self
        begin(state["at"])

    def _warming_stop(self, code: str, text: str) -> None:
        state = self._warming_state()
        if state["done"]:
            return
        state["done"] = True
        if state["thread"]:
            self._warming_clock().cancel_timer("runner-warmup-wait")
        self._warming_failed(code, text)
        self._warming_over(completed=False)

    def _warming_mark(self, state: dict, phase: str) -> None:
        """Paper and Live log when an instance reached `phase` (engine.warmup_venue); a replay does not."""

    def _warming_over(self, *, completed: bool) -> None:
        """Paper and Live drop their reads and log once every instance's warm-up is over (engine.warmup_venue)."""

    def _warming_failed(self, code: str, text: str) -> None:
        self._runner_breach(code, text)  # type: ignore[attr-defined]  # engine.strategy.Subscriptions or the runner's

    def subscribe_funding_rates(self, instrument_id, *args, **kwargs):
        state = self._warming_state()
        if str(instrument_id) == str(state["instrument_id"]):
            state["subscribed"] = True
        return super().subscribe_funding_rates(instrument_id, *args, **kwargs)  # type: ignore[misc]

    def _warming_begin(self) -> None:
        """Lift the order gate and run the source's on_start (`begin`); Paper first passes its recovery checks. The
        settlement of T's hour then goes to a source subscribed to its contract's funding (step 6)."""
        order_rules.WARMING.discard(str(Strategy.strategy_id.__get__(self, type(self))))
        self._source_on_start()
        state = self._warming_state()
        if state["follow"] and state["subscribed"] and state["following"]:
            self._warming_settled(state["following"][0])


class WarmupActor(DataActor):
    """Paper and Live check the first live minute after T here (engine.warmup_venue.WarmupActor); a replay's does
    nothing."""

    def __init__(self, config=None):
        super().__init__()
        ACTORS.append(self)

    def follow(self, source, instrument_id, at: int) -> None:
        """Paper and Live check the first live minute after T (engine.warmup_venue.WarmupActor); a replay does not."""


def cache_config(declared, **options) -> CacheConfig:
    """The native cache of a replay, Paper and Live: one quote, trade, mark, index price and funding update a contract,
    so a source reads the same tick history in all three (#5269). Paper's and Live's streams tick every second and
    nothing reads past the newest (engine.cadence); the default 10,000 held about 1.9 MiB a contract (#4915)."""
    return CacheConfig(use_instance_id=False, tick_capacity=1, bar_capacity=bar_capacity(declared), **options)


def bar_capacity(declared) -> int:
    """The native cache's bars per type: the longest history and a day of minutes (by default it keeps 10,000)."""
    return max(10_000, max((count for _, count in declared), default=0) + 1440)
