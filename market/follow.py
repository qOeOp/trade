"""Unattended upkeep of the market (market.follow): the bars of the configured contracts from the configured month
through the last closed UTC day, Binance's own klines of every prepared interval and of every other interval the market
holds over those bars (market.klines), each named contract's open interest and long/short ratios through the same day (and
those of any contract the market's newest day waits for, from the day after its last, and with the metrics pool those
of the newest month's universe members, from that month's first day) and its complete aggTrades by closed month, each
imported by its existing importer once Binance publishes the archives. What is due is
what the configured range lacks on disk. It adds no import rule; each refusal of an import is sorted into retrying next
round, stopping one kind of data (or one contract's), skipping a month whose archive breaks the aggTrade sequence, or
stopping everything."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time as day_time, timedelta
import json
import multiprocessing
import os
from pathlib import Path
import signal
import tempfile
import threading
import time

from market import archives, files, kline_flow, klines, metrics, schema, series, sources, store, tradeimport, universe
from market.scope import SCOPE_POLL, Scope, ScopeFile, scope_record
from shared import clock
from shared.files import atomic_write
from shared.errors import Refusal


KINDS = ("bars", "klines", "metrics", "trades", "kline_flow")
MONTHLY = ("trades",)  # imported once per closed month: a held month is MONTH_EXISTS
TABLES = {"trades": "agg_trade"}
BARS = "scope"  # the one entry of bars: the whole bar list is imported by one call

# Refusals that a later round can outlive: an archive not out yet, a lock another import holds, the market
# directory unreadable for now, the network, and a checksum file out of step with its archive (a mismatching download
# never reaches the cache).
RETRY = frozenset({"ARCHIVE_NOT_PUBLISHED", "CONCURRENT_IMPORT", "MARKET_UNREACHABLE", "MARKET_EMPTY",
                   "SOURCE_UNREACHABLE", "CHECKSUM_MISMATCH"})
# Refusals about the whole market: everything stops until the service restarts.
WHOLE_MARKET = frozenset({"DATA_TESTS_FAILED"})
# Any other refusal, coded or not (SOURCE_SHAPE, SCALE_LOSS, a full disk, ...), stops its contract's
# kind; for bars that is the kind. MONTH_EXISTS is a concurrent manual import that took the month, except for bars,
# where it is a stored month the sources now contradict.

LAG_DAYS = 3  # still missing this many days after it closed: report it lagging and poll it daily (bars hourly)
GIVE_UP_DAYS = 40  # a month this long closed and not out is not coming (before the listing): passed over, a hole
WAKE = day_time(0, 30)  # the daily round, UTC
HOURLY = timedelta(hours=1)
NAP = 300  # seconds per sleep; the wall clock is read after each, since host sleep pauses the Docker VM
PARENT_POLL = 1  # seconds between a round's looks for the follow process that started it
FLOW_SECONDS = 3600  # of a round's kline_flow backfill: the next round, hourly while any is left, starts with the bars
START_DELAY = 300  # seconds before the first round, so a crash loop never holds the import lock back to back
STALE = timedelta(hours=26)  # a status older than this is a stuck command


@dataclass
class Memory:
    """What rounds carry until the process restarts: stops ("*", (kind, "*") or (kind, contract) to refusal),
    months skipped for a broken aggTrade sequence or never published, months whose cache a sequence gap already
    cleared, metrics days long closed with no archive, and the month whose holes were last tried."""
    stopped: dict = field(default_factory=dict)
    skipped: dict = field(default_factory=dict)
    cleared: set = field(default_factory=set)
    unpublished: set = field(default_factory=set)
    holes_tried: date | None = None
    klines_through: dict = field(default_factory=dict)  # (contract, month) -> the bars' end its klines were imported at
    bar_contracts: dict = field(default_factory=dict)  # a month the bars hold whole -> its contracts' LAST minutes' end
    bars_held: dict = field(default_factory=dict)  # a stored month -> (its first day not held, contracts done there)

    def stop(self, kind: str, symbol: str) -> dict | None:
        return self.stopped.get("*") or self.stopped.get((kind, "*")) or self.stopped.get((kind, symbol))


def default_status() -> Path:
    return Path(tempfile.gettempdir()) / "market-import" / "status.json"


def _refusal(exc: BaseException) -> dict:
    code = getattr(exc, "code", None)
    return {"code": code or type(exc).__name__, "message": str(getattr(exc, "message", None) or exc)}


def sort(kind: str, exc: BaseException) -> str:
    """retry, contract (the contract's kind), kind or all."""
    code = getattr(exc, "code", None)
    if code in WHOLE_MARKET:
        return "all"
    if code in RETRY or (code == "MONTH_EXISTS" and kind != "bars"):
        return "retry"
    return "kind" if kind == "bars" else "contract"


def _month(day: date) -> date:
    return day.replace(day=1)


def _days(month: date, today: date) -> list[date]:
    end = min(clock.next_month(month), today)
    return [month + timedelta(days=n) for n in range((end - month).days)]


# Open interest and long/short ratios: by day

def missing(held: set[date], first: date, today: date, unpublished=()) -> dict[date, list[date]]:
    """The days from `first` before `today` not held and not known to have no archive, by month."""
    found: dict[date, list[date]] = {}
    for count in range((today - first).days):
        day = first + timedelta(days=count)
        if day not in held and day not in unpublished:
            found.setdefault(_month(day), []).append(day)
    return found


def _fetched(cache: Path, symbol: str, days: list[date], today: date, memory: Memory) -> tuple[bool, bool]:
    """Download the published archives of `days` into the cache outside the import lock, so that retries and
    back-off never hold it; import_month then reads them from the cache. (whether any is published, whether one is
    not yet but may still be). A day closed longer ago than sources.SETTLE_DAYS with no archive is not asked for again
    until the process restarts."""
    published = waiting = False
    for day in days:
        if sources.published(cache, sources.metrics_key(symbol, day.isoformat())) is not None:
            published = True
        elif (today - day).days > sources.SETTLE_DAYS:
            memory.unpublished.add((symbol, day))
        else:
            waiting = True
    return published, waiting


def _passed(memory: Memory, symbol: str) -> set[date]:
    return {day for name, day in memory.unpublished if name == symbol}


# Bars: the configured contracts from the configured month through the last closed day

def bar_months(through: dict[date, date], first: date, today: date) -> tuple[date, date]:
    """The month the next bar import is of and the day it would hold through (`through`: each stored month's first day
    not held; `today`: the first unclosed day): `first` on an empty market; the month before the earliest while that is
    after `first`; the first month missing between the stored ones (which an import refuses, MONTH_INVALID: stopping
    the bars says so); else the latest month until it holds its end, then the month after it."""
    if not through:
        month = first
    else:
        earliest, latest = min(through), max(through)
        gaps = [month for month in clock.months(earliest, latest) if month not in through]
        if first < earliest:
            month = (earliest - timedelta(days=1)).replace(day=1)
        elif gaps:
            month = gaps[0]
        else:
            month = clock.next_month(latest) if through[latest] == clock.next_month(latest) else latest
    return month, min(clock.next_month(month), today)


def _bars_ready(cache: Path, symbols: list[str], day: date) -> bool:
    """The daily klines archive of `day` is out (in the cache the import reads) for every contract and every reference
    contract (series.REFERENCE) whose archive of the day before is, so the import never seals a day from REST alone: a
    sealed day is never compared with its archive again. A contract with neither has stopped trading: not waited for."""
    days = [(day - timedelta(days=1)).isoformat(), day.isoformat()]
    for symbol in sorted({*symbols, *series.REFERENCE}):
        found = sources.daily_archives(cache, sources.KIND_OF["LAST"], symbol, days)
        if days[0] in found and days[1] not in found:
            return False
    return True


def _bars(profile: dict, listing: dict, scope: Scope, cache: Path, today: date, log, entry: dict,
          spend=lambda: None) -> None:
    through = listing["bars"]
    while True:
        month, end = bar_months(through, scope.bars_from, today)
        if through.get(month, month) >= end:
            # A month's first day has no closed day to import yet: its members now, which the market day of its eve reads.
            if end == month and through and month not in listing["members"]:
                listing["members"][month] = store.import_month(profile, month, cache, symbols=scope.bar_symbols,
                                                               log=log)["universe_members"]
            return
        members = listing["members"].get(month) or listing["members"].get(max(listing["members"], default=None))
        if end - timedelta(days=1) >= today - timedelta(days=LAG_DAYS) and \
                not _bars_ready(cache, scope.bar_symbols or members or [], end - timedelta(days=1)):
            return
        found = store.import_month(profile, month, cache, symbols=scope.bar_symbols, log=log)
        entry["rows"] += found["rows"] + found["funding_rows"]
        through[month] = date.fromisoformat(found["through"])
        listing["members"][month] = found["universe_members"]
        spend()


def _lacking(profile: dict, listing: dict, scope: Scope, memory: Memory) -> dict[date, list[str]]:
    """{month: the bar list's contracts it holds no bars of} of the stored months from the first configured one, past
    those an addition of the month as held found none of: the months tell nothing of a contract added after them."""
    for month, first_unheld in sorted(listing["bars"].items()) if scope.bar_symbols else ():
        if month >= scope.bars_from and memory.bars_held.get(month, (None,))[0] != first_unheld:
            memory.bars_held[month] = (first_unheld, store.month_contracts(files.open_market(profile, "reader"), month))
    return {month: absent for month in sorted(listing["bars"]) if month >= scope.bars_from and scope.bar_symbols
            and (absent := [name for name in scope.bar_symbols if name not in memory.bars_held[month][1]])}


def _additions(profile: dict, listing: dict, scope: Scope, cache: Path, memory: Memory, today: date, log, entry: dict,
               spend=lambda: None) -> bool:
    """Each contract of the bar list into each stored month holding none of its bars (store.add_contracts), oldest first,
    before the months extend, which compare its days; False while a month's last day waits for archives (_bars_ready)."""
    for month, symbols in _lacking(profile, listing, scope, memory).items():
        if (last := listing["bars"][month] - timedelta(days=1)) >= today - timedelta(days=LAG_DAYS) and \
                not _bars_ready(cache, symbols, last):
            return False
        found = store.add_contracts(profile, month, cache, symbols, log=log)
        entry["rows"] += found["rows"] + found["funding_rows"]
        memory.bars_held[month] = (listing["bars"][month], memory.bars_held[month][1] | set(symbols))
        memory.bar_contracts.pop(month, None)
        listing["members"].update({date.fromisoformat(f"{at}-01"): names for at, names in found["universe_filled"].items()})
        spend()
    return True


# Binance's own klines: every contract month the bars hold, each interval due

# Refusals of one contract's month that its next import would meet again (a source error, a stored kline the sources now
# contradict, no minutes): the refused intervals of that month are skipped until the process restarts, the others go on.
KLINE_SKIP = frozenset({"SOURCE_CONFLICT", "SOURCE_SHAPE", "MONTH_EXISTS", "SCALE_LOSS", "BARS_NOT_HELD", "CHECK_FAILED"})


def kline_intervals(held: dict[date, dict[str, dict[str, int]]]) -> list[str]:
    """The prepared intervals and every other one the market holds anywhere: an interval imported on demand is kept."""
    found = set(klines.PREPARED) | {interval for months in held.values() for own in months.values() for interval in own}
    return klines.check_intervals(sorted(found))


def kline_due(held: dict[str, dict[str, int]], contracts: dict[str, int], intervals: list[str], low: int,
              end_ms: int, through: dict) -> dict[str, list[str]]:
    """{contract: intervals due} of one month starting at `low` whose bars end at `end_ms` (`contracts`: each one's
    end of its last stored minute): an interval whose next kline (its first, or the one after its latest) closes by
    the floor of that end to the interval, unless its klines were imported at this bars' end already (`through`). A
    contract whose minutes stop early (delisted) is not due again for klines its minutes never reach, after a restart
    too."""
    due = {}
    for symbol, after in contracts.items():
        if through.get(symbol) == end_ms:
            continue
        own = held.get(symbol, {})
        wanted = []
        for interval in intervals:
            step = schema.KLINE_INTERVALS[interval]
            if (own[interval] + step if interval in own else low) < after // step * step:
                wanted.append(interval)
        if wanted:
            due[symbol] = wanted
    return due


def _klines(profile: dict, listing: dict, cache: Path, memory: Memory, log, kinds: dict, spend=lambda: None) -> None:
    """Every contract month the bars hold, oldest first, gets its due intervals (kline_due). A refusal of a contract's
    month that would recur (KLINE_SKIP) is met again interval by interval and skips only those it refuses alone (an
    hour's source conflict keeps the day); one a later round outlives leaves it to that round; any other stops them."""
    market = files.open_market(profile, "reader")
    held = {month: klines.held(market, None, month) for month in listing["bars"]}
    intervals = kline_intervals(held)
    kinds.update({interval: {"rows": 0, "left": 0} for interval in intervals if interval not in kinds})
    for month, first_unheld in sorted(listing["bars"].items()):
        whole = first_unheld == clock.next_month(month)
        contracts = memory.bar_contracts.get(month) if whole else None
        if contracts is None:
            contracts = klines.bar_contracts(market, month)
            if whole:
                memory.bar_contracts[month] = contracts
        end_ms = clock.day_ms(first_unheld)
        skipped = {symbol for (kind, symbol), months in memory.skipped.items() if kind == "klines" and month in months}
        through = {symbol: at for (symbol, held_month), at in memory.klines_through.items() if held_month == month}
        due = kline_due(held[month], contracts, intervals, clock.day_ms(month), end_ms, through)
        for symbol, wanted in due.items():
            parts, left = [[interval for interval in wanted if f"{symbol} {interval}" not in skipped]], False
            while parts and (part := parts.pop(0)):  # a single interval is never empty
                try:
                    found = klines.import_month(profile, month, cache, part, [symbol], log=log, flow=False)
                except Exception as exc:
                    if (code := getattr(exc, "code", None)) in KLINE_SKIP:
                        if len(part) > 1 and code != "BARS_NOT_HELD":  # which interval it refuses: each alone
                            parts.extend([interval] for interval in part)
                            continue
                        for interval in part:  # one interval, or every one without minutes (BARS_NOT_HELD)
                            memory.skipped.setdefault(("klines", f"{symbol} {interval}"), []).append(month)
                        log(f"klines {symbol} {' '.join(part)} {month:%Y-%m} skipped: {_refusal(exc)}")
                        continue
                    action = sort("klines", exc)
                    if action == "retry":
                        left = True
                        for interval in part:  # left from the close of its latest kline, else the month's start
                            latest = held[month].get(symbol, {}).get(interval)
                            start = clock.day_ms(month) if latest is None else latest + schema.KLINE_INTERVALS[interval]
                            missing = clock.ms_day(start).isoformat()
                            kinds[interval]["left"] += 1
                            kinds[interval]["missing_from"] = min(kinds[interval].get("missing_from") or missing, missing)
                        continue
                    memory.stopped["*" if action == "all" else ("klines", "*")] = _refusal(exc)
                    return
                for interval, reading in found["per_symbol"][symbol]["intervals"].items():
                    kinds[interval]["rows"] += reading["rows"]
            if not left:
                memory.klines_through[(symbol, month)] = end_ms
        if due:
            spend()  # once a month: it lists the market and scans the cache


def _kline_flow(profile: dict, listing: dict, cache: Path, memory: Memory, log, entry: dict, spend=lambda: None) -> None:
    """The kline_flow rows the stored klines lack (kline_flow.due), newest month first, for FLOW_SECONDS a round: nothing
    else waits longer for a whole market's. An interval with a kline no source gives them for is not asked for again in
    that month until the service restarts, but in the newest month, whose later klines still come."""
    until = time.monotonic() + FLOW_SECONDS
    market = files.open_market(profile, "reader")
    entry["left"], newest = 0, max(listing["bars"], default=None)
    for month in sorted(listing["bars"], reverse=True):
        read = False
        for symbol, intervals in kline_flow.due(market, month).items():
            wanted = [name for name in intervals if month not in memory.skipped.get(("kline_flow", f"{symbol} {name}"), ())]
            if not wanted:
                continue
            if time.monotonic() >= until:
                entry["left"] += 1
                continue
            try:
                found = kline_flow.import_contract(profile, month, cache, symbol, wanted, log)
            except Exception as exc:
                if (action := sort("kline_flow", exc)) == "retry":
                    entry["left"] += 1
                    continue
                memory.stopped["*" if action == "all" else ("kline_flow", "*")] = _refusal(exc)
                return
            read = True
            entry["rows"] += found["rows"]
            entry["quote_outside"] = entry.get("quote_outside", 0) + found["quote_outside"]
            for name in found["refused"] if month != newest else ():
                memory.skipped.setdefault(("kline_flow", f"{symbol} {name}"), []).append(month)
        if read:
            spend()


# Quotes and complete aggTrades: by closed month

def following(held: set[date], first: date, skipped=()) -> date:
    """The next month to import of a contract holding the months `held`: the month after the latest, or `first`, past
    the `skipped` months."""
    month = clock.next_month(max(held)) if held else first
    while month in skipped:
        month = clock.next_month(month)
    return month


def _after(month: date, skipped=()) -> date:
    """The month after `month` past the `skipped` ones."""
    return following({month}, month, skipped)


def holes(held: set[date], first: date) -> list[date]:
    """The months from `first` to the latest held one that are not held."""
    return [month for month in clock.months(first, max(held)) if month not in held] if held else []


def _keys(symbol: str, month: date, eve: bool = True) -> list[str]:
    """The daily archives an import of `month` reads: the eve (the carried state), with `eve`, and every day."""
    days = ([month - timedelta(days=1)] if eve else []) + _days(month, clock.next_month(month))
    return [sources.aggtrades_key(symbol, day.isoformat()) for day in days]


def _published(cache: Path, symbol: str, month: date, earlier: bool) -> bool:
    """Download a month's aggTrades archives into the cache, streamed and outside the import lock, with the eve's when
    the contract holds an `earlier` month (the import requires it then, aggtrades.month_rows). Whether all are out."""
    return all(sources.published(cache, key) is not None for key in _keys(symbol, month, earlier))


def _overtaken(cache: Path, symbol: str, month: date, today: date, earlier: bool) -> bool:
    """Whether a month whose archives are not all out stops being waited for: it closed GIVE_UP_DAYS ago, or the whole
    of the closed month after it is out. A day published later still comes in as a hole."""
    after = clock.next_month(month)
    return (today - after).days >= GIVE_UP_DAYS or (clock.next_month(after) <= today
                                                    and _published(cache, symbol, after, earlier))


def _clear(cache: Path, symbol: str, month: date) -> None:
    for key in _keys(symbol, month):
        sources.forget(cache, key)


def _republished(cache: Path, symbol: str, month: date, earlier: bool) -> bool:
    """Whether a hole month is worth importing again: one of its archives was never cached here, or Binance has
    published another checksum for one of them since (the stale copy is dropped). One small request a day."""
    changed = False
    for key in _keys(symbol, month, earlier):
        # Every key is asked: an archive not cached must not leave a later one's republished copy stale.
        changed = sources.republished(cache, key) is not False or changed
    return changed


def _sound(cache: Path, symbol: str, month: date, earlier: bool) -> bool:
    """A cached month read through outside the import lock as the import reads it (tradeimport.filled_month, a break
    filled from the raw trades archive when it can be): False at a broken aggTrade sequence no fill mends or any
    other refusal of an archive's content, so a hole whose gap is still there never takes the lock to write the days
    before the gap and roll them back."""
    def drain(rows) -> None:
        for _ in rows:
            pass
    try:
        tradeimport.filled_month(cache, symbol, clock.day_ms(month), clock.day_ms(clock.next_month(month)), earlier,
                               drain)
    except Refusal:
        return False
    return True


def _import(kind: str, profile: dict, month: date, cache: Path, symbols: list[str], log) -> list[dict]:
    """One month of `symbols` by the kind's importer: [{symbol, rows}]."""
    found = tradeimport.import_month(profile, month, cache, symbols, log)
    return [{"symbol": symbol, "rows": item["rows"]} for symbol, item in found["per_symbol"].items()]


def _held(profile: dict, kind: str, symbols: list[str]) -> dict[str, set[date]]:
    """{symbol: the months it holds a file of}."""
    market = files.open_market(profile, "reader")
    found: dict[str, set[date]] = {symbol: set() for symbol in symbols}
    for entry in files.entries(market, TABLES[kind], symbols):
        found[str(entry.symbol)].add(clock.ms_day(entry.start_ms))
    return found


def _monthly(kind: str, profile: dict, first: date, symbols: list[str], cache: Path, memory: Memory,
             today: date, log, entries: dict, spend=lambda: None) -> None:
    """Import every closed month after each contract's latest (from `first` when it holds none), oldest first.
    aggTrades go one call per month for the contracts due then (each contract its own file, written at once), one
    contract a call after a refused group, once the month's archives are out; a month long closed and not out, or one
    whose next month is wholly out, is passed over."""
    held = _held(profile, kind, symbols)
    pending: dict[str, date] = {symbol: following(held[symbol], first, memory.skipped.get((kind, symbol), ()))
                                for symbol in symbols if not memory.stop(kind, symbol)}

    def past(symbol: str, month: date) -> None:
        """The contract holds the month or passes it over: its next is the month after, past the skipped ones."""
        pending[symbol] = _after(month, memory.skipped.get((kind, symbol), ()))

    while pending:
        month = min(pending.values())
        if clock.next_month(month) > today:
            return
        ready = []
        for symbol in [symbol for symbol, value in pending.items() if value == month]:
            try:
                earlier = any(held_month < month for held_month in held[symbol])
                out = _published(cache, symbol, month, earlier)
                passed = not out and _overtaken(cache, symbol, month, today, earlier)
            except Exception as exc:  # every failure of a round is reported, never raised
                _contract_failed(kind, symbol, exc, memory, entries[symbol])
                out = passed = False
            if out:
                ready.append(symbol)
            elif passed:
                memory.skipped.setdefault((kind, symbol), []).append(month)
                past(symbol, month)
            else:
                del pending[symbol]  # waits for the archives or the month's aggTrades, or retries next round
        groups = [ready] if ready else []
        while groups:
            group = groups.pop(0)
            try:
                for item in _import(kind, profile, month, cache, group, log):
                    entries[item["symbol"]]["rows"] += item["rows"]
                    held[item["symbol"]].add(month)
                    past(item["symbol"], month)
                spend()
            except Exception as exc:
                if len(group) > 1:
                    # Contracts written before the refusal keep their files: read which, then one call each.
                    found = _held(profile, kind, group)
                    for symbol in group:
                        if month in found[symbol]:
                            held[symbol].add(month)
                            past(symbol, month)
                        else:
                            groups.append([symbol])
                    continue
                symbol = group[0]
                action = _gap(kind, symbol, month, exc, cache, memory)
                if action == "again":
                    groups.append(group)
                    continue
                if action == "skip":
                    past(symbol, month)
                    continue
                del pending[symbol]
                _contract_failed(kind, symbol, exc, memory, entries[symbol])
                if "*" in memory.stopped or (kind, "*") in memory.stopped:
                    return


def _gap(kind: str, symbol: str, month: date, exc: BaseException, cache: Path, memory: Memory) -> str | None:
    """A broken aggTrade sequence in `month` the raw trades archive does not fill (tradeimport.filled_month): download
    the month again once ("again"), then skip it ("skip").
    A gap on the eve (the month before's last day) is not this month's and is left to a person (None)."""
    if getattr(exc, "code", None) != "SEQUENCE_GAP":
        return None
    missing_ = getattr(exc, "missing", ()) or ("",)
    try:
        day = date.fromisoformat(missing_[0].split()[-1])
    except (ValueError, IndexError):
        return None
    if day < month:
        return None
    if (kind, symbol, month) not in memory.cleared:
        memory.cleared.add((kind, symbol, month))
        _clear(cache, symbol, month)
        return "again"
    memory.skipped.setdefault((kind, symbol), []).append(month)
    return "skip"


def _holes(kind: str, profile: dict, first: date, symbols: list[str], cache: Path, memory: Memory,
           log, entries: dict) -> None:
    """Once a month: each hole month whose archives are new here or were republished, imported once. A refusal leaves the hole as it is until next month's try; one
    about the whole market stops everything."""
    held = _held(profile, kind, symbols)
    for symbol in symbols:
        if memory.stop(kind, symbol):
            continue
        for month in holes(held[symbol], first):
            try:
                earlier = any(held_month < month for held_month in held[symbol])
                if not (_republished(cache, symbol, month, earlier) and _published(cache, symbol, month, earlier)
                        and _sound(cache, symbol, month, earlier)):
                    continue
                for item in _import(kind, profile, month, cache, [symbol], log):
                    entries[symbol]["rows"] += item["rows"]
                    entries[symbol].setdefault("filled", []).append(f"{month:%Y-%m}")
            except Exception as exc:
                if sort(kind, exc) == "all":
                    memory.stopped["*"] = _refusal(exc)
                    return


def _stop(kind: str, symbol: str, exc: BaseException, memory: Memory) -> bool:
    """Record the stop a refusal calls for; False when it is retried next round."""
    action = sort(kind, exc)
    if action == "retry":
        return False
    memory.stopped[{"all": "*", "kind": (kind, "*"), "contract": (kind, symbol)}[action]] = _refusal(exc)
    return True


# A round

def _listings(profile: dict, scope: Scope) -> dict:
    """What the market directory holds: bars {month: first day not held}, members {month: symbols}, metrics {symbol:
    days} of the scope's contracts and of the others a round keeps (metrics_from {symbol: first day due}): each
    contract whose metrics the newest day waits for (files.followed_metrics) from the day after its last and, with the
    metrics pool, each other member of the newest month from that month's first day (a member is kept from the month
    it is found in, never backfilled); trades {symbol: months}; klines (klines.held_months)."""
    symbols = scope.symbols
    market = files.open_market(profile, "reader")
    members: dict[date, list[str]] = {}
    for month, symbol in universe.months_of(market, None):
        members.setdefault(month, []).append(symbol)
    newest = max(members, default=None)
    pool = {symbol: newest for symbol in members[newest]} if scope.metrics_pool and newest is not None else {}
    others = {**pool, **{symbol: last + timedelta(days=1)
                         for symbol, last in files.followed_metrics(market).items()}}
    others = {symbol: first for symbol, first in sorted(others.items()) if symbol not in symbols}
    return {"bars": files.bar_months_through(market), "members": members, "klines": klines.held_months(market),
            "metrics": {symbol: metrics.held_days(market, symbol) for symbol in [*symbols, *others]},
            "metrics_from": others, **{kind: _held(profile, kind, symbols) for kind in MONTHLY}}


def _metrics_from(listing: dict, scope: Scope) -> dict[str, date]:
    """{contract: first day due} of the metrics a round keeps."""
    return {**{symbol: scope.metrics_from for symbol in scope.symbols}, **listing.get("metrics_from", {})}


def _states(listing: dict | None, scope: Scope, memory: Memory, now: datetime, kinds: dict) -> None:
    today = now.astimezone(UTC).date()
    lag = today - timedelta(days=LAG_DAYS)
    for kind, entries in kinds.items():
        for symbol, entry in entries.items():
            if (refusal := memory.stop(kind, symbol)) is not None:
                entry["state"], entry["refusal"] = "stopped", refusal
            elif listing is None:
                entry["state"] = "unknown"
            elif kind == "kline_flow":
                entry["state"] = "waiting" if entry.get("left") or entry.get("retry") else "caught_up"
            elif kind == "klines":
                behind = entry.get("missing_from")
                entry["state"] = ("lagging" if behind and date.fromisoformat(behind) < lag else
                                  "waiting" if entry.get("left") or entry.get("retry") else "caught_up")
            elif kind == "bars":
                month, end = bar_months(listing["bars"], scope.bars_from, today)
                first = listing["bars"].get(month, month)
                lacking = listing.get("lacking", {})  # contracts of the bar list the months lack hold them back too
                behind = min([first, *(listing["bars"][at] for at in lacking)])
                entry["through"], entry["contracts_missing"] = first.isoformat(), {f"{at:%Y-%m}": lacking[at] for at in lacking}
                entry["state"] = "caught_up" if first >= end and not lacking else "lagging" if behind < lag else "waiting"
            elif kind == "metrics":
                first = _metrics_from(listing, scope).get(symbol, scope.metrics_from)
                left = missing(listing["metrics"].get(symbol, set()), first, today, _passed(memory, symbol))
                flat = [day for days in left.values() for day in days]
                entry["missing_from"], entry["missing_days"] = (flat[0].isoformat() if flat else None), len(flat)
                entry["unpublished"] = sorted(day.isoformat() for day in _passed(memory, symbol))
                entry["state"] = ("caught_up" if not flat else "lagging" if flat[0] < lag else "waiting")
            else:
                due = following(listing[kind][symbol], scope.trades_from, memory.skipped.get((kind, symbol), ()))
                entry["next_month"] = f"{due:%Y-%m}"
                closed = clock.next_month(due)
                entry["state"] = ("caught_up" if closed > today else "lagging" if closed < lag else "waiting")


def _contract_failed(kind: str, key: str, exc: BaseException, memory: Memory, entry: dict) -> None:
    """A refusal of one contract's kind (of the bar list for bars): the stop it calls for, else retried next round."""
    if not _stop(kind, key, exc, memory):
        entry["retry"] = _refusal(exc)


def _kind_failed(kind: str, exc: BaseException, memory: Memory, entries) -> None:
    """A listing or download failure between a kind's imports: all stops if it is about the whole market; next round."""
    if sort(kind, exc) == "all":
        memory.stopped["*"] = _refusal(exc)
    for entry in entries:
        entry.setdefault("retry", _refusal(exc))


def _round_bars(profile, listing, scope, cache, memory, today, log, kinds, spend) -> None:
    if not memory.stop("bars", BARS):
        try:
            if _additions(profile, listing, scope, cache, memory, today, log, kinds["bars"][BARS], spend):
                _bars(profile, listing, scope, cache, today, log, kinds["bars"][BARS], spend)
        except Exception as exc:
            _contract_failed("bars", BARS, exc, memory, kinds["bars"][BARS])


def _round_klines(profile, listing, scope, cache, memory, today, log, kinds, spend) -> None:
    if not memory.stop("klines", "*"):
        try:
            _klines(profile, listing, cache, memory, log, kinds["klines"], spend)
        except Exception as exc:
            _kind_failed("klines", exc, memory, [kinds["klines"]["*"]])


def _round_kline_flow(profile, listing, scope, cache, memory, today, log, kinds, spend) -> None:
    if not memory.stop("kline_flow", "*"):
        try:
            _kline_flow(profile, listing, cache, memory, log, kinds["kline_flow"]["*"], spend)
        except Exception as exc:
            _kind_failed("kline_flow", exc, memory, [kinds["kline_flow"]["*"]])


def _round_metrics(profile, listing, scope, cache, memory, today, log, kinds, spend) -> None:
    for symbol, first in _metrics_from(listing, scope).items():
        if "*" in memory.stopped:
            return
        entry = kinds["metrics"].setdefault(symbol, {"rows": 0})
        if memory.stop("metrics", symbol):
            continue
        for month, days in missing(listing["metrics"][symbol], first, today, _passed(memory, symbol)).items():
            try:  # a refusal, or a day whose archive may still come, leaves the later months to the next round
                published, waiting = _fetched(cache, symbol, days, today, memory)
                if published:
                    entry["rows"] += metrics.import_month(profile, month, cache, [symbol], log=log, first=first)["rows"]
            except Exception as exc:
                _contract_failed("metrics", symbol, exc, memory, entry)
                break
            if waiting:
                break


def _round_trades(profile, listing, scope, cache, memory, today, log, kinds, spend) -> None:
    holes_due = memory.holes_tried != _month(today)
    for step, kind in [(_monthly, kind) for kind in MONTHLY] + [(_holes, kind) for kind in MONTHLY if holes_due]:
        if "*" in memory.stopped:
            return
        try:
            if step is _monthly:
                _monthly(kind, profile, scope.trades_from, scope.symbols, cache, memory, today, log, kinds[kind], spend)
            else:
                _holes(kind, profile, scope.trades_from, scope.symbols, cache, memory, log, kinds[kind])
        except Exception as exc:
            _kind_failed(kind, exc, memory, kinds[kind].values())
    if "*" not in memory.stopped and holes_due:
        memory.holes_tried = _month(today)


def run_round(profile: dict, scope: Scope, cache: Path, memory: Memory, now: datetime, log, running=None) -> dict:
    """One round: bars, then Binance's own klines over them, then each contract's metrics, then each contract's aggTrades (a
    refusal of one never keeps another from importing), the holes once a month, what kline_flow lacks, and the status. `running`: (the status
    file, follow()'s running status), which first takes each kind's opening state but klines' and kline_flow's (of their own pass)."""
    today = now.astimezone(UTC).date()
    symbols = scope.symbols
    kinds: dict[str, dict] = {kind: {key: {"rows": 0} for key in ([BARS] if kind == "bars" else
                                                                  ["*"] if kind in ("klines", "kline_flow") else symbols)}
                              for kind in KINDS}
    status: dict = {"at": now.isoformat(), "last_closed_day": (today - timedelta(days=1)).isoformat(),
                    "kinds": kinds, "round_refusal": None}
    listing: dict | None = None

    def spend() -> None:
        """Drop the archives the market now holds (evict) after each import, so a round catching up many months never
        holds them all."""
        try:
            if freed := archives.evict(cache, _listings(profile, scope)):
                log(f"archive cache: dropped {freed} bytes the market holds")
        except Exception as exc:  # the cache is a working copy: a failure to drop it never fails the round
            log(f"archive cache: {exc}")

    try:
        listing = _listings(profile, scope)
    except Exception as exc:  # every failure of a round is reported, never raised
        status["round_refusal"] = _refusal(exc)
        if sort("bars", exc) == "all":
            memory.stopped["*"] = status["round_refusal"]
    if listing is not None and running:  # #5887; the metrics also of the contracts the round keeps (_round_metrics)
        start = {kind: {key: {"rows": 0} for key in ([*entries, *_metrics_from(listing, scope)] if kind == "metrics"
                                                     else entries)} for kind, entries in kinds.items() if kind not in ("klines", "kline_flow")}
        try:
            _states({**listing, "lacking": _lacking(profile, listing, scope, memory)}, scope, memory, now, start)
            write_status(running[0], {**running[1], "kinds": {**running[1].get("kinds", {}), **start}})
        except Exception as exc:  # a view: never fails the round
            log(f"running status: {exc}")
    for step in (_round_bars, _round_klines, _round_metrics, _round_trades, _round_kline_flow) if listing is not None else ():
        if "*" in memory.stopped:
            break
        step(profile, listing, scope, cache, memory, today, log, kinds, spend)
    try:
        listing = _listings(profile, scope)
        listing["lacking"] = _lacking(profile, listing, scope, memory)
    except Exception as exc:
        status["round_refusal"] = status["round_refusal"] or _refusal(exc)
        listing = None
    if listing is not None:
        spend()
    _states(listing, scope, memory, now, kinds)
    for kind in MONTHLY:
        for symbol, entry in kinds[kind].items():
            entry["skipped"] = [f"{month:%Y-%m}" for month in memory.skipped.get((kind, symbol), ())]
    for own in ("klines", "kline_flow"):
        kinds[own]["*"]["skipped"] = sorted(f"{symbol} {month:%Y-%m}" for (kind, symbol), months in memory.skipped.items()
                                            if kind == own for month in months)
    # The bar import waits for the newest closed day's archives however far behind it is (_bars_ready), and Binance
    # publishes them hours after the metrics: bars behind keep the rounds hourly, else they never import.
    hourly = listing is None or kinds["bars"][BARS]["state"] == "lagging" or any(
        entry["state"] == "waiting" for entries in kinds.values() for entry in entries.values())
    status["next_round"] = (now + HOURLY if hourly else
                            datetime.combine(today + timedelta(days=1), WAKE, tzinfo=UTC)).isoformat()
    return status


def round_apart(profile: dict, scope: Scope, cache: Path, memory: Memory, now: datetime, log,
                running=None) -> tuple[dict, Memory]:
    """run_round in a process of its own that exits with the round, so what the round held (Arrow buffers, the heap its
    imports grew, its worker pools) goes back to the host instead of staying with the loop that sleeps until the next
    round: measured on the release host, 494 MiB resident sixteen hours after a 680-contract bar round, against 113 MiB
    after the imports alone. The round's Memory comes back with its status. A killed round (over the container's
    memory cap) raises BrokenProcessPool here, which ends follow() as the kill did when rounds ran in its process.
    spawn, as market.export: Linux's default forkserver would stay with the loop. The round's process group, its import
    workers' too, ends once this process is gone (_apart) or is interrupted here: no round outlives its follow (#5895)."""
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn"), initializer=_apart,
                             initargs=(os.getpid(),)) as pool:
        group = pool.submit(os.getpgrp).result()
        try:
            return pool.submit(_round, profile, scope, cache, memory, now, log, running).result()
        except BaseException:
            if group != os.getpgrp():  # never this process's own group
                with suppress(ProcessLookupError):
                    os.killpg(group, signal.SIGTERM)
            raise


def _apart(parent: int) -> None:
    """In the round's process: lead a process group, and end it once `parent` is no longer this process's parent."""
    os.setpgrp()
    def watch() -> None:
        while os.getppid() == parent:
            time.sleep(PARENT_POLL)
        os.killpg(0, signal.SIGTERM)
    threading.Thread(target=watch, daemon=True).start()


def _round(profile: dict, scope: Scope, cache: Path, memory: Memory, now: datetime, log, running=None) -> tuple[dict, Memory]:
    return run_round(profile, scope, cache, memory, now, log, running), memory


def write_status(path: Path, status: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, (json.dumps(status, separators=(",", ":"), ensure_ascii=False) + "\n").encode())


def _left(path: Path, now: datetime) -> dict:
    """What a restart keeps of the status the last process wrote: when its last round finished (at) and, when that
    process died inside a round and wrote the file less than STALE ago, when that round began (running_since). A
    crash loop thus keeps one running_since until market.health.check() calls it stuck, while a service back from a longer outage
    starts its round afresh. The kinds are not kept: a restart lifts every stop and the next round finds them again."""
    try:
        last = json.loads(path.read_text(encoding="utf-8"))
        written = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except (OSError, ValueError):
        return {}
    if not isinstance(last, dict) or not isinstance(last.get("at"), str):
        return {}
    running = last.get("running_since")
    return {"at": last["at"], **({"running_since": running} if isinstance(running, str) and now - written < STALE
                                 else {})}


def follow(profile: dict, scope: Scope | None, cache: Path, status_path: Path, *, scope_file: Path | None = None,
           log=print, report=print, clock=lambda: datetime.now(UTC), sleep=time.sleep, rounds: int | None = None) -> dict:
    """market.follow: after START_DELAY seconds, run rounds for ever (or `rounds` of them), each reported as one
    JSON line and written to `status_path`, sleeping in short naps until the round's next_round. Each round first
    marks the last status running (running_since), which the IDE shows, and runs in a process of its own
    (round_apart). Stops last until the process restarts. A restart keeps what _left() keeps of the last process's
    status, so a crash loop ages into market.health.check()'s stuck round instead of reading as a fresh first round for ever.

    A `scope_file` (ScopeFile) replaces `scope`, read every SCOPE_POLL seconds between rounds: a change starts a round
    at once. Without a range it waits, its status saying so (waiting_for: scope) and kept fresh: healthy, not stuck."""
    file = ScopeFile(scope_file, scope)
    memory = Memory()
    done = 0
    started = clock()
    status = _left(status_path, started)
    until = started + timedelta(seconds=START_DELAY)
    waited, nap = None, NAP if scope_file is None else SCOPE_POLL  # when the waiting status was last written
    while rounds is None or done < rounds:
        while (now := clock()) < until or file.scope is None:
            if file.changed():
                memory, until = Memory(), max(now, started + timedelta(seconds=START_DELAY))
                continue  # the round's `at` is read after the file, so a writer's watch finds it (mcp_service.market)
            if file.scope is None and (waited is None or now - waited >= timedelta(seconds=NAP)):
                waited, status = now, {"at": now.isoformat(), "kinds": {}, "waiting_for": "scope", **file.noted()}
                write_status(status_path, status)
            sleep(nap if file.scope is None else min(nap, (until - now).total_seconds()))
        if file.changed():  # written during the last round: this round takes it, its `at` read after the file
            memory, now = Memory(), clock()
        kept = {key: value for key, value in status.items() if key not in ("waiting_for", "scope_refusal")}
        write_status(status_path, running := {**kept, **file.noted(), "at": status.get("at", now.isoformat()),
                                              "running_since": status.get("running_since", now.isoformat())})
        status, memory = round_apart(profile, file.scope, cache, memory, now, log, (status_path, running))
        status = {**status, "scope": scope_record(file.scope), **file.noted()}
        write_status(status_path, status)
        report(json.dumps(status, separators=(",", ":"), ensure_ascii=False))
        done += 1
        until = datetime.fromisoformat(status["next_round"])
    return status
