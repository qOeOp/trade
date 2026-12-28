"""Unattended upkeep of the market (market.follow): the bars of the configured contracts from the configured month
through the last closed UTC day, Binance's own klines of every prepared interval and of every other interval the market
holds over those bars (market.klines), each named contract's open interest and long/short ratios through the same day (and
those of any contract the market's newest day waits for, from the day after its last, and with the metrics pool those
of the newest month's contracts due, members or not yet (metrics.due), and last those each earlier month's lack from the
pool's first day), the premium index and the index price of every contract month the klines hold (market.index_klines) and each named contract's
complete aggTrades by closed month, each imported once Binance publishes the archives. What is due is
what the configured range lacks on disk. It adds no import rule; each refusal of an import is sorted into retrying next
round, stopping one kind of data (or one contract's), skipping a month whose archive breaks the aggTrade sequence, or
stopping everything."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time as day_time, timedelta
import functools
import json
import multiprocessing
import os
from pathlib import Path
import signal
import tempfile
import threading
import time

from market import archives, files, index_klines, kline_flow, klines, metrics, schema, series, sources, store, tradeimport, universe
from market.scope import SCOPE_POLL, Scope, ScopeFile, scope_record, stamp
from shared import clock
from shared.errors import Refusal
from shared.files import atomic_write


KINDS = ("bars", "klines", "metrics", "trades", "kline_flow", "metrics_history", *index_klines.SERIES)
WHOLE = ("klines", "kline_flow", "metrics_history", *index_klines.SERIES)  # one entry, "*", for the whole kind (klines: beside each interval's)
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

LAG_DAYS = 3  # still missing this many days after it closed: report it lagging and poll it daily (bars and index series hourly)
GIVE_UP_DAYS = 40  # a month this long closed and not out is not coming (before the listing): passed over, a hole
WAKE = day_time(0, 30)  # the daily round, UTC
HOURLY = timedelta(hours=1)
NAP = 300  # seconds per sleep; the wall clock is read after each, since host sleep pauses the Docker VM
PARENT_POLL = 1  # seconds between a round's looks for the follow process that started it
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
    absent: set = field(default_factory=set)  # (table, contract, day) no source gives (market.index_klines)
    holes_tried: date | None = None
    klines_through: dict = field(default_factory=dict)  # (contract, month) -> the bars' end its klines were imported at
    bar_contracts: dict = field(default_factory=dict)  # a month the bars hold whole -> its contracts' LAST minutes' end
    bars_held: dict = field(default_factory=dict)  # a stored month -> (its first day not held, contracts done there)

    scope_read: tuple = (None, None)  # the scope file and the stamp it had when the round's range was read

    def superseded(self) -> bool:
        return stamp(self.scope_read[0]) != self.scope_read[1]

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


def _klines(profile: dict, listing: dict, cache: Path, memory: Memory, log, kinds: dict, spend=lambda: None) -> None:
    """Every contract month the bars hold, oldest first, gets its due intervals (klines.due). A refusal of a contract's
    month that would recur (KLINE_SKIP) is met again interval by interval and skips only those it refuses alone (an
    hour's source conflict keeps the day); one a later round outlives leaves it to that round; any other stops them."""
    market = files.open_market(profile, "reader")
    held = {month: klines.held(market, None, month) for month in listing["bars"]}
    intervals = klines.wanted_intervals(held)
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
        due = klines.due(held[month], contracts, intervals, clock.day_ms(month), end_ms, through)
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


# Complete aggTrades: by closed month

def following(held: set[date], first: date, skipped=()) -> date:
    """The next month to import of a contract holding the months `held`: the month after the latest, or `first`, past
    the `skipped` months."""
    month = clock.next_month(max(held)) if held else first
    while month in skipped:
        month = clock.next_month(month)
    return month


def holes(held: set[date], first: date) -> list[date]:
    """The months from `first` to the latest held one that are not held."""
    return [month for month in clock.months(first, max(held)) if month not in held] if held else []


def _keys(symbol: str, month: date, eve: bool = True) -> list[str]:
    """The daily archives an import of `month` reads: the eve (the carried state), with `eve`, and every day."""
    days = ([month - timedelta(days=1)] if eve else []) + _days(month, clock.next_month(month))
    return [sources.aggtrades_key(symbol, day.isoformat()) for day in days]


def _published(profile: dict, cache: Path, symbol: str, month: date, earlier: bool) -> bool:
    """Download a month's aggTrades archives into the cache, streamed and outside the import lock, with the eve's when
    the contract holds an `earlier` month (the import requires it then, aggtrades.month_rows). Whether all are out but
    those of days before its listing or after its delisting (tradeimport.untraded)."""
    untraded = None
    for key in _keys(symbol, month, earlier):
        if sources.published(cache, key) is None:
            if untraded is None:  # reads the month's bars: only for a contract that lacks one
                untraded = tradeimport.untraded(files.open_market(profile, "reader"), symbol, month)
            if sources.period(key) not in untraded:
                return False
    return True


def _overtaken(profile: dict, cache: Path, symbol: str, month: date, today: date, earlier: bool) -> bool:
    """Whether a month whose archives are not all out stops being waited for: it closed GIVE_UP_DAYS ago, or the whole
    of the closed month after it is out. A day published later still comes in as a hole."""
    after = clock.next_month(month)
    return (today - after).days >= GIVE_UP_DAYS or (clock.next_month(after) <= today
                                                    and _published(profile, cache, symbol, after, earlier))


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


def _held(profile: dict, symbols: list[str]) -> dict[str, set[date]]:
    """{symbol: the months it holds a file of}."""
    market = files.open_market(profile, "reader")
    found: dict[str, set[date]] = {symbol: set() for symbol in symbols}
    for entry in files.entries(market, "agg_trade", symbols):
        found[str(entry.symbol)].add(clock.ms_day(entry.start_ms))
    return found


def _monthly(profile: dict, first: date, symbols: list[str], cache: Path, memory: Memory,
             today: date, log, entries: dict, spend=lambda: None) -> None:
    """Import every closed month after each contract's latest (from `first` when it holds none), oldest first.
    One call a month for the contracts due then (each contract its own file, written at once), one contract a call
    after a refused group, once the month's archives are out; a month long closed and not out, or one
    whose next month is wholly out, is passed over."""
    held = _held(profile, symbols)
    pending: dict[str, date] = {symbol: following(held[symbol], first, memory.skipped.get(("trades", symbol), ()))
                                for symbol in symbols if not memory.stop("trades", symbol)}

    def past(symbol: str, month: date) -> None:
        """The contract holds the month or passes it over: its next is the month after, past the skipped ones."""
        pending[symbol] = following({month}, month, memory.skipped.get(("trades", symbol), ()))

    while pending:
        month = min(pending.values())
        if clock.next_month(month) > today:
            return
        ready = []
        for symbol in [symbol for symbol, value in pending.items() if value == month]:
            try:
                earlier = any(held_month < month for held_month in held[symbol])
                out = _published(profile, cache, symbol, month, earlier)
                passed = not out and _overtaken(profile, cache, symbol, month, today, earlier)
            except Exception as exc:  # every failure of a round is reported, never raised
                _contract_failed("trades", symbol, exc, memory, entries[symbol])
                out = passed = False
            if out:
                ready.append(symbol)
            elif passed:
                memory.skipped.setdefault(("trades", symbol), []).append(month)
                past(symbol, month)
            else:
                del pending[symbol]  # waits for the archives or the month's aggTrades, or retries next round
        groups = [ready] if ready else []
        while groups:
            group = groups.pop(0)
            try:
                for symbol, item in tradeimport.import_month(profile, month, cache, group, log)["per_symbol"].items():
                    entries[symbol]["rows"] += item["rows"]
                    held[symbol].add(month)
                    past(symbol, month)
                spend()
            except Exception as exc:
                if len(group) > 1:
                    # Contracts written before the refusal keep their files: read which, then one call each.
                    found = _held(profile, group)
                    for symbol in group:
                        if month in found[symbol]:
                            held[symbol].add(month)
                            past(symbol, month)
                        else:
                            groups.append([symbol])
                    continue
                symbol = group[0]
                action = _gap(symbol, month, exc, cache, memory)
                if action == "again":
                    groups.append(group)
                    continue
                if action == "skip":
                    past(symbol, month)
                    continue
                del pending[symbol]
                _contract_failed("trades", symbol, exc, memory, entries[symbol])
                if "*" in memory.stopped:
                    return


def _gap(symbol: str, month: date, exc: BaseException, cache: Path, memory: Memory) -> str | None:
    """A broken aggTrade sequence in `month` the raw trades archive does not fill (tradeimport.filled_month): download
    the month again once ("again"), then skip it ("skip").
    A gap on the eve (the month before's last day) is not this month's and is left to a person (None)."""
    if not isinstance(exc, Refusal) or exc.code != "SEQUENCE_GAP" or (tradeimport.refused_day(exc) or "") < month.isoformat():
        return None
    if (symbol, month) not in memory.cleared:
        memory.cleared.add((symbol, month))
        _clear(cache, symbol, month)
        return "again"
    memory.skipped.setdefault(("trades", symbol), []).append(month)
    return "skip"


def _holes(profile: dict, first: date, symbols: list[str], cache: Path, memory: Memory, log, entries: dict) -> None:
    """Once a month: each hole month whose archives are new here or were republished, imported once. A refusal leaves the
    hole as it is until next month's try; one about the whole market stops everything."""
    held = _held(profile, symbols)
    for symbol in symbols:
        if memory.stop("trades", symbol):
            continue
        for month in holes(held[symbol], first):
            try:
                earlier = any(held_month < month for held_month in held[symbol])
                if not (_republished(cache, symbol, month, earlier) and _published(profile, cache, symbol, month, earlier)
                        and tradeimport.sound(profile, cache, symbol, month, earlier)):
                    continue
                entries[symbol]["rows"] += tradeimport.import_month(profile, month, cache, [symbol], log)["rows"]
                entries[symbol].setdefault("filled", []).append(f"{month:%Y-%m}")
            except Exception as exc:
                if sort("trades", exc) == "all":
                    memory.stopped["*"] = _refusal(exc)
                    return


# A round

def _listings(profile: dict, scope: Scope) -> dict:
    """What the market directory holds: bars {month: first day not held}, members {month: symbols}, metrics {symbol:
    days} of the scope's contracts and (the latest months') of the others a round keeps (metrics_from {symbol: first day due}): each
    contract whose metrics the newest day waits for (files.followed_metrics) from the day after its last and, with the
    metrics pool, each other contract due in the newest month (metrics.due; earlier months: _round_metrics_history);
    trades {symbol: months}; klines (klines.held_months)."""
    symbols = scope.symbols
    market = files.open_market(profile, "reader")
    members: dict[date, list[str]] = {}
    for month, symbol in universe.months_of(market, None):
        members.setdefault(month, []).append(symbol)
    newest = max(members, default=None)
    pool = metrics.due(market, {newest: members[newest]}, newest)[newest] if scope.metrics_pool and newest is not None else {}
    others = {**pool, **{symbol: last + timedelta(days=1)
                         for symbol, last in files.followed_metrics(market).items()}}
    others = {symbol: first for symbol, first in sorted(others.items()) if symbol not in symbols}
    # The others' latest months only: the pool's history is thousands of files, and each import of a round lists again.
    held = {**(metrics.stored_days(market, list(others), min(others.values()).replace(day=1) - timedelta(days=1)) if others else {}),
            **(metrics.stored_days(market, symbols) if symbols else {})}
    return {"bars": files.bar_months_through(market), "members": members, "klines": klines.held_months(market),
            "metrics": {symbol: set().union(*held.get(symbol, {}).values()) for symbol in [*symbols, *others]},
            "metrics_days": functools.cache(lambda symbol, month: metrics.held_days(market, symbol, month)), "metrics_from": others, "trades": _held(profile, symbols)}


def _index_behind(profile: dict, listing: dict) -> dict[str, date]:
    """{index series: the first day no contract holds of it}, the bars' first before its first import."""
    if not listing["bars"]:
        return {}
    market = files.open_market(profile, "reader")
    return {table: max(days) + timedelta(days=1) if (days := files.pool_latest(market, table).values()) else min(listing["bars"])
            for table in index_klines.SERIES}


def _ended(profile: dict, listing: dict, scope: Scope, memory: Memory, today: date) -> set[str]:
    """The contracts whose first missing metrics day is after their last trade (metrics.ended): none is due."""
    held = {symbol: next(iter(left.values()))[0] - timedelta(days=1) for symbol, first in _metrics_from(listing, scope).items()
            if (left := metrics.missing(listing["metrics"].get(symbol, set()), first, today, _passed(memory, symbol)))}
    return metrics.ended(profile, held, listing["bars"])


def _trades_ended(profile: dict, listing: dict, scope: Scope, memory: Memory, today: date) -> set[str]:
    """The contracts holding aggTrades whose next month to import closed over LAG_DAYS ago and that trade no more from its
    first day on, by bars that show them trading in the last month held and reach as far past the next: no archives come.
    Not one that months of the bars before the newest still lack (`lacking`): it may trade on."""
    last, late, lacking = {}, {}, {
        symbol for month, names in listing["lacking"].items() if month != max(listing["bars"]) for symbol in names}
    for symbol in scope.symbols if listing["bars"] else ():
        if (held := listing["trades"][symbol]) and symbol not in lacking and (scope.bar_symbols is None or symbol in scope.bar_symbols):
            due = following(held, scope.trades_from, memory.skipped.get(("trades", symbol), ()))
            if clock.next_month(due) < min(today, max(listing["bars"].values())) - timedelta(days=LAG_DAYS):
                last[symbol], late[symbol] = (first - timedelta(days=1) for first in (max(held), due))
    if not late:
        return set()
    market = files.open_market(profile, "reader")
    return files.traded_after(market, last) - files.traded_after(market, late)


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
            elif kind in WHOLE:
                if (first := listing["index_behind"].get(kind)) is not None and first < lag:
                    entry["missing_from"] = first.isoformat()
                behind = entry.get("missing_from")  # an interval of klines says so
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
                first = _metrics_from(listing, scope).get(symbol, today)
                left = metrics.missing(listing["metrics"].get(symbol, set()), first, today, _passed(memory, symbol))
                flat = [] if symbol in listing.get("ended", ()) else [day for days in left.values() for day in days]
                entry["missing_from"], entry["missing_days"] = (flat[0].isoformat() if flat else None), len(flat)
                entry["unpublished"] = sorted(day.isoformat() for day in _passed(memory, symbol))
                entry["state"] = ("caught_up" if not flat else "lagging" if flat[0] < lag else "waiting")
            else:
                due = following(listing["trades"][symbol], scope.trades_from, memory.skipped.get(("trades", symbol), ()))
                entry["next_month"] = f"{due:%Y-%m}"
                closed = clock.next_month(due)
                entry["state"] = ("caught_up" if closed > today or symbol in listing.get("trades_ended", ())
                                  else "lagging" if closed < lag else "waiting")
        for symbol, entry in entries.items() if kind == "trades" else ():
            entry["skipped"] = [f"{month:%Y-%m}" for month in memory.skipped.get(("trades", symbol), ())]
        if kind in WHOLE and "*" in entries:
            entries["*"]["skipped"] = sorted(f"{symbol} {month:%Y-%m}" for (own, symbol), months in memory.skipped.items()
                                             if own == kind for month in months)


def _contract_failed(kind: str, key: str, exc: BaseException, memory: Memory, entry: dict) -> None:
    """A refusal of one contract's kind (of the bar list for bars): the stop it calls for, else retried next round."""
    if (action := sort(kind, exc)) == "retry":
        entry["retry"] = _refusal(exc)
    else:
        memory.stopped[{"all": "*", "kind": (kind, "*"), "contract": (kind, key)}[action]] = _refusal(exc)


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


def _backfill_failed(kind: str, memory: Memory):
    """What a contract's failure calls for in a backfill of `kind`: "retry", "contract" (KLINE_SKIP) or, stopping it, "kind"."""
    def failed(exc: Exception) -> str:
        if (action := sort(kind, exc)) == "retry":
            return action
        if getattr(exc, "code", None) in KLINE_SKIP:
            return "contract"
        memory.stopped["*" if action == "all" else (kind, "*")] = _refusal(exc)
        return "kind"
    return failed


def _backfill(kind: str, memory: Memory, kinds: dict, log, run, *given, **more) -> None:
    """`run` the backfill of `kind` with what it is `given`, unless the kind is stopped."""
    if not memory.stop(kind, "*"):
        try:
            run(*given, memory.skipped, log, kinds[kind]["*"], _backfill_failed(kind, memory), memory.superseded, **more)
        except Exception as exc:
            _kind_failed(kind, exc, memory, [kinds[kind]["*"]])


def _round_kline_flow(profile, listing, scope, cache, memory, today, log, kinds, spend) -> None:
    _backfill("kline_flow", memory, kinds, log, kline_flow.backfill, profile, list(listing["bars"]), cache, spend=spend)


def _round_metrics_history(profile, listing, scope, cache, memory, today, log, kinds, spend) -> None:
    if scope.metrics_pool and scope.metrics_from is not None:
        _backfill("metrics_history", memory, kinds, log, lambda first, *given: metrics.backfill(profile, metrics.due(
            files.open_market(profile, "reader"), listing["members"], first), first, *given), scope.metrics_from, today, cache, memory.unpublished)


def _round_index_klines(newest: bool, profile, listing, scope, cache, memory, today, log, kinds, spend, **more) -> None:
    for table in index_klines.SERIES:
        _backfill(table, memory, kinds, log, lambda table, *given: index_klines.keep(
            profile, table, index_klines.due(profile, listing["members"], today, newest), today, cache, memory.absent, *given, **more), table)


def _round_metrics(profile, listing, scope, cache, memory, today, log, kinds, spend) -> None:
    newest = max((day for days in listing["metrics"].values() for day in days), default=None)
    # The contracts held furthest first: one without archives is stored so once others hold the month (metrics._nothing_usable).
    for symbol, first in sorted(_metrics_from(listing, scope).items(), reverse=True,
                                key=lambda item: max(listing["metrics"][item[0]], default=date.min)):
        if "*" in memory.stopped:
            return
        entry = kinds["metrics"].setdefault(symbol, {"rows": 0})
        if memory.stop("metrics", symbol):
            continue
        for month, days in metrics.missing(listing["metrics"][symbol], first, today, _passed(memory, symbol)).items():
            store = waiting = False
            try:  # a refusal, or a day whose archive may still come, leaves the later months to the next round
                store, waiting, newest = metrics.fetched(cache, symbol, days, not listing["metrics"][symbol] and first, today, memory.unpublished, newest, log)
                if store:
                    entry["rows"] += metrics.import_month(profile, month, cache, [symbol], log=log, first=first)["rows"]
            except Exception as exc:
                # Nothing usable of a month that has its file, or of a contract not due then: nothing to store.
                if not store or getattr(exc, "code", None) != "ARCHIVE_NOT_PUBLISHED":
                    _contract_failed("metrics", symbol, exc, memory, entry)
                    break
            if waiting:
                break


def _round_trades(profile, listing, scope, cache, memory, today, log, kinds, spend) -> None:
    entries = kinds["trades"]
    try:
        _monthly(profile, scope.trades_from, scope.symbols, cache, memory, today, log, entries, spend)
        if memory.holes_tried != _month(today):
            _holes(profile, scope.trades_from, scope.symbols, cache, memory, log, entries)
            memory.holes_tried = _month(today)
    except Exception as exc:
        _kind_failed("trades", exc, memory, entries.values())


def run_round(profile: dict, scope: Scope, cache: Path, memory: Memory, now: datetime, log, running=None) -> dict:
    """One round: bars, then Binance's own klines over them, then each contract's metrics, the newest premium index and index price, then
    each contract's aggTrades (a refusal of one never keeps another from importing), the holes once a month, what kline_flow
    lacks, the metrics pool's history, theirs, and the status. Their history waits while one before it uses up its hour: a
    restart forgets which days no source gives, and asking again takes hours that gain nothing (#6549). `running`: (the
    status file, follow()'s running status), which takes each kind's state as each step begins (show)."""
    today = now.astimezone(UTC).date()
    symbols = scope.symbols
    kinds: dict[str, dict] = {kind: {key: {"rows": 0} for key in ([BARS] if kind == "bars" else
                                                                  ["*"] if kind in WHOLE else symbols)}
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
    finished: list[str] = []  # the WHOLE kinds whose step of this round has ended

    def show() -> None:
        """The running status (#5887, #6548): the state of each kind now, the metrics also of the contracts the round keeps
        (_round_metrics). A WHOLE kind's is of its own pass: the last round's until this one's ends, but an index series'
        lag, which the market shows."""
        if not running:
            return
        try:
            now_held = _listings(profile, scope)
            now_held.update(lacking=_lacking(profile, now_held, scope, memory), index_behind=_index_behind(profile, now_held),
                            ended=_ended(profile, now_held, scope, memory, today))
            now_held["trades_ended"] = _trades_ended(profile, now_held, scope, memory, today)
            last = running[1].get("kinds", {})
            begun = {kind: {key: dict(entry) for key, entry in kinds[kind].items()} for kind in KINDS
                     if kind not in WHOLE or kind in finished}
            begun["metrics"] = {**{symbol: {"rows": 0} for symbol in _metrics_from(now_held, scope)}, **begun["metrics"]}
            begun.update({kind: {"*": {name: value for name, value in last[kind]["*"].items() if name not in ("missing_from", "refusal")}}
                          for kind in index_klines.SERIES if "*" in last.get(kind, {})})
            _states(now_held, scope, memory, now, begun)
            write_status(running[0], {**running[1], "kinds": {**last, **begun}})
        except Exception as exc:  # a view: never fails the round
            log(f"running status: {exc}")

    hours, hurried = {"kline_flow": kline_flow, "metrics_history": metrics}, False
    steps = ((None, _round_bars), ("klines", _round_klines), (None, _round_metrics), (None, functools.partial(_round_index_klines, True)),
             (None, _round_trades), ("kline_flow", _round_kline_flow), ("metrics_history", _round_metrics_history),
             (None, lambda *given: _round_index_klines(False, *given, **({"seconds": 0} if hurried else {}))))
    for whole, step in steps if listing is not None else ():
        if "*" in memory.stopped:
            break
        show()
        begun = time.monotonic()
        step(profile, listing, scope, cache, memory, today, log, kinds, spend)
        if whole:
            finished.append(whole)
            hurried = hurried or whole in hours and time.monotonic() - begun >= hours[whole].SECONDS
    try:
        listing = _listings(profile, scope)
        listing["lacking"], listing["index_behind"] = _lacking(profile, listing, scope, memory), _index_behind(profile, listing)
        listing["ended"] = _ended(profile, listing, scope, memory, today)
        listing["trades_ended"] = _trades_ended(profile, listing, scope, memory, today)
    except Exception as exc:
        status["round_refusal"] = status["round_refusal"] or _refusal(exc)
        listing = None
    if listing is not None:
        spend()
    _states(listing, scope, memory, now, kinds)
    # The bar import waits for the newest closed day's archives however far behind it is (_bars_ready), and Binance
    # publishes them hours after the metrics: bars behind keep the rounds hourly, else they never import. An index series
    # behind is filled for an hour a round, so it is asked for hourly too.
    hourly = listing is None or any(kinds[kind][key]["state"] == "lagging" for kind, key in (
        ("bars", BARS), *((table, "*") for table in index_klines.SERIES))) or any(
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
        memory.scope_read = file.path, file.seen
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
