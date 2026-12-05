"""The runner's warm-up at T, one flow for replay, Paper and Live (docs/plans/r1-runtime-contract-20261110.zh.md, 5).

A runner class puts Warming before the source's class, and engine.strategy.deferred_start has moved the source's
on_start and on_historical_bars aside. At T the runner:

0. (Paper and Live) has read, before T was chosen, what had closed already (preread), and from T - PRIME_LEAD_NS
   puts the one-minute bars of its requests up to T - 1 min into the native cache, then subscribes the first live
   minute's check (prime; `_warming_prime`);
1. (Paper and Live) waits SETTLE_NS, while Binance can still revise the kline that closed at T (2026-11-11 probe:
   close, volume and trade count changed until 5 to 10 s after T, never later), then reads every bar its requests
   cover from Binance's public klines (engine.klines) into the run's temporary Catalog, and the declared funding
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

import concurrent.futures
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from nautilus_trader.common import DataActor
from nautilus_trader.model import BarType
from nautilus_trader.persistence import ParquetDataCatalog
from nautilus_trader.trading import Strategy

from engine import klines, order_rules, rest_pace, warmup, warmup_log
from engine.config import MINUTE_NS, Refusal

SECOND_NS = 1_000_000_000
SETTLE_NS = 15 * SECOND_NS
# Paper and Live close a time bar on a timer at its bucket's end, but Binance's last minute of the bucket can arrive
# later (174 ms in the 2026-11-11 Paper trial, which dropped it): the aggregation waits this long (microseconds),
# and rc7 stamps the bar that much after the bucket's end.
BUILD_DELAY_US = 5_000_000
DEADLINE_NS = 45 * SECOND_NS  # the first live minute closes 60 s after T; its subscription must be in place by then
START_MARGIN_NS = 30 * SECOND_NS  # a Paper or Live T leaves the node this long to start
RETRY_NS = 2 * SECOND_NS
HOUR_NS = 3600 * SECOND_NS
DAY_NS = 24 * HOUR_NS
# An aggregated bar received this long after its bucket's end is late: rc7 closes a time bar on a monotonic-clock
# timer, which a host sleep or VM pause leaves behind for good (doctor 20261114-30); on time it comes BUILD_DELAY_US
# after the end.
AGGREGATE_LATE_NS = 60 * SECOND_NS
WAIT = timedelta(milliseconds=200)
# Paper and Live subscribe the first live minute's check this long after T when the cache was not primed (prime):
# Binance pushed the minute that closed at T by then in every trial (0.1 to 1.3 s, 2026-12-03), so the subscription
# sees the same bars as one made later.
FOLLOW_NS = 3 * SECOND_NS
# Paper and Live prime the cache this long before T (prime), once the minute that closed at T - 1 min has settled.
PRIME_LEAD_NS = MINUTE_NS - SETTLE_NS

# Per strategy ID: an instance's warm-up, out of the source's reach.
STATES: dict[str, dict] = {}
ACTORS: list[WarmupActor] = []
# The process's Binance REST reads run on these few threads, never one per contract: a runner's --pids-limit would
# cap its contracts (#4143: 518 contracts could not start a thread each); engine.rest_pace paces what they send.
WORKERS = 8


POOL = rest_pace.Pool(WORKERS)
FUNDING_SPAN_NS = 8 * 3600 * SECOND_NS  # Binance's longest funding interval
PUBLISH_NS = 60 * SECOND_NS  # a settlement is in the funding-rate history by then (2026-11-15 probe: 2 to 21 s)
# The pre-read (preread): (REST origin, instrument ID, period) -> the kline rows of [first, last] open times that had
# closed before it began.
PREREAD: dict[tuple[str, str, str], dict] = {}
# (Catalog, instrument ID) -> the last one-minute ts_event prime wrote there: fetch writes only the minutes after it.
PRIMED: dict[tuple[str, str], int] = {}
# The warm-ups set up in this process, so a forget queued on POOL (release) leaves a later warm-up's reads alone.
SETUPS = [0]
SETUPS_LOCK = threading.Lock()


def _aligned_step(bar_type: str) -> int | None:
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
    bucket, _aligned_step)."""
    step = _aligned_step(bar_type)
    return None if step is None else (stamped - BUILD_DELAY_US * 1000) // step * step


def late_aggregate(bar, now: int) -> bool:
    """Whether `bar`, received at `now`, is an aggregated time bar received more than AGGREGATE_LATE_NS after its
    bucket's end (bucket_end)."""
    if _aligned_step(str(bar.bar_type)) is None:
        return False
    end = bucket_end(str(bar.bar_type), bar.ts_event)
    return end is not None and now - end > AGGREGATE_LATE_NS


def clear() -> None:
    warmup_log.clear()
    STATES.clear()
    ACTORS.clear()
    PREREAD.clear()
    PRIMED.clear()
    TABLE.clear()


def read_until(fn: Callable[[], Any], deadline_ns: int, retry_ns: int = RETRY_NS) -> Any:
    """fn()'s answer, on the caller's background thread (rc7 has no executor for it): an OSError (the network) reads
    again after retry_ns while that is still before deadline_ns (wall clock) and is raised after; any other exception
    is raised at once."""
    while True:
        try:
            return fn()
        except OSError:
            if time.time_ns() + retry_ns >= deadline_ns:
                raise
            time.sleep(retry_ns / SECOND_NS)


def start_at(now_ns: int) -> int:
    """The first whole minute at least START_MARGIN_NS after `now_ns`: a Paper or Live start's T."""
    return -(-(now_ns + START_MARGIN_NS) // MINUTE_NS) * MINUTE_NS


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


class FundingPending(OSError):
    """A settlement due at or before T is not in Binance's funding-rate history yet: fetched again until the
    deadline, as a network failure is."""


class FundingTable:
    """Every contract's funding settlements and intervals as one read gives them, per REST origin (and reader): a pool's
    warm-up reads Binance's funding-rate history a few pages at a time for all its contracts instead of once each
    (engine.klines.all_settlements; fundingRate and fundingInfo share 500 requests in 5 minutes an IP). A window that
    reaches past the one held, or a call while a settlement of its end may still be published, reads the tail again
    from an hour before the newest held, at most every RETRY_NS: the contracts' reads of one T share it."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.held: dict[tuple, dict] = {}
        self.known: dict[tuple, dict] = {}

    def clear(self) -> None:
        with self.lock:
            self.held.clear()
            self.known.clear()

    def settled(self, symbol: str, start_ms: int, end_ms: int, proxy_url: str | None, get=klines.get_json,
                base: str | None = None) -> list[tuple[int, str]]:
        """(fundingTime ms, rate) of `symbol`'s settlements in [start_ms, end_ms], ascending."""
        key = (base or klines.REST_BASE, get)
        with self.lock:
            entry, now = self.held.get(key), time.time_ns()
            if entry is None or start_ms < entry["start"]:
                entry = self.held[key] = {"start": start_ms, "end": end_ms, "read_ns": now,
                                          "rows": klines.all_settlements(start_ms, end_ms, proxy_url, get, base)}
            elif end_ms > entry["end"] or (entry["read_ns"] < end_ms * klines.NS_PER_MS + PUBLISH_NS
                                           and now - entry["read_ns"] >= RETRY_NS):
                newest = max((stamp for rows in entry["rows"].values() for stamp in rows), default=entry["start"])
                end = max(end_ms, entry["end"])
                tail = klines.all_settlements(max(entry["start"], newest - HOUR_NS // klines.NS_PER_MS), end,
                                              proxy_url, get, base)
                for name, rows in tail.items():
                    entry["rows"].setdefault(name, {}).update(rows)
                entry.update(end=end, read_ns=now)
            return sorted((stamp, rate) for stamp, rate in entry["rows"].get(symbol, {}).items()
                          if start_ms <= stamp <= end_ms)

    def intervals(self, proxy_url: str | None, get=klines.get_json, base: str | None = None) -> dict[str, int]:
        """Every listed contract's funding interval (engine.klines.funding_intervals), read again only in a later
        hour: Binance changes it only after a settlement, which is on a whole hour."""
        key = (base or klines.REST_BASE, get)
        with self.lock:
            hour = time.time_ns() // HOUR_NS
            if self.known.get(key, {}).get("hour") != hour:
                self.known[key] = {"hour": hour, "intervals": klines.funding_intervals(proxy_url, get, base)}
            return self.known[key]["intervals"]


TABLE = FundingTable()


def _slot(ns: int) -> int:
    """The settlement hour of a funding time (market.store.funding_slot): Binance stamps a settlement up to some
    milliseconds after its hour."""
    return (ns + HOUR_NS // 2) // HOUR_NS * HOUR_NS


def settlements(instrument_id, at: int, count: int, proxy_url: str | None, get=klines.get_json,
                base: str | None = None) -> tuple[list, list]:
    """The last `count` settlements at or before `at` (engine.klines.settlements), and those stamped after `at` up to a
    minute after it (the settlement of `at`'s hour when Binance stamped it some milliseconds after the hour).
    FundingPending while the latest settlement due at or before `at` by the contract's funding interval now
    (engine.klines.funding_intervals) is after the latest known one but not yet published, so a start at a settlement's
    hour gets it as a replay does; WARMUP_INSUFFICIENT when Binance holds fewer. The interval, not the latest
    settlements' spacing: Binance changes it after a settlement (2026-11 probe: 8 to 1 hours, 1 to 4), and either
    interval makes that settlement due."""
    wanted = max(count, 1) + 1
    end_ms = (at + MINUTE_NS) // klines.NS_PER_MS
    held = TABLE.settled(klines.symbol(instrument_id), (at - wanted * FUNDING_SPAN_NS - HOUR_NS) // klines.NS_PER_MS,
                         end_ms, proxy_url, get, base)
    # Fewer in the window than asked: Binance may hold older ones (a contract suspended a while), read as before.
    seen = ([warmup.funding_update(instrument_id, stamp * klines.NS_PER_MS, rate) for stamp, rate in held[-wanted:]]
            if len(held) >= wanted else klines.settlements(instrument_id, at + MINUTE_NS, wanted, proxy_url, get, base))
    known = [update for update in seen if update.ts_event <= at]
    if known:
        interval = TABLE.intervals(proxy_url, get, base).get(klines.symbol(instrument_id), 8 * HOUR_NS)
        due = at // interval * interval
        if due > _slot(known[-1].ts_event) and not any(_slot(update.ts_event) == due for update in seen):
            raise FundingPending(f"{instrument_id}: the settlement of {utc(due)} is not in Binance's funding-rate "
                                 "history yet")
    if len(known) < count:
        raise Refusal("WARMUP_INSUFFICIENT", f"{instrument_id}: Binance holds {len(known)} of the {count} funding "
                                             f"settlements at or before {utc(at)}")
    return known[len(known) - count:], [update for update in seen if update.ts_event > at]


def published_settlements(instrument_id, settled_ns: int, next_ns: int, at_ns: int, proxy_url: str | None,
                          get=klines.get_json, base: str | None = None) -> list[tuple[int, str | None]]:
    """engine.cadence.Cadence.published: after a live feed gap, the settlements from `settled_ns` (the one named before
    it) through `at_ns` (the first estimate after it, which names `next_ns`), as (settlement hour, rate): those Binance's
    funding-rate history lists, `settled_ns` always, and the one before `next_ns` by the contract's funding interval now
    while the history does not list it yet. A settlement the history does not list has None, the stream's rate."""
    held = dict((_slot(stamp * klines.NS_PER_MS), rate) for stamp, rate in TABLE.settled(
        klines.symbol(instrument_id), (settled_ns - HOUR_NS // 2) // klines.NS_PER_MS, at_ns // klines.NS_PER_MS,
        proxy_url, get, base))
    latest = next_ns - TABLE.intervals(proxy_url, get, base).get(klines.symbol(instrument_id), 8 * HOUR_NS)
    stamps = {settled_ns, *(stamp for stamp in held if settled_ns <= stamp <= at_ns)}
    if settled_ns < latest <= at_ns:
        stamps.add(latest)
    return [(stamp, held.get(stamp)) for stamp in sorted(stamps)]


def fetch(instrument_id, at: int, declared, precisions: tuple[int, int], catalog: Path, proxy_url: str | None,
          get=klines.get_json, funding: int = 0, follow: bool = False,
          since: dict[str, int] | None = None, base: str | None = None, prime: bool = False):
    """Read the bars of every request at `at` from Binance's klines into `catalog`, each bar type once over the
    span its requests cover, and (`funding` declared or `follow`) the settlements: the last `funding` at or before `at`
    and the one of `at`'s hour (see settlements); returns each request's bars and both. WARMUP_INSUFFICIENT when
    Binance lacks a declared history or the minutes of a bucket. `since`: see requests. `base`: the REST origin
    (engine.klines.bars). `prime`: see prime; the one-minute bars it wrote are not written again."""
    since = since or {}
    planned = requests(at, declared, since)
    if prime:
        return _prime(instrument_id, at, planned, precisions, catalog, proxy_url, get, base)
    settled, following = settlements(instrument_id, at, funding, proxy_url, get, base) if funding or follow else ([], [])
    written = {}
    for period, (first, last) in spans(planned).items():
        found = _bars(instrument_id, period, warmup.bucket_start(first, period), last, precisions, proxy_url, get, base)
        if not found:
            raise Refusal("WARMUP_INSUFFICIENT", f"{instrument_id}: Binance has no {period} kline in "
                                                 f"[{utc(first)}, {utc(last)}]")
        primed = PRIMED.get((str(catalog), str(instrument_id))) if period == "1-MINUTE" else None
        fresh = found if primed is None else [bar for bar in found if bar.ts_event > primed]
        if fresh:
            ParquetDataCatalog(str(catalog)).write_bars(fresh, start=first if primed is None else primed + 1, end=last)
        written[period] = found
    answers = []
    for role, period, first, last in planned:
        found = [bar for bar in written["1-MINUTE" if role == "warm" else period] if first <= bar.ts_event <= last]
        count = dict(declared)[period]
        if role == "history" and not warmup.adjacent([bar.ts_event for bar in found], since.get(period, at), period,
                                                     count):
            raise Refusal("WARMUP_INSUFFICIENT", f"{instrument_id}: Binance holds {len(found)} of the {count} adjacent "
                                                 f"{period} bars that end at {utc(last)}")
        answers.append(found)
    return answers, settled, following


def spans(planned) -> dict[str, tuple[int, int]]:
    """Each bar type read for `planned` (requests) and the span of ts_event its requests cover: a warm-up's minutes
    are read as the one-minute type."""
    found: dict[str, tuple[int, int]] = {}
    for role, period, first, last in planned:
        source = "1-MINUTE" if role == "warm" else period
        low, high = found.get(source, (first, last))
        found[source] = (min(low, first), max(high, last))
    return found


def _bars(instrument_id, period: str, first_open: int, last: int, precisions: tuple[int, int], proxy_url: str | None,
          get=klines.get_json, base: str | None = None, keep: bool = False) -> list:
    """engine.klines.bars of [first_open, last]: the rows the pre-read holds from first_open on, then the rest read
    now, made bars together. `keep`: the pre-read holds them all afterwards."""
    key = (base or klines.REST_BASE, str(instrument_id), period)
    held = PREREAD.get(key)
    last_open = klines.last_open(period, last)
    step = warmup.period_ns(period)
    made: list = []
    if held is None or held["first"] > first_open:
        if not keep:
            return klines.bars(instrument_id, period, first_open, last, precisions, proxy_url, get, base)
        found = klines.rows(instrument_id, period, first_open, last_open, proxy_url, get, base)
    else:
        found = [row for row in held["rows"] if first_open <= int(row[0]) * klines.NS_PER_MS <= last_open]
        if held.get("precisions") == precisions:  # prime's bars: T makes only the rows read since (#4143)
            made = [bar for bar in held["bars"]
                    if first_open <= bar.ts_event + warmup.MILLISECOND_NS - step and bar.ts_event <= last]
        start = max(first_open, held["last"] + step)
        if start <= last_open:
            found += klines.rows(instrument_id, period, start, last_open, proxy_url, get, base)
    made += klines.to_bars(instrument_id, period, found[len(made):], last, precisions)
    if keep:
        PREREAD[key] = {"first": first_open, "last": last_open, "rows": found, "bars": made, "precisions": precisions}
    return made


def _prime(instrument_id, at: int, planned, precisions: tuple[int, int], catalog: Path, proxy_url: str | None,
           get=klines.get_json, base: str | None = None) -> list[tuple[int, int]]:
    """The one-minute requests of `planned` up to the minute that closed at `at` - 1 min (see prime): their bars
    written into `catalog` and held for fetch; returns each request's [first, last] so bounded, in `planned`'s order.
    None written when Binance has no such minute."""
    cut = at - MINUTE_NS - warmup.MILLISECOND_NS
    ranges = [(first, min(last, cut)) for role, period, first, last in planned
              if (role == "warm" or period == "1-MINUTE") and first <= cut]
    if not ranges:
        return []
    first = min(low for low, _ in ranges)  # a history's bound is a bar's ts_event; the read starts at its open
    found = _bars(instrument_id, "1-MINUTE", warmup.bucket_start(first, "1-MINUTE"), cut, precisions, proxy_url, get,
                  base, keep=True)
    if not found:
        return []
    ParquetDataCatalog(str(catalog)).write_bars(found, start=first, end=cut)
    PRIMED[(str(catalog), str(instrument_id))] = cut
    return ranges


def preread(instrument_ids, declared, funding: int, now_ns: int, proxy_url: str | None,
            get=klines.get_json, base: str | None = None) -> dict:
    """The warm-up's first part (docs/plans/paced-two-phase-warmup-20261203.zh.md), before its T is chosen: for a T
    as start_at would give it now, every contract's kline rows that had closed SETTLE_NS before now (Binance no longer
    revises them), into PREREAD, and (`funding` declared) the funding table, read on POOL at
    engine.rest_pace's pace. Hundreds of contracts then spread their reads over minutes; at T, fetch reads only what
    is newer. A read that fails leaves its part to fetch, which refuses as before: nothing here refuses."""
    at, cut, began = start_at(now_ns), (now_ns - SETTLE_NS) // MINUTE_NS * MINUTE_NS, time.monotonic()
    origin = base or klines.REST_BASE

    def read(instrument_id, period, first_open, last_open):
        rows = klines.rows(instrument_id, period, first_open, last_open, proxy_url, get, base)
        PREREAD[(origin, str(instrument_id), period)] = {"first": first_open, "last": last_open, "rows": rows}

    jobs = []
    for instrument_id in instrument_ids:
        for period, (first, last) in spans(requests(at, declared)).items():
            first_open = warmup.bucket_start(first, period)
            # the last open whose bar closed by the cut, on the period's own boundaries
            last_open = min(klines.last_open(period, last), warmup.bucket_start(cut, period) - warmup.period_ns(period))
            if first_open <= last_open:
                jobs.append(POOL.submit(read, instrument_id, period, first_open, last_open))
    if instrument_ids and funding:
        start_ms = (at - (max(funding, 1) + 1) * FUNDING_SPAN_NS - HOUR_NS) // klines.NS_PER_MS
        jobs.append(POOL.submit(TABLE.settled, "", start_ms, cut // klines.NS_PER_MS, proxy_url, get, base))
        jobs.append(POOL.submit(TABLE.intervals, proxy_url, get, base))
    concurrent.futures.wait(jobs)
    failed = [job.exception() for job in jobs if job.exception() is not None]
    return {"cut_ns": cut, "reads": len(jobs), "failed": len(failed), "seconds": round(time.monotonic() - began, 3),
            "errors": sorted({f"{type(error).__name__}: {error}"[:120] for error in failed})[:3]}


def preread_source(loaded, instrument_ids, proxy_url: str | None, base: str | None = None) -> None:
    """preread for a Paper or Live runner's source (engine.load.LoadedStrategy) now, its summary on stdout."""
    print("warm-up pre-read:", preread(instrument_ids, loaded.warmup, loaded.funding, time.time_ns(), proxy_url,
                                       base=base), flush=True)


def release(state: dict) -> None:
    """(Paper and Live) Drop what a completed warm-up no longer reads, held otherwise for the whole run (#4267): its
    histories, which the source and its journal (`_warming_begin`) have had, its settlements and its read's answer. The
    warm minutes stay: a Paper recovery's back-fill checks against them (engine.paper_session.Session.backfill). Once
    every instance's warm-up is over, the pre-read, the primed minutes and the funding table go too: only fetch, at T,
    reads them. On POOL, not the node's thread: a failed instance's read may still hold the table's lock."""
    state.update(received={}, delivered={}, settlements=None, thread=None,
                 expected={key: bars for key, bars in state["expected"].items() if key[0] == "warm"})
    if all(other["done"] for other in STATES.values()):
        POOL.submit(_forget_reads, SETUPS[0])


def _forget_reads(setups: int) -> None:
    """Drop the reads unless a warm-up was set up after the release that queued this: a pool thread can run it late,
    after a new warm-up primed (#4153: a test's queued forget cleared the next test's prime between it and its read at
    T, and that warm-up never completed)."""
    with SETUPS_LOCK:
        if setups != SETUPS[0]:
            return
        PREREAD.clear()
        PRIMED.clear()
    with TABLE.lock, SETUPS_LOCK:  # a failed read may hold the table; a setup never waits for that
        if setups == SETUPS[0]:
            TABLE.held.clear()
            TABLE.known.clear()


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
        Catalog and reads the settlements (Paper and Live; see fetch); a replay gives the `settlements` of its export
        instead. `follows`: the Paper or Live source reads funding (on_funding_rate). `reads`: `fetch` reads at T even
        without a request (a Paper recovery's interruption klines, engine.paper_session.Session.read_downtime).
        `since`: the aggregations a Paper recovery back-fills (see requests)."""
        with SETUPS_LOCK:
            SETUPS[0] += 1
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
        state = self._warming_state()
        fetching = state["fetch"] and (requests(state["at"], state["declared"], state["since"]) or state["funding"]
                                       or state["follow"]
                                       or state["reads"])
        when = state["at"] + (SETTLE_NS if fetching else 0)
        clock = self._warming_clock()
        if state["fetch"] is not None:  # Paper and Live: prime, and the first live minute's check by T + FOLLOW_NS
            if clock.timestamp_ns() < state["at"] - PRIME_LEAD_NS:
                clock.set_time_alert_ns("runner-warmup-prime", state["at"] - PRIME_LEAD_NS, self._warming_prime)
            elif clock.timestamp_ns() < state["at"] + SETTLE_NS:
                self._warming_prime()
            if clock.timestamp_ns() > state["at"] + FOLLOW_NS:
                self._warming_follow()
            else:
                clock.set_time_alert_ns("runner-warmup-follow", state["at"] + FOLLOW_NS, self._warming_follow)
        if clock.timestamp_ns() > when:
            self._warming_go()
        else:
            clock.set_time_alert_ns("runner-warmup", when, self._warming_go)

    def _warming_prime(self, _event=None) -> None:
        """Prime the native cache with the contract's one-minute bars up to the minute that closed at T - 1 min, read on
        POOL (fetch with `prime`), then subscribe the first live minute's check (WarmupActor.prime): rc7 subscribes a
        Binance connection's streams 300 ms apart, up to 200 a connection, so a pool's subscriptions take up to a
        minute (#4143: made at T + 3 s, 4 of 209 contracts missed the minute closing at T + 1 min). Nothing refuses
        here: without a primed cache the check subscribes at T + FOLLOW_NS (_warming_follow)."""
        state = self._warming_state()
        if state["done"] or not ACTORS:
            return
        instrument = Strategy.cache.__get__(self, type(self)).instrument(state["instrument_id"])
        if instrument is None:
            return
        precisions = (instrument.price_precision, instrument.size_precision)
        state["priming"] = POOL.submit(lambda: state["fetch"](state["instrument_id"], state["at"], state["declared"],
                                                              precisions, since=state["since"], prime=True))
        state["priming"].add_done_callback(lambda _: warmup_log.mark(state, "prime_read"))
        self._warming_clock().set_timer("runner-warmup-primed", WAIT, callback=self._warming_primed)

    def _warming_primed(self, _event=None) -> None:
        """Hand the prime's ranges to WarmupActor.prime once: a slow node delivers the WAIT timer's events it queued
        before the timer was cancelled (#4143 on the release host: each contract's prime requested about 70 times)."""
        state = self._warming_state()
        if state["primed"] or not state["priming"].done() and not state["done"]:
            return
        state["primed"] = True
        self._warming_clock().cancel_timer("runner-warmup-primed")
        if not state["done"] and state["priming"].exception() is None and state["priming"].result():
            warmup_log.mark(state, "prime_requested")
            ACTORS[0].prime(self, state["instrument_id"], state["at"], state["priming"].result())

    def _warming_follow(self, _event=None) -> None:
        """Subscribe the first live minute's check (WarmupActor.follow), when prime did not, once the minute that
        closed at T has passed, so that no live minute reaches the cache before the warm-up's."""
        state = self._warming_state()
        if ACTORS and not state["done"]:
            ACTORS[0].follow(self, state["instrument_id"], state["at"])

    def _warming_go(self, _event=None) -> None:
        state = self._warming_state()
        planned = requests(state["at"], state["declared"], state["since"])
        if state["fetch"] is None or not (planned or state["funding"] or state["follow"] or state["reads"]):
            return self._warming_request(planned, None)
        instrument = Strategy.cache.__get__(self, type(self)).instrument(state["instrument_id"])
        if instrument is None:
            return self._warming_stop("WARMUP_INSUFFICIENT", f"{state['instrument_id']}: the venue gave no instrument")
        precisions = (instrument.price_precision, instrument.size_precision)

        priming = state["priming"]

        def read():
            # after the contract's prime (queued on POOL before it, so running or done): their Catalog writes would
            # overlap, and the refused write would wait RETRY_NS
            if priming is not None:
                priming.exception()
            return state["fetch"](state["instrument_id"], state["at"], state["declared"], precisions,
                                  funding=state["funding"], follow=state["follow"], since=state["since"])

        state["read"] = read
        state["thread"] = POOL.submit(state["read"])
        state["thread"].add_done_callback(lambda _: warmup_log.mark(state, "read_at_t"))
        self._warming_clock().set_timer("runner-warmup-wait", WAIT, callback=self._warming_wait)

    def _warming_wait(self, _event=None) -> None:
        """The warm-up's read, on POOL: a network failure (OSError) is read again RETRY_NS later, on this timer
        rather than on a pool thread, while that is still before T + DEADLINE_NS (read_until's rule)."""
        state = self._warming_state()
        if state["done"]:
            return self._warming_clock().cancel_timer("runner-warmup-wait")
        now = self._warming_clock().timestamp_ns()
        if now >= state["at"] + DEADLINE_NS:
            found = state["result"]
            warmup_log.report(STATES, "timeout")
            return self._warming_stop("WARMUP_TIMEOUT", f"{state['instrument_id']}: the warm-up had not completed "
                                      f"{DEADLINE_NS // SECOND_NS} s after {utc(state['at'])} ({warmup_log.where(state)})"
                                      + (f" ({type(found).__name__}: {found})" if isinstance(found, BaseException) else ""))
        if state["requested"] or not state["thread"].done():
            return None
        failed = state["thread"].exception()
        if isinstance(failed, OSError) and now + RETRY_NS < state["at"] + DEADLINE_NS:
            state["result"] = failed
            if state.get("retry_at") is None:
                state["retry_at"] = now + RETRY_NS
            elif now >= state["retry_at"]:
                state["retry_at"] = None
                state["thread"] = POOL.submit(state["read"])
            return None
        if isinstance(failed, Refusal):
            return self._warming_stop(failed.code, str(failed))
        if failed is not None:
            return self._warming_stop("WARMUP_TIMEOUT", f"{state['instrument_id']}: Binance's history could not be read "
                                                         f"({type(failed).__name__}: {failed})")
        answers, state["settlements"], state["following"] = state["thread"].result()
        return self._warming_request(requests(state["at"], state["declared"], state["since"]), answers)

    def _warming_request(self, planned, answers) -> None:
        state = self._warming_state()
        state["requested"] = True
        warmup_log.mark(state, "requested")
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
        warmup_log.mark(state, "complete")
        if state["thread"]:
            self._warming_clock().cancel_timer("runner-warmup-wait")
        if state["funding"]:
            state["delivered"][warmup.FUNDING] = settled
            self._source_on_historical_funding_rates(list(settled))
        self._warming_begin()
        if state["fetch"] is not None:
            release(state)
            warmup_log.settled(STATES)

    def _warming_stop(self, code: str, text: str) -> None:
        state = self._warming_state()
        if state["done"]:
            return
        state["done"] = True
        if state["thread"]:
            self._warming_clock().cancel_timer("runner-warmup-wait")
        self._warming_failed(code, text)
        warmup_log.settled(STATES)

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


@dataclass
class WarmupActorConfig:
    live: bool = False  # Paper and Live: also check the first live minute after T


class WarmupActor(DataActor):
    """Warms each declared aggregation at its instance's T with the one-minute bars of the bucket T falls in; the
    responses come here, never to the source. In Paper and Live it also checks that the first live minute after T
    is the one that closes at T + 1 minute."""

    def __init__(self, config: WarmupActorConfig | None = None):
        super().__init__()
        ACTORS.append(self)
        self.live = bool(config and config.live)
        self.pending: dict[str, list[tuple]] = {}  # one-minute bar type: (first, last, expected, source, period)
        self.following: dict[str, tuple[int | None, Any]] = {}  # instrument ID: (T until checked, source)
        self.priming: dict[str, list[tuple]] = {}  # one-minute bar type: (first, last, source, T) of prime's requests

    def on_start(self) -> None:
        if self.live and STATES:  # a held Paper start warms nothing: no timer that would never stop
            warmup_log.watch(self.clock, lambda: all(state["done"] for state in STATES.values()))

    def warm(self, source, instrument_id, period: str, first: int, last: int, expected) -> None:
        minute = warmup.bar_type(instrument_id, "1-MINUTE")
        self.pending.setdefault(str(minute), []).append((first, last, expected, source, period))
        self.request_bars(minute, start=utc(first), end=utc(last), params={
            "bar_types": [str(warmup.aggregated_type(instrument_id, period))], "update_subscriptions": True,
            "skip_first_non_full_bar": False})

    def prime(self, source, instrument_id, at: int, ranges) -> None:
        """Request the one-minute bars fetch wrote for `ranges` (fetch with `prime`), in the warm-up's order, so the
        cache holds the warm-up's minutes up to T - 1 min as a replay's does (rc7 skips a cached bar older than the
        newest one, a requested one too); once they are answered, subscribe the first live minute's check: no live
        minute is older then, and the subscriptions have until the minute closing at T + 1 min, not T + 3 s to it."""
        minute = warmup.bar_type(instrument_id, "1-MINUTE")
        for first, last in ranges:
            self.priming.setdefault(str(minute), []).append((first, last, source, at))
            self.request_bars(minute, start=utc(first), end=utc(last))

    def on_historical_bars(self, bars) -> None:
        if not bars:
            return
        stamps = [bar.ts_event for bar in bars]
        primes = self.priming.get(str(bars[0].bar_type), [])
        for index, (first, last, source, at) in enumerate(primes):
            if first <= stamps[0] and stamps[-1] <= last:
                del primes[index]
                if not primes:
                    warmup_log.mark(source._warming_state(), "prime_answered")
                    self.follow(source, bars[0].bar_type.instrument_id, at)
                return None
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
        if self.live and str(instrument_id) not in self.following:
            self.following[str(instrument_id)] = (at, source)
            self.subscribe_bars(warmup.bar_type(instrument_id, "1-MINUTE"))

    def on_bar(self, bar) -> None:
        iid = str(bar.bar_type.instrument_id)
        at, source = self.following.get(iid, (None, None))
        if at is None or bar.ts_event < at:
            return
        self.following[iid] = (None, source)
        if bar.ts_event != at + MINUTE_NS - warmup.MILLISECOND_NS:
            source._warming_failed("WARMUP_NOT_ADJACENT", f"{iid}: the first live minute after {utc(at)} closed at "
                                                         f"{utc(bar.ts_event + warmup.MILLISECOND_NS)}")



def bar_capacity(declared) -> int:
    """The native cache's bars per type: the longest history and a day of minutes (by default it keeps 10,000)."""
    return max(10_000, max((count for _, count in declared), default=0) + 1440)
