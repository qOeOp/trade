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
2. has WarmupActor warm each declared aggregation with the one-minute bars of the bucket T falls in,
   [floor(T, P), T), so that the first aggregated bar the source sees is complete; these responses go to the actor.
   A Paper recovery that crossed a bucket boundary of P (`since`, engine.paper_session.Session) warms from the start of
   the bucket its checkpoint was cut in instead: the native aggregator builds the buckets completed since, which rc7
   puts only into the cache (engine.paper_session.Session.backfill hands them to the source);
3. requests each declared history for the source (engine.warmup.history_range), for such a P at that bucket's start;
4. checks every response: the requested bars, ascending and adjacent, and (Paper and Live) exactly the bars written;
5. hands each history to the source's on_historical_bars once and the funding settlements (a replay's from its export,
   engine.warmup.funding_history) to its on_historical_funding_rates once, then runs its on_start (`_warming_begin`);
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
from nautilus_trader.model import BarType
from nautilus_trader.trading import Strategy

from engine import order_rules, warmup
from engine.config import MINUTE_NS

SECOND_NS = 1_000_000_000
# Paper and Live close a time bar on a timer at its bucket's end, but Binance's last minute of the bucket can arrive
# later (174 ms in the 2026-11-11 Paper trial, which dropped it): the aggregation waits this long (microseconds),
# and rc7 stamps the bar that much after the bucket's end. A replay builds with the same delay (engine.run).
# Published sources take a bar's bucket from ts_event - 60 s (research-round's strategy authoring), so the delay stays
# under one minute; any change of it is breaking for strategies and needs a changelog.d entry.
BUILD_DELAY_US = 5_000_000
HOUR_NS = 3600 * SECOND_NS
DAY_NS = 24 * HOUR_NS

# Per strategy ID: an instance's warm-up, out of the source's reach.
STATES: dict[str, dict] = {}
ACTORS: list[WarmupActor] = []
# What Paper and Live hold for a process's run (engine.warmup_venue, engine.warmup_read: outside the replay image)
# registers here how clear drops it.
CLEARS: list[Callable[[], None]] = []


def aligned_step(bar_type: str) -> int | None:
    """The step of an internally aggregated time bar type the hour (steps under an hour) or the day divides; None
    for any other bar type: only those buckets align."""
    kind = BarType.from_str(bar_type)
    if kind.is_externally_aggregated() or not kind.spec.is_time_aggregated():
        return None
    step = kind.spec.get_interval_ns()
    return step if step < HOUR_NS and HOUR_NS % step == 0 or step >= HOUR_NS and DAY_NS % step == 0 else None


def bucket_end(bar_type: str, stamped: int) -> int | None:
    """The end of the bucket an aggregated time bar of `bar_type` stamped `stamped` closes: the one its stamp, less
    the build delay, falls in, so a timer that slipped is judged by the bucket it should have closed (None: no aligned
    bucket, aligned_step)."""
    step = aligned_step(bar_type)
    return None if step is None else (stamped - BUILD_DELAY_US * 1000) // step * step


def clear() -> None:
    STATES.clear()
    ACTORS.clear()
    for drop in CLEARS:
        drop()


def utc(ns: int) -> datetime:
    return datetime.fromtimestamp(ns // SECOND_NS, UTC) + timedelta(microseconds=ns % SECOND_NS // 1000)


def requests(at: int, declared, since: dict[str, int] | None = None) -> list[tuple[str, str, int, int]]:
    """(role, period, first, last) of every request at `at`: "warm" for the one-minute bars of an aggregation's
    current bucket, "history" for a declared history; `first` and `last` bound the requested ts_event, a warm-up's
    `first` its bucket's first minute's (a replay's export Catalog covers ts_event from its first minute's on, and rc7
    asks the venue's client, which a replay lacks, for a requested span before that: the request is never answered).
    `since` maps an aggregation a Paper recovery back-fills to the start of the bucket its checkpoint was cut in: its
    warm-up starts there and its history ends just before it."""
    since = since or {}
    found = [("warm", period, since.get(period, warmup.bucket_start(at, period)) + MINUTE_NS - warmup.MILLISECOND_NS,
              at - warmup.MILLISECOND_NS)
             for period, _ in declared if period != "1-MINUTE" and (period in since
                                                                    or warmup.bucket_start(at, period) < at)]
    found.extend(("history", period, *warmup.history_range(since.get(period, at), period, count))
                 for period, count in declared if count)
    return found


def release(state: dict) -> None:
    """Drop what a completed warm-up no longer reads, held otherwise for the whole run (#4267, a replay's too: #4790): its
    histories, which the source and its journal (`_warming_begin`) have had, its settlements and its read's answer. The
    warm minutes stay: a Paper recovery's back-fill checks against them (engine.paper_session.Session.backfill)."""
    state.update(received={}, delivered={}, settlements=None, thread=None,
                 expected={key: bars for key, bars in state["expected"].items() if key[0] == "warm"})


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
    _warming_settled: Any  # (Paper and Live) gives the source the settlement of T's hour (step 6)

    def _warming_setup(self, strategy_id, instrument_id, at: int, declared, funding: int = 0,
                       fetch: Callable[..., tuple[list[list], list, list]] | None = None,
                       settlements: list | None = None, follows: bool = False, reads: bool = False,
                       since: dict[str, int] | None = None) -> None:
        """`fetch(instrument_id, at, declared, precisions, funding=funding, follow=..., since=...)` fills the run's
        Catalog and reads the settlements (Paper and Live; see engine.warmup_read.fetch); a replay gives the `settlements` of its export
        instead. `follows`: the Paper or Live source reads funding (on_funding_rate). `reads`: `fetch` reads at T even
        without a request (a Paper recovery's interruption klines, engine.paper_session.Session.read_downtime).
        `since`: the aggregations a Paper recovery back-fills (see requests)."""
        order_rules.WARMING.add(str(strategy_id))
        order_rules.CONTRACTS[str(strategy_id)] = instrument_id
        STATES[str(strategy_id)] = {
            "at": at, "instrument_id": instrument_id, "declared": declared, "funding": funding, "fetch": fetch,
            "settlements": settlements if fetch is None else None, "pending": set(), "received": {}, "expected": {},
            "delivered": {}, "result": None, "thread": None, "priming": None, "primed": False, "requested": False, "done": False,
            "follow": fetch is not None and follows and at % HOUR_NS == 0, "subscribed": False, "following": [],
            "reads": fetch is not None and reads, "since": dict(since or {})}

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
            # A replay does not wait for its aggregation warm-ups: its responses arrive in stream order.
            if role == "history" or answers is not None:
                state["pending"].add((role, period))
            if answers is not None:
                state["expected"][(role, period)] = answers[index]
        if ACTORS:
            ACTORS[0].follow(self, instrument_id, state["at"])
        for role, period, first, last in planned:
            if role == "warm":
                ACTORS[0].warm(self, instrument_id, period, first, last, state["expected"].get((role, period)))
            else:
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
        if not state["pending"]:
            self._warming_complete()
        return None

    def _warming_warmed(self, period: str) -> None:
        state = self._warming_state()
        state["pending"].discard(("warm", period))
        if state["requested"] and not state["pending"] and not state["done"]:
            self._warming_complete()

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
        self._warming_begin()
        release(state)
        self._warming_over(completed=True)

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
        """Lift the order gate and run the source's on_start; Paper first passes its recovery barrier. The
        settlement of T's hour then goes to a source subscribed to its contract's funding (step 6)."""
        order_rules.WARMING.discard(str(Strategy.strategy_id.__get__(self, type(self))))
        self._source_on_start()
        state = self._warming_state()
        if state["follow"] and state["subscribed"] and state["following"]:
            self._warming_settled(state["following"][0])


class WarmupActor(DataActor):
    """Warms each declared aggregation at its instance's T with the one-minute bars of the bucket T falls in; the
    responses come here, never to the source. Paper and Live also check the first live minute after T
    (engine.warmup_venue.WarmupActor)."""

    def __init__(self, config=None):
        super().__init__()
        ACTORS.append(self)
        self.pending: dict[str, list[tuple]] = {}  # one-minute bar type: (first, last, expected, source, period)

    def warm(self, source, instrument_id, period: str, first: int, last: int, expected) -> None:
        minute = warmup.bar_type(instrument_id, "1-MINUTE")
        self.pending.setdefault(str(minute), []).append((first, last, expected, source, period))
        self.request_bars(minute, start=utc(first), end=utc(last), params={
            "bar_types": [str(warmup.aggregated_type(instrument_id, period))], "update_subscriptions": True,
            "skip_first_non_full_bar": False})

    def on_historical_bars(self, bars) -> None:
        if not bars:
            return
        stamps = [bar.ts_event for bar in bars]
        queue = self.pending.get(str(bars[0].bar_type), [])
        for index, (first, last, expected, source, period) in enumerate(queue):
            if expected is not None and _same(bars, expected) or expected is None and (
                    stamps == sorted(set(stamps)) and first <= stamps[0] and stamps[-1] <= last):
                del queue[index]
                return source._warming_warmed(period)
        if queue:
            first, last, expected, source, period = queue.pop(0)
            source._warming_stop("WARMUP_NOT_ADJACENT", f"{bars[0].bar_type}: the {period} warm-up answered "
                                 f"{len(bars)} bars, not the minutes of [{utc(first)}, {utc(last)}]"
                                 + (" as written" if expected is not None else ""))

    def follow(self, source, instrument_id, at: int) -> None:
        """Paper and Live check the first live minute after T (engine.warmup_venue.WarmupActor); a replay does not."""


def cache_config(declared, **options) -> CacheConfig:
    """Paper's and Live's native cache. It keeps one quote, trade, mark, index price and funding update a contract:
    their streams tick every second and nothing reads past the newest (a source sees marks and funding through its
    callbacks, engine.cadence), so the default 10,000 held about 1.9 MiB a contract that no one read (#4915)."""
    return CacheConfig(use_instance_id=False, tick_capacity=1, bar_capacity=bar_capacity(declared), **options)


def bar_capacity(declared) -> int:
    """The native cache's bars per type: the longest history and a day of minutes (by default it keeps 10,000)."""
    return max(10_000, max((count for _, count in declared), default=0) + 1440)
