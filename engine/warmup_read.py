"""What Paper and Live read from Binance for their warm-ups (engine.history, steps 0 and 1): the pre-read before T is
chosen, the prime of the native cache, and at T the klines and funding settlements into the run's temporary Catalog.

A replay reads none of it (its Catalog and settlements come from its export), so it stays outside the replay image's
import closure (engine.config.RUNTIME_SOURCE_PATHS): a fix here leaves research's runtime identity alone
(docs/plans/replay-image-20261111.zh.md). engine.warmup_venue (FORGET) and engine.history.clear (CLEARS) drop what it
holds.
"""
from __future__ import annotations

import concurrent.futures
import threading
import time
from pathlib import Path

from engine import flow, history, klines, rest_pace, warmup, warmup_venue
from engine.config import MINUTE_NS, Refusal
from engine.history import HOUR_NS, SECOND_NS, requests, utc
from engine.warmup_venue import POOL, SETTLE_NS, start_at

FUNDING_SPAN_NS = 8 * 3600 * SECOND_NS  # Binance's longest funding interval
FUNDING_RETRY_NS = 5 * SECOND_NS  # between two reads of a settlement not published yet: each is a page or two of the 50 in 5 minutes
# The funding pages a T leaves room for: reads every FUNDING_RETRY_NS from T + SETTLE_NS until the warm-up's limit, two pages each.
FUNDING_PAGES_AT_T = 20
PUBLISH_NS = 60 * SECOND_NS  # a settlement is in the funding-rate history by then (2026-11-15 probe: 2 to 21 s)
# The pre-read (preread): (REST origin, instrument ID, period) -> the kline rows of [first, last] open times that had
# closed before it began.
PREREAD: dict[tuple[str, str, str], dict] = {}
# (Catalog, instrument ID) -> the last one-minute ts_event prime wrote there: fetch writes only the minutes after it.
PRIMED: dict[tuple[str, str], int] = {}
# (Catalog, instrument ID, period) of each longer history prime wrote whole: fetch writes none of its bars again.
EARLY: set[tuple[str, str, str]] = set()


class FundingPending(OSError):
    """A settlement due at or before T is not in Binance's funding-rate history yet: fetched again until the
    deadline, as a network failure is."""


class FundingTable:
    """Every contract's funding settlements and intervals as one read gives them, per REST origin (and reader): a pool's
    warm-up reads Binance's funding-rate history a few pages at a time for all its contracts instead of once each
    (engine.klines.all_settlements, paced by engine.rest_pace). A window that
    reaches past the one held, or a call while the settlement of its last whole hour may still be published, reads the tail
    again from an hour before the newest held, at most every FUNDING_RETRY_NS: the contracts' reads of one T share it."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.held: dict[tuple, dict] = {}
        self.known: dict[tuple, dict] = {}
        self.older: dict[tuple, list[tuple[int, str]]] = {}  # of a contract with fewer in the table's window than asked
        self.owed = 1  # the reads a T may still need: fundingInfo, and those of each contract whose history here is short or failed

    def clear(self) -> None:
        with self.lock:
            self.drop()

    def drop(self) -> None:
        """clear, under the lock its caller holds."""
        self.held.clear()
        self.known.clear()
        self.older.clear()
        self.owed = 1

    def settled(self, symbol: str, start_ms: int, end_ms: int, proxy_url: str | None, get=klines.get_json,
                base: str | None = None) -> list[tuple[int, str]]:
        """(fundingTime ms, rate) of `symbol`'s settlements in [start_ms, end_ms], ascending."""
        key = (base or klines.REST_BASE, get)
        with self.lock:
            entry, now = self.held.get(key), time.time_ns()
            if entry is None or start_ms < entry["start"]:
                entry = self.held[key] = {"start": start_ms, "end": end_ms, "read_ns": now,
                                          "rows": klines.all_settlements(start_ms, end_ms, proxy_url, get, base)}
            elif symbol not in entry.get("own", (symbol,)):  # one read_own could not read
                entry["rows"].update(klines.all_settlements(entry["start"], entry["end"], proxy_url, get, base, symbol))
                entry["own"].add(symbol)
            if end_ms > entry["end"] or (entry["read_ns"] < end_ms * klines.NS_PER_MS // HOUR_NS * HOUR_NS + MINUTE_NS + PUBLISH_NS
                                        and now - entry["read_ns"] >= FUNDING_RETRY_NS):
                newest = max((stamp for rows in entry["rows"].values() for stamp in rows), default=entry["start"])
                newest = max(newest, min(entry["end"], entry["read_ns"] // klines.NS_PER_MS) - FUNDING_SPAN_NS // klines.NS_PER_MS)  # none later is missing
                end = max(end_ms, entry["end"])
                tail = klines.all_settlements(max(entry["start"], newest - HOUR_NS // klines.NS_PER_MS), end,
                                              proxy_url, get, base)
                for name, rows in tail.items():
                    entry["rows"].setdefault(name, {}).update(rows)
                entry.update(end=end, read_ns=now)
            return sorted((stamp, rate) for stamp, rate in entry["rows"].get(symbol, {}).items()
                          if start_ms <= stamp <= end_ms)

    def read_own(self, symbols, start_ms: int, end_ms: int, proxy_url: str | None, get=klines.get_json,
                 base: str | None = None) -> list:
        """Hold the settlements of `symbols` alone in [start_ms, end_ms], each contract's from its own reads on POOL: the
        cheaper way for few contracts or a long history (funding_waits). The failures, whose contracts `settled` reads again."""
        now, rows, errors = time.time_ns(), dict[str, dict[int, str]](), []
        asked = {name: POOL.submit(klines.all_settlements, start_ms, end_ms, proxy_url, get, base, name) for name in symbols}
        for name, job in asked.items():
            try:
                rows[name] = job.result().get(name, {})
            except Exception as error:
                errors.append(error)
        with self.lock:
            self.held[(base or klines.REST_BASE, get)] = {"start": start_ms, "end": end_ms, "read_ns": now, "rows": rows, "own": set(rows)}
        return errors

    def completed(self, instrument_id, held: list[tuple[int, str]], end_ns: int, count: int, proxy_url: str | None,
                  get=klines.get_json, base: str | None = None) -> list[tuple[int, str]]:
        """`held` with the older settlements Binance holds of a contract suspended a while, read once: a T that waits for a
        settlement asks for them every two seconds (#7029)."""
        key = (base or klines.REST_BASE, get, str(instrument_id), end_ns, count)
        if key not in self.older:
            self.older[key] = [(update.ts_event // klines.NS_PER_MS, str(update.rate)) for update in klines.settlements(
                instrument_id, end_ns, count, proxy_url, get, base)]
        return sorted({**dict(self.older[key]), **dict(held)}.items())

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


def funding_waits(contracts: int, count: int) -> tuple[int, int]:
    """The 5-minute waits for Binance's limits that a pre-read of the last `count` settlements of `contracts` contracts takes:
    (read for all contracts at once, two pages for each 8 hours; read for each, at 4 hours a settlement and a quarter more for
    those that settle hourly or have a short history, and fundingInfo before and at T)."""
    return ((2 * (count + 1) + FUNDING_PAGES_AT_T - 1) // rest_pace.FUNDING_PAGES_PER_5_MINUTES,
            (contracts * (2 * (count + 1) // rest_pace.FUNDING_ROWS + 1) * 5 // 4 + 1) // rest_pace.FUNDING_PER_5_MINUTES)


def _slot(ns: int) -> int:
    """The settlement hour of a funding time (market.store.funding_slot): Binance stamps a settlement up to some
    milliseconds after its hour."""
    return (ns + HOUR_NS // 2) // HOUR_NS * HOUR_NS


def settlements(instrument_id, at: int, count: int, proxy_url: str | None, get=klines.get_json,
                base: str | None = None, ended: bool = False) -> tuple[list, list]:
    """The last `count` settlements at or before `at` (engine.klines.settlements), and those stamped after `at` up to a
    minute after it (the settlement of `at`'s hour when Binance stamped it some milliseconds after the hour).
    FundingPending while the latest settlement due at or before `at` by the contract's funding interval now
    (engine.klines.funding_intervals) is after the latest known one but not yet published, so a start at a settlement's
    hour gets it as a replay does; WARMUP_INSUFFICIENT when Binance holds fewer. The interval, not the latest
    settlements' spacing: Binance changes it after a settlement (2026-11 probe: 8 to 1 hours, 1 to 4), and either
    interval makes that settlement due. A contract that `ended` (not trading any more) has none due: Binance settles its
    funding no more."""
    wanted = max(count, 1) + 1
    end_ms = (at + MINUTE_NS) // klines.NS_PER_MS
    held = TABLE.settled(klines.symbol(instrument_id), (at - wanted * FUNDING_SPAN_NS - HOUR_NS) // klines.NS_PER_MS,
                         end_ms, proxy_url, get, base)
    if len(held) < wanted:
        held = TABLE.completed(instrument_id, held, at + MINUTE_NS, wanted, proxy_url, get, base)
    seen = [warmup.funding_update(instrument_id, stamp * klines.NS_PER_MS, rate) for stamp, rate in held[-wanted:]]
    known = [update for update in seen if update.ts_event <= at]
    if known and not ended:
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
    while the history does not list it yet. A settlement the history does not list has None, the stream's rate. The
    read ends a minute after the whole hour at or before `at_ns`, the last a settlement can fall on: the contracts a
    reconnect brings back within the hour share one read (#5171)."""
    end_ms = (at_ns // HOUR_NS * HOUR_NS + MINUTE_NS) // klines.NS_PER_MS
    held = dict((_slot(stamp * klines.NS_PER_MS), rate) for stamp, rate in TABLE.settled(
        klines.symbol(instrument_id), (settled_ns - HOUR_NS // 2) // klines.NS_PER_MS, end_ms, proxy_url, get, base))
    latest = next_ns - TABLE.intervals(proxy_url, get, base).get(klines.symbol(instrument_id), 8 * HOUR_NS)
    stamps = {settled_ns, *(stamp for stamp in held if settled_ns <= stamp <= at_ns)}
    if settled_ns < latest <= at_ns:
        stamps.add(latest)
    return [(stamp, held.get(stamp)) for stamp in sorted(stamps)]


def fetch(instrument_id, at: int, declared, precisions: tuple[int, int], catalog: Path, proxy_url: str | None,
          get=klines.get_json, funding: int = 0, follow: bool = False,
          since: dict[str, int] | None = None, base: str | None = None, prime: bool = False,
          flows: dict[tuple[str, str], list] | None = None, ended: bool = False):
    """Read the bars of every request at `at` from Binance's klines into `catalog`, each bar type once over the
    span its requests cover, and (`funding` declared or `follow`) the settlements: the last `funding` at or before `at`
    and the one of `at`'s hour (see settlements); returns each request's bars and both. WARMUP_INSUFFICIENT when
    Binance lacks a declared history. `since`: see requests. `base`: the REST origin
    (engine.klines.bars). `ended`: see settlements. `prime`: see _prime; the bars it wrote are not written again. The
    files wait beside the Catalog's own until the contract's turn (engine.warmup_venue.shelve). `flows`: filled with the
    trades and taker buys (engine.flow) of each longer history's and back-fill's klines, from the rows its bars are of."""
    since = since or {}
    planned = requests(at, declared, since)
    if prime:
        return _prime(instrument_id, at, planned, precisions, catalog, proxy_url, get, base, flows)
    settled, following = settlements(instrument_id, at, funding, proxy_url, get, base, ended) if funding or follow else ([], [])
    written, given = {}, dict[str, dict]()
    made: set[tuple[str, str]] = set()  # the flows made before T, of klines Binance no longer revises
    for period, (first, last) in spans(planned).items():
        found = _bars(instrument_id, period, warmup.bucket_start(first, period), last, precisions, proxy_url, get, base,
                      given=given if flows is not None else None)
        if not found:
            raise Refusal("WARMUP_INSUFFICIENT", f"{instrument_id}: Binance has no {period} kline in "
                                                 f"[{utc(first)}, {utc(last)}]")
        primed = PRIMED.get((str(catalog), str(instrument_id))) if period == "1-MINUTE" else None
        fresh = found if primed is None else [bar for bar in found if bar.ts_event > primed]
        early = (str(catalog), str(instrument_id), period) in EARLY
        if fresh and not early:
            warmup_venue.shelve(catalog, instrument_id, "at-t", fresh, first if primed is None else primed + 1, last)
        written[period] = found
        if early and flows is not None and ("history", period) in flows:
            made.add(("history", period))
    answers = []
    for role, period, first, last in planned:
        found = [bar for bar in written[period] if first <= bar.ts_event <= last]
        count = dict(declared)[period] if role == "history" else (last - first) // warmup.period_ns(period) + 1
        if role != "minutes" and not warmup.adjacent([bar.ts_event for bar in found], last + warmup.MILLISECOND_NS,
                                                     period, count):
            raise Refusal("WARMUP_INSUFFICIENT", f"{instrument_id}: Binance holds {len(found)} of the {count} adjacent "
                                                 f"{period} bars that end at {utc(last)}")
        answers.append(found)
        if flows is not None and role != "minutes" and period != "1-MINUTE" and (role, period) not in made:
            flows[(role, period)] = [flow.of_kline(bar, given[period][bar.ts_event]) for bar in found]
    return answers, settled, following


def spans(planned) -> dict[str, tuple[int, int]]:
    """Each bar type read for `planned` (requests) and the span of ts_event its requests cover."""
    found: dict[str, tuple[int, int]] = {}
    for _, period, first, last in planned:
        low, high = found.get(period, (first, last))
        found[period] = (min(low, first), max(high, last))
    return found


def _bars(instrument_id, period: str, first_open: int, last: int, precisions: tuple[int, int], proxy_url: str | None,
          get=klines.get_json, base: str | None = None, keep: bool = False, given: dict[str, dict] | None = None) -> list:
    """engine.klines.bars of [first_open, last]: the rows the pre-read holds from first_open on, then the rest read
    now, made bars together. `keep`: the pre-read holds them all afterwards. `given`: filled with the
    period's rows by their bars' ts_event."""
    key = (base or klines.REST_BASE, str(instrument_id), period)
    held = PREREAD.get(key)
    last_open = klines.last_open(period, last)
    step = warmup.period_ns(period)
    made: list = []
    if held is None or held["first"] > first_open:
        if not keep and given is None:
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
    if given is not None:
        given[period] = {int(row[6]) * klines.NS_PER_MS: row for row in found}
    made += klines.to_bars(instrument_id, period, found[len(made):], last, precisions)
    if keep:
        PREREAD[key] = {"first": first_open, "last": last_open, "rows": found, "bars": made, "precisions": precisions}
    return made


def _prime(instrument_id, at: int, planned, precisions: tuple[int, int], catalog: Path, proxy_url: str | None,
           get=klines.get_json, base: str | None = None, flows: dict | None = None) -> list[tuple[str, int, int]]:
    """What `planned` can have written before T, as (period, first, last) of each request, in `planned`'s order: the
    one-minute requests up to the minute that closed at `at` - 1 min, none when Binance has no such minute, and each
    longer history the pre-read holds whole (_early). Their bars are written and held for fetch."""
    early = _early(instrument_id, at, planned, precisions, catalog, base, flows)
    cut = at - MINUTE_NS - warmup.MILLISECOND_NS
    ranges = [(first, min(last, cut)) for _, period, first, last in planned if period == "1-MINUTE" and first <= cut]
    if not ranges:
        return early
    first = min(low for low, _ in ranges)  # a history's bound is a bar's ts_event; the read starts at its open
    found = _bars(instrument_id, "1-MINUTE", warmup.bucket_start(first, "1-MINUTE"), cut, precisions, proxy_url, get,
                  base, keep=True)
    if not found:
        return early
    warmup_venue.shelve(catalog, instrument_id, "early", found, first, cut)
    PRIMED[(str(catalog), str(instrument_id))] = cut
    return [("1-MINUTE", low, high) for low, high in ranges] + early


def _early(instrument_id, at: int, planned, precisions: tuple[int, int], catalog: Path,
           base: str | None = None, flows: dict | None = None) -> list[tuple[str, int, int]]:
    """The declared histories longer than a minute whose klines had all closed by the pre-read's cut, so that Binance
    revises none of them: their bars written before T, without a read, and their `flows` (fetch) made. A history the pre-read lacks a kline of, or that
    ends in the bucket closing at T, is left to fetch."""
    found = []
    for role, period, first, last in planned:
        held = PREREAD.get((base or klines.REST_BASE, str(instrument_id), period))
        if role != "history" or period == "1-MINUTE" or held is None or held["last"] < klines.last_open(period, last):
            continue
        held.update(bars=klines.to_bars(instrument_id, period, held["rows"], at, precisions), precisions=precisions)
        bars = [bar for bar in held["bars"] if first <= bar.ts_event <= last]
        if len(bars) == (last - first) // warmup.period_ns(period) + 1:
            warmup_venue.shelve(catalog, instrument_id, "early", bars, first, last)
            EARLY.add((str(catalog), str(instrument_id), period))
            found.append((period, first, last))
            if flows is not None:
                rows = {int(row[6]) * klines.NS_PER_MS: row for row in held["rows"]}
                flows[(role, period)] = [flow.of_kline(bar, rows[bar.ts_event]) for bar in bars]
    return found


def preread(instrument_ids, declared, funding: int, now_ns: int, proxy_url: str | None,
            get=klines.get_json, base: str | None = None, cut_ns: int | None = None) -> dict:
    """The warm-up's first part (docs/plans/paced-two-phase-warmup-20261203.zh.md), before its T is chosen: for a T
    as start_at would give it now, every contract's kline rows that had closed SETTLE_NS before now (Binance no longer
    revises them), into PREREAD, and (`funding` declared) the funding table, for all
    contracts at once or for each, whichever waits less (funding_waits), read on POOL at engine.rest_pace's pace. Hundreds of contracts then spread their reads over minutes; at T, fetch reads only what
    is newer. A Paper recovery's rows since its checkpoint's `cut_ns` are among them (requests' `since`), of the
    buckets that end by the T expected or in the two minutes the reads and `start` may add. A read that fails leaves its part to fetch, which refuses as before: nothing here refuses."""
    at, cut, began = start_at(now_ns), (now_ns - SETTLE_NS) // MINUTE_NS * MINUTE_NS, time.monotonic()
    origin = base or klines.REST_BASE
    since = {period: start for period, _ in declared if cut_ns and period != "1-MINUTE"
             and (start := warmup.bucket_start(cut_ns, period)) + warmup.period_ns(period) <= at + 2 * MINUTE_NS}

    def read(instrument_id, period, first_open, last_open):
        rows = klines.rows(instrument_id, period, first_open, last_open, proxy_url, get, base)
        PREREAD[(origin, str(instrument_id), period)] = {"first": first_open, "last": last_open, "rows": rows}

    jobs, own, reads = [], [], 0
    for instrument_id in instrument_ids:
        for period, (first, last) in spans(requests(at, declared, since)).items():
            first_open = warmup.bucket_start(first, period)
            # the last open whose bar closed by the cut, on the period's own boundaries
            last_open = min(klines.last_open(period, last), warmup.bucket_start(cut, period) - warmup.period_ns(period))
            if first_open <= last_open:
                jobs.append(POOL.submit(read, instrument_id, period, first_open, last_open))
    if instrument_ids and funding:
        start_ms = (at - (max(funding, 1) + 1) * FUNDING_SPAN_NS - HOUR_NS) // klines.NS_PER_MS
        jobs.append(POOL.submit(TABLE.intervals, proxy_url, get, base))
        at_once, each = funding_waits(len(instrument_ids), funding)
        if each < at_once:
            symbols = [klines.symbol(one) for one in instrument_ids]
            reads, own = len(symbols), TABLE.read_own(symbols, start_ms, cut // klines.NS_PER_MS, proxy_url, get, base)
        else:
            jobs.append(POOL.submit(TABLE.settled, "", start_ms, cut // klines.NS_PER_MS, proxy_url, get, base))
    concurrent.futures.wait(jobs)
    if instrument_ids and funding:
        entry = TABLE.held.get((origin, get))  # none: T reads all contracts at once again
        TABLE.owed = 1 if entry is None else 1 + sum(len(entry["rows"].get(klines.symbol(one), ())) <= funding for one in instrument_ids)
    failed = own + [job.exception() for job in jobs if job.exception() is not None]
    return {"cut_ns": cut, "reads": len(jobs) + reads, "failed": len(failed), "seconds": round(time.monotonic() - began, 3),
            "errors": sorted({f"{type(error).__name__}: {error}"[:120] for error in failed})[:3]}


def preread_source(loaded, instrument_ids, proxy_url: str | None, base: str | None = None,
                   cut_ns: int | None = None) -> None:
    """preread for a Paper or Live runner's source (engine.load.LoadedStrategy) now, its summary on stdout."""
    print(preread_text(preread(instrument_ids, loaded.warmup, loaded.funding, time.time_ns(), proxy_url, base=base,
                               cut_ns=cut_ns)), flush=True)


def start(instrument_ids, base: str | None = None, stopped=lambda: False) -> int:
    """A Paper or Live start's T (engine.warmup_venue.start_at), chosen once the request budgets have room for the prime's
    read of every contract and for the funding read at T. The reads before T can have spent them: 513 contracts'
    primes then waited until after T, and two contracts subscribed too late for the first live minute (WARMUP_NOT_ADJACENT, 2026-12-24). Once
    `stopped` it waits no longer."""
    rest_pace.funding_room(base or klines.REST_BASE, FUNDING_PAGES_AT_T, TABLE.owed, stopped)
    rest_pace.room(base or klines.REST_BASE, len(instrument_ids), account=False, stopped=stopped)
    return start_at(time.time_ns())


def preread_text(found: dict) -> str:
    """preread's summary as one plain sentence."""
    failed = "none failed" if not found["failed"] else (
        f"{found['failed']} failed ({'; '.join(found['errors'])}); the warm-up at T reads what the pre-read lacks")
    return (f"Warm-up pre-read: {found['reads']} reads of history up to {utc(found['cut_ns']):%Y-%m-%d %H:%M:%S} UTC took "
            f"{found['seconds']:g} s, {failed}.")


def forget(setups: int | None) -> None:
    """Drop the reads (engine.warmup_venue.FORGET): at once for None (engine.history.clear), else unless a warm-up was set up
    after the release that queued this: a pool thread can run it late, after a new warm-up primed (#4153: a test's
    queued forget cleared the next test's prime between it and its read at T, and that warm-up never completed)."""
    with warmup_venue.SETUPS_LOCK:
        if setups is not None and setups != warmup_venue.SETUPS[0]:
            return
        PREREAD.clear()
        PRIMED.clear()
        EARLY.clear()
    with TABLE.lock, warmup_venue.SETUPS_LOCK:  # a failed read may hold the table; a setup never waits for that
        if setups is None or setups == warmup_venue.SETUPS[0]:
            TABLE.drop()


warmup_venue.FORGET.append(forget)
history.CLEARS.append(lambda: forget(None))
