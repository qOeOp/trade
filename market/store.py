"""Bar imports into the market directory (`market.import_month`), what the other importers share, and what a
market day holds (`market.freshness`).

One bar import is one UTC month: every eligible contract's stitched one-minute LAST and MARK bars and funding, terms
that changed, and the month's common tradable range, each table's whole file written beside its place and renamed
there after data_tests pass, bars last (market.files): the market's newest day comes from the bars, so a crash
between two renames only leaves it where it was. A refusal before that leaves the market as it was.

An engineering symbol allowlist narrows an import of an isolated market to those contracts; the deployment's
market-import names its contracts the same way (market.follow).
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import partial
import hashlib
import json
from pathlib import Path
import tempfile
import time
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from market import files, history, importers, instrument, schema, series, sources, universe
from market.sources import DAY, MINUTE
from shared import clock, pools
from shared.errors import Refusal
from shared.refusals import refuse


def default_cache() -> Path:
    return Path(tempfile.gettempdir()) / "trade-market-cache"


# Exact scaling

FLOAT_TAIL_ULPS = 4  # a float rendering lies within a few units in the last place of its double

def _wide(column) -> pa.Array:
    column = column.combine_chunks() if isinstance(column, pa.ChunkedArray) else column
    return pc.cast(column, pa.decimal128(38, 18))


def _int64(decimal: pa.Array, label: str) -> np.ndarray:
    words = np.frombuffer(decimal.buffers()[1], dtype=np.int64)[
        decimal.offset * 2:(decimal.offset + len(decimal)) * 2].reshape(-1, 2)
    if not np.all(words[:, 1] == words[:, 0] >> 63):
        raise refuse("SCALE_RANGE", f"{label}: a scaled value exceeds int64")
    return words[:, 0].copy()


def scaled(column, scale: int, label: str, *, float_tails: bool = False) -> tuple[np.ndarray, int]:
    """Decimal strings as integers at `scale` (`exact`), and the count of float tails rounded."""
    values, rounded = exact(column, scale, label, float_tails=float_tails)
    return _int64(values, label), rounded


def exact(column, scale: int, label: str, *, float_tails: bool = False) -> tuple[pa.Array, int]:
    """Decimal strings as decimal128(38, scale), exactly.

    With `float_tails`, a value whose extra digits are a binary-float rendering of a value at
    `scale` (Binance archives hold a few, such as 108824285.69999999) is rounded to it: as doubles
    the two differ by at most FLOAT_TAIL_ULPS units in the last place. The count of such values is
    returned. Any other value with more decimals is refused, a real extra decimal of a large value
    included.
    """
    wide = _wide(column)
    try:
        return pc.cast(wide, pa.decimal128(38, scale), safe=True), 0
    except pa.ArrowInvalid:
        if not float_tails:
            raise refuse("SCALE_LOSS", f"{label}: a value has more than {scale} decimals") from None
    rounded = pc.cast(pc.round(wide, ndigits=scale, round_mode="half_to_even"), pa.decimal128(38, scale))
    back = pc.cast(rounded, pa.decimal128(38, 18))
    changed = pc.not_equal(back, wide)
    given = pc.cast(wide, pa.float64()).to_numpy(zero_copy_only=False)
    near = pc.cast(back, pa.float64()).to_numpy(zero_copy_only=False)
    if np.any(np.abs(given - near) > FLOAT_TAIL_ULPS * np.spacing(np.abs(near))):
        raise refuse("SCALE_LOSS", f"{label}: a value has more than {scale} decimals")
    return rounded, int(pc.sum(changed).as_py() or 0)


def bar_rows(table: pa.Table, symbol: str, price_type: str) -> tuple[dict[str, np.ndarray], int]:
    """A stitched minute table as integer bar columns {ts_open, open, high, low, close, volume} and the
    count of float-tail volumes rounded."""
    label = f"{symbol} {price_type}"
    prices = {name: scaled(table[name], series.PRICE_SCALE, f"{label} {name}")[0] for name in ("open", "high", "low", "close")}
    volume, rounded = scaled(table["volume"], series.VOLUME_SCALE, f"{label} volume", float_tails=True)
    if price_type == "MARK" and volume.any():
        at = table["open_time"][int(np.argmax(volume != 0))]
        raise refuse("SOURCE_SHAPE", f"{label}: a mark-price kline at {at} carries a volume", missing=(label,))
    o, h, lo, c = (prices[name] for name in ("open", "high", "low", "close"))
    bad = (lo > np.minimum(o, c)) | (h < np.maximum(o, c)) | (lo <= 0) | (volume < 0)
    if bad.any():
        at = table["open_time"][int(np.argmax(bad))]
        raise refuse("SOURCE_SHAPE", f"{label}: inconsistent bar at open_time {at}", missing=(label,))
    return {"ts_open": table["open_time"].to_numpy().astype(np.int64), **prices, "volume": volume}, rounded


# Terms

def listed_terms(item: dict) -> dict:
    """The terms and classification a terms row holds, with the listing time when exchangeInfo states one."""
    listed = {} if item["onboard_date"] is None else {"onboard_date": item["onboard_date"]}
    return {"terms_source": "exchange_info", **{name: item[name] for name in instrument.TERMS},
            "classification": {"contract_type": item["contract_type"], "quote_asset": item["quote_asset"],
                               "underlying_type": item["underlying_type"],
                               "underlying_sub_types": item["underlying_sub_types"], **listed}}


def _same_terms(stored: dict | None, terms: dict) -> bool:
    if stored is None:
        return False
    known = json.loads(stored["classification"])
    if "onboard_date" not in terms["classification"]:  # exchangeInfo no longer states it: the listing did not change
        known.pop("onboard_date", None)
    return (known == terms["classification"]
            and all(str(stored[name]) == str(terms[name]) if terms[name] is not None else stored[name] is None
                    for name in instrument.TERMS))


# One contract, prepared in a worker process

def prepare(job: dict) -> dict:
    """Stitch, check and scale one contract's month of bars and funding. The days the month's file holds are
    compared with the stored rows (MONTH_EXISTS when they differ); all of them go to an Arrow file under `work`
    for the month's new file."""
    try:
        return _prepare(job)
    except Refusal as exc:
        raise refuse(exc.code, f"{job['symbol']}: {exc.message}", missing=(job["symbol"], *exc.missing)) from exc


def flat(job: dict) -> dict | None:
    """One contract's LAST archives in the month, for the month's placeholder minutes (series.flat_minutes); None
    for a contract no source holds."""
    try:
        if job["held"] is None and not any(job["resumed"].values()) and series.no_source(
                Path(job["cache"]), job["symbol"], job["start"], job["end"], job["onboard"], job["trading"]):
            return None
        return series.flat_minutes(Path(job["cache"]), job["symbol"], job["start"], job["end"])
    except Refusal as exc:
        raise refuse(exc.code, f"{job['symbol']}: {exc.message}", missing=(job["symbol"], *exc.missing)) from exc


def pace(rest: float, funding: float) -> None:
    """A pool worker's REST intervals: the process's request budget shared among the pool's workers."""
    sources.REST_INTERVAL, sources.FUNDING_INTERVAL = rest, funding


def _prepare(job: dict) -> dict:
    started = time.monotonic()
    symbol, cache, end, trading = job["symbol"], Path(job["cache"]), job["end"], job["trading"]
    held = job["held"] if job["held"] is not None else job["start"]  # stored before this: compared, never written
    report = {"symbol": symbol, "rows": {}, "gaps": {}, "source_rows": {}, "rounded_volumes": 0, "bars": None,
              "restated": 0, "daily_kept": 0, "placeholders_unsettled": 0}
    if job["held"] is None and not any(job["resumed"].values()) and series.no_source(
            cache, symbol, job["start"], end, job["onboard"], trading):  # nothing to stitch: no REST asked
        return _nothing(report)
    batches, ends = [], []
    for price_type in ("LAST", "MARK"):
        table, gaps, used = series.stitch_series(cache, symbol, price_type, job["start"], end,
                                                 job["resumed"][price_type], trading,
                                                 placeholders=job["placeholders"] if price_type == "LAST" else None,
                                                 with_source=True)
        rest = table["source"].to_numpy() == series.SOURCES.index("rest") if table.num_rows else np.empty(0, bool)
        report["gaps"][price_type], report["source_rows"][price_type] = gaps, used
        if (price_type == "LAST" and job["earlier"] and not table.num_rows
                and not any(count for count, _ in job["stored"].values())):
            # An earlier contract's month has its trades: Binance publishes marks and funding of a contract about to
            # list from before its onboard time, and those are not the earlier contract's. A month that already holds
            # its rows goes on.
            return _nothing(report)
        bars, rounded = bar_rows(table, symbol, price_type) if table.num_rows else (_empty_bars(), 0)
        report["rounded_volumes"] += rounded
        old = bars["ts_open"] < held
        if not trading and (table.num_rows or job["resumed"][price_type]):
            ends.append(int(bars["ts_open"][-1]) if table.num_rows else job["start"] - MINUTE)
        if price_type == "LAST" and table.num_rows:  # a placeholder REST answers nothing of keeps the archive's (#5132)
            report["placeholders_unsettled"] = int(np.count_nonzero(
                series._flat(table) & ~rest & np.isin(bars["ts_open"], job["placeholders"]) & ~old))
        if job["held"] is not None:
            n = int(np.count_nonzero(old))  # a prefix: the views let a kept minute stay as stored in `bars`
            restated, daily = _compare_bars(job, price_type, {name: values[:n] for name, values in bars.items()}, rest[:n])
            report["restated"], report["daily_kept"] = report["restated"] + restated, report["daily_kept"] + daily
        report["rows"][price_type] = int(np.count_nonzero(~old))
        if len(bars["ts_open"]):
            batches.append(bar_batch(symbol, price_type, bars))
    if any(series.day_awaited(cache, at // DAY * DAY + DAY, end) for at in ends):
        raise refuse("SOURCE_UNREACHABLE", "the contract is not TRADING, public REST holds no minute of a recent day, and "
                     "its daily archive may still come out; the day is not stored without it", missing=(symbol,))
    if batches:
        path = Path(job["work"]) / f"{symbol.encode().hex()}.arrow"
        with pa.OSFile(str(path), "wb") as sink, pa.ipc.new_file(sink, schema.BAR.schema) as writer:
            for batch in batches:
                writer.write_batch(batch)
        report["bars"] = str(path)
    found = funding(cache, symbol, job["start"], end, trading=trading)
    report["funding_reread"] = [row for row in found if row[0] < held]
    report["funding"] = [row for row in found if row[0] >= held]
    report["seconds"] = round(time.monotonic() - started, 1)
    return report


def _nothing(report: dict) -> dict:
    """The report of a contract's month with no rows to store."""
    return {**report, "rows": dict.fromkeys(series.PRICE_TYPES, 0), "funding_reread": [], "funding": [],
            "gaps": {kind: [] for kind in series.PRICE_TYPES}, "seconds": 0.0,
            "source_rows": {kind: dict.fromkeys(series.SOURCES, 0) for kind in series.PRICE_TYPES}}


def _empty_bars() -> dict[str, np.ndarray]:
    return {name: np.empty(0, np.int64) for name in series.COLUMNS}


def bar_batch(symbol: str, price_type: str, bars: dict[str, np.ndarray]) -> pa.RecordBatch:
    """Integer bar columns of one contract and price type as rows of the bar table."""
    count = len(bars["ts_open"])
    return pa.RecordBatch.from_arrays(
        [pa.array([symbol] * count, pa.string()), pa.array([price_type] * count, pa.string()),
         *(pa.array(bars[name], pa.int64()) for name in series.COLUMNS)], schema=schema.BAR.schema)


def _bar_bytes(bars: dict[str, np.ndarray]) -> bytes:
    """Bars as the bytes their digest is taken of: row by row, series.COLUMNS as little-endian int64, so the
    digest does not depend on how the rows were batched."""
    return np.column_stack([np.asarray(bars[name], dtype="<i8") for name in series.COLUMNS]).tobytes()


def _compare_bars(job: dict, price_type: str, reread: dict[str, np.ndarray], rest: np.ndarray) -> tuple[int, int]:
    """The reread minutes of the days the month's file holds must be the stored ones (MONTH_EXISTS otherwise):
    nothing an earlier source wrote stays unchecked, and nothing is added inside those days. Compared by digest; on
    a difference the stored rows are read to name the minutes (#5122): a LAST minute at a placeholder of the month now
    or the minute on either side (`job["restated"]`) is the reread one where public REST gave it (`rest`), as an import
    of the month at once stores it; one only an earlier import's placeholders settled (`job["kept"]`) stays as stored,
    never the archive's placeholder again. So does one stored as the daily archive gives it, before the monthly archive
    that holds another and public REST with it was out (`_as_daily`, #6605). Any other difference refuses (an archive
    row where REST answers nothing, as for a delisted contract, or one trading at a minute that turned a placeholder).
    The counts restated and kept as the daily archive's."""
    rows, digest = job["stored"][price_type]
    if (len(reread["ts_open"]), hashlib.sha256(_bar_bytes(reread)).hexdigest()) == (rows, digest):
        return 0, 0
    market = files.open_market({"root": job["root"]}, "reader")
    stored = history.read_bars(market, None, job["symbol"], price_type, job["start"], job["held"])
    times = sorted(set(stored["ts_open"].tolist()) ^ set(reread["ts_open"].tolist()))
    if not times:
        at = np.nonzero(np.any([stored[name] != reread[name] for name in series.COLUMNS], axis=0))[0]
        differs = stored["ts_open"][at]
        last = price_type == "LAST"
        now = np.isin(differs, job["restated"]) & last
        restated = now & rest[at]
        kept = np.isin(differs, job["kept"]) & last
        daily = ~restated & ~kept & rest[at]
        daily[daily] = _as_daily(job, price_type, {name: stored[name][at[daily]] for name in series.COLUMNS})
        kept |= daily
        times = differs[~restated & ~kept].tolist()
        if not times:
            for name in series.COLUMNS:
                reread[name][at[kept]] = stored[name][at[kept]]
            return int(np.count_nonzero(restated)), int(np.count_nonzero(daily))
    label = clock.ms_day(job["start"]).strftime("%Y-%m")
    raise refuse("MONTH_EXISTS", f"{price_type}: the sources now differ from the stored {label} rows at {times[:5]}",
                 missing=(label, *map(str, times[:5])))


def _as_daily(job: dict, price_type: str, stored: dict[str, np.ndarray]) -> np.ndarray:
    """Whether each of the `stored` minutes is the daily archive's own row."""
    if not len(stored["ts_open"]):
        return np.zeros(0, bool)
    days = sorted({clock.ms_day(at).isoformat() for at in stored["ts_open"].tolist()})
    found = sources.daily_archives(Path(job["cache"]), sources.KIND_OF[price_type], job["symbol"], days)
    tables = [series.archive_table(path, day, *series._bounds(day)) for day, path in sorted(found.items())]
    table = pa.concat_tables([series.KLINE_SCHEMA.empty_table(), *tables])
    table = table.filter(pc.is_in(table["open_time"], pa.array(stored["ts_open"])))
    held = {row[0]: row for row in zip(*(values.tolist() for values in bar_rows(table, job["symbol"], price_type)[0].values()),
                                       strict=True)} if table.num_rows else {}
    return np.array([held.get(row[0]) == row for row in zip(*(stored[name].tolist() for name in series.COLUMNS), strict=True)])


HOUR = 3_600_000


def funding_slot(time_ms: int) -> int:
    """The settlement a funding time belongs to: its nearest whole UTC hour. Binance settles at most once
    an hour (intervals of 1, 4 or 8 hours) and its times carry milliseconds of jitter, so two sources'
    times in one slot are one settlement; their rates must agree."""
    return (time_ms + HOUR // 2) // HOUR


def funding(cache: Path, symbol: str, start: int, end: int, *, trading: bool) -> list[tuple[int, str]]:
    """Settlements in [start, end): monthly archives, then public REST for months without one (there
    are no daily funding archives). One settlement per funding slot: a slot held by two sources with
    different rates refuses SOURCE_CONFLICT (the earlier source's time is kept); one source holding two
    settlements in a slot refuses SOURCE_SHAPE."""
    if start >= end:
        return []
    months = clock.month_names(start, end)
    monthly = sources.monthly_archives(cache, "fundingRate", symbol, None, months)
    slots: dict[int, tuple[int, str]] = {}

    def add(found, label: str) -> None:
        seen = set()
        for time_ms, rate in found:
            slot = funding_slot(time_ms)
            if slot in seen:
                raise refuse("SOURCE_SHAPE", f"{symbol} funding: {label} holds two settlements in the hour of {time_ms}",
                             missing=(str(time_ms),))
            seen.add(slot)
            if slot in slots and Decimal(slots[slot][1]) != Decimal(rate):
                raise refuse("SOURCE_CONFLICT", f"{symbol} funding: sources disagree on the settlement at {time_ms}",
                             missing=(str(time_ms),))
            slots.setdefault(slot, (time_ms, rate))

    for month in sorted(monthly):
        add(sources.funding_rows(monthly[month]), f"the {month} archive")
    missing = [month for month in months if month not in monthly]
    if missing:
        low = max(start, clock.day_ms(date.fromisoformat(missing[0] + "-01")))
        try:
            add(sources.rest_funding(symbol, low, end), "public REST")
        except Refusal as exc:
            if exc.code != "SOURCE_UNKNOWN_SYMBOL" or trading:
                raise
    return sorted(row for row in slots.values() if start <= row[0] < end)


# The import (market.import_month)

def import_month(profile: dict, month: date, cache_root: Path, workers: int = 4, symbols: list[str] | None = None,
                 log=print) -> dict:
    """market.import_month: one UTC month (the current month through the last closed day), after the latest stored
    month or, as a backfill, just before the earliest. On its first day the current month has no closed day and
    imports its members only: they depend on the days before it alone. `symbols` narrows the contracts."""
    def run(market: files.Market, scope: list[str] | None, start_ms: int, end_ms: int) -> dict:
        with importers.working(market) as work:
            return importers.reread(Path(cache_root), month, partial(
                _import, market, month, start_ms, end_ms, Path(cache_root), workers, scope, work, log), partial(_through, market, month))
    return importers.import_contracts(profile, month, symbols, importers.month_bounds, run)


def _through(market: files.Market, month: date, symbol: str) -> dict[str, date | None]:
    """The first day of `month` the contract's stored minutes do not reach (sources.refresh)."""
    return {"1m": files.bar_months_through(market).get(month) if symbol in month_contracts(market, month) else None}


def add_contracts(profile: dict, month: date, cache_root: Path, symbols: list[str], workers: int = 4,
                  log=print) -> dict:
    """market.import_month of contracts a stored month holds no bars of (MONTH_EXISTS otherwise), over the days the
    month holds: the other contracts' rows stay as stored, and the member months whose look-back the added rows reach
    are recomputed, gaining only added contracts (UNIVERSE_CHANGED otherwise). A contract added to the scope after its
    months were imported gets the rows an import of every contract at once gives (#5841)."""
    if not symbols:
        raise refuse("EMPTY_SYMBOLS", "adding contracts to a month names them", missing=("--symbols",))

    def run(market: files.Market, scope: list[str] | None, start_ms: int, end_ms: int) -> dict:
        with importers.working(market) as work:
            return importers.reread(Path(cache_root), month, partial(
                _import, market, month, start_ms, end_ms, Path(cache_root), workers, scope, work, log, adding=True),
                partial(_through, market, month))
    return importers.import_contracts(profile, month, symbols, importers.month_bounds, run)


def _import(market: files.Market, month: date, start_ms: int, end_ms: int, cache: Path, workers: int,
            scope: list[str] | None, work: Path, log, adding: bool = False) -> dict:
    label = f"{month:%Y-%m}"
    through = files.bar_months_through(market)
    present: set[str] = set()
    if adding:  # the days the month holds, of contracts it holds no row of
        if month not in through:
            raise refuse("MONTH_INVALID", f"the market holds no {label} bars to add contracts to", missing=(label,))
        end_ms = clock.day_ms(through[month])
        present = {symbol for symbol, _ in _present(market, start_ms, end_ms)}
        if held_already := sorted(set(scope or ()) & present):
            raise refuse("MONTH_EXISTS", f"the market already holds {held_already[0]} rows in {label}",
                         missing=(label, held_already[0]))
    elif not through and start_ms == end_ms:
        raise refuse("MONTH_INVALID", f"{label} has no closed UTC day yet, and the first import has no members to give",
                     missing=(label,))
    if not adding and through.get(month) == clock.next_month(month):
        raise refuse("MONTH_EXISTS", f"the market already holds {label} through its end", missing=(label,))
    held = sorted(through)
    earliest, latest = (held[0], held[-1]) if held else (month, month)
    # Months extend at either end: the latest month completed or the month after it, or the month just
    # before the earliest (a backfill: the later months' files stay as they are).
    backfill = not adding and bool(held) and clock.next_month(month) == earliest
    if held and not backfill and not adding and (month not in (latest, clock.next_month(latest)) or (
            month == clock.next_month(latest) and through[latest] != month)):
        raise refuse("MONTH_INVALID",
                     f"the stored months run from {earliest:%Y-%m} to {latest:%Y-%m} through {through[latest]}; import "
                     f"the month after {latest:%Y-%m} or the month before {earliest:%Y-%m}",
                     missing=(f"{earliest:%Y-%m}", f"{latest:%Y-%m}"))
    first_month = month if backfill else earliest
    if backfill:
        _check_empty(market, month, start_ms, end_ms)
    # The days the month's file holds: its new file repeats them, compared with the sources.
    held_ms = clock.day_ms(through[month]) if month in through and not adding else None

    observed, listed = sources.rest_exchange_info()
    by_symbol = items = {item["symbol"]: item for item in listed}
    everyone = sorted({item["symbol"] for item in listed} | set(sources.archive_symbols()))
    candidates = scope if scope is not None else everyone
    seen = _terms_history(market)
    stored_terms = {symbol: rows[-1] for symbol, rows in seen.items()}
    classified = {symbol: universe.contract_in_month(symbol, seen.get(symbol, []), by_symbol.get(symbol), month)
                  for symbol in sorted({*candidates, *series.REFERENCE.intersection(everyone)})}
    # Placeholders are a cross-section of the eligible reference contracts, whichever ones this import takes (#5131).
    reference = {symbol for symbol in series.REFERENCE if classified.get(symbol, {}).get("eligible")}
    classified = {symbol: classified[symbol] for symbol in candidates}
    excluded = {symbol: item["reason"] for symbol, item in sorted(classified.items()) if not item["eligible"]}
    eligible = sorted(symbol for symbol, item in classified.items() if item["eligible"])
    onboard = {item["symbol"]: item["onboard_date"] for item in listed}
    earlier = {symbol for symbol, item in by_symbol.items() if universe.precedes(item, month)}
    # A month before a listing is an earlier contract's: exchangeInfo states nothing of the one that bears the symbol then.
    by_symbol = {symbol: item for symbol, item in by_symbol.items() if symbol not in earlier}
    log(f"{label}: {len(eligible)} eligible contracts, {len(excluded)} excluded")

    appended_terms = []
    for symbol in candidates:
        item = by_symbol.get(symbol)
        if item is not None and item["symbol"].endswith("USDT"):
            observed_terms = listed_terms(item)
            if not _same_terms(stored_terms.get(symbol), observed_terms):
                appended_terms.append((symbol, observed, observed_terms))

    jobs: list[dict] = []
    detected: list[dict] = []  # reference contracts this import does not take: read only for the placeholders
    stored_bars: dict[tuple[str, str], tuple[int, str]] = {}
    if start_ms < end_ms:  # a month on its first day: members only
        stored_bars = _stored_bars(market, month) if held_ms is not None else {}
        resumed = _present(market, start_ms - MINUTE, start_ms)
        empty = (0, hashlib.sha256().hexdigest())
        for symbol in sorted({*eligible, *reference}):
            item = by_symbol.get(symbol)
            (jobs if symbol in eligible else detected).append({
                "symbol": symbol, "cache": str(cache), "work": str(work), "start": start_ms, "end": end_ms,
                "held": held_ms, "root": str(market.root),
                "stored": {kind: stored_bars.get((symbol, kind), empty) for kind in ("LAST", "MARK")},
                "resumed": {kind: (symbol, kind) in resumed for kind in ("LAST", "MARK")},
                "earlier": symbol in earlier, "trading": item is not None and item["status"] == "TRADING",
                "onboard": onboard.get(symbol)})
    stored_funding = _stored_funding(market, start_ms, held_ms) if held_ms is not None and jobs else {}

    totals: dict[str, Any] = {"funding_rows": 0, "rounded_volumes": 0, "placeholders_unsettled": 0, "gaps": {},
                              "source_rows": {name: 0 for name in series.SOURCES}, 
                              "per_symbol": {}}
    prepared: dict[str, str] = {}
    settlements: list[tuple[str, int, str]] = []
    # One worker prepares in this process, as does a lone prepared contract; more prepare in a process pool (speed
    # only, same result). The reference contracts this import does not take are read for the placeholders only when
    # it prepares a contract, in the same pool.
    detected = detected if jobs else []
    size, asking = min(workers, len(jobs) + len(detected)), max(1, min(workers, len(jobs)))  # detection asks no REST
    pool = ProcessPoolExecutor(size, initializer=pools.ends_with_parent,
                               initargs=(pace, sources.REST_INTERVAL * asking, sources.FUNDING_INTERVAL * asking)) \
        if size > 1 else None
    try:
        # The month's placeholder minutes span contracts (#5096): found before any contract is prepared.
        found = list((pool.map if pool is not None else map)(
            flat, [*(job for job in jobs if job["symbol"] in reference), *detected]))
        placeholders = series.placeholder_minutes([item for item in found if item is not None])
        if len(placeholders):
            log(f"{label}: {len(placeholders)} placeholder minutes, asked of public REST")
        # An extension restates the stored minutes the month's placeholders settle now and keeps those only an earlier
        # import's settled, an import through any stored day (#5122): each with the minute on either side.
        settled = [series.placeholders_through([item for item in found if item], day)
                   for day in range(start_ms + DAY, held_ms + 1, DAY)] if held_ms is not None else []
        now, before = (np.unique(np.concatenate([np.empty(0, np.int64), *(at + step for step in (-MINUTE, 0, MINUTE))]))
                       for at in (placeholders, np.concatenate([np.empty(0, np.int64), *settled])))
        for job in jobs:
            job["placeholders"], job["restated"], job["kept"] = placeholders, now, np.setdiff1d(before, now)
        reports = (future.result() for future in as_completed([pool.submit(prepare, job) for job in jobs])) \
            if pool is not None and asking > 1 else (prepare(job) for job in jobs)
        for count, report in enumerate(reports, start=1):
            symbol = report["symbol"]
            _compare_funding(symbol, stored_funding.get(symbol, {}), report["funding_reread"], label)
            if report["bars"]:
                prepared[symbol] = report["bars"]
            settlements += [(symbol, at, rate) for at, rate in report["funding"]]
            rows = sum(report["rows"].values())
            totals["funding_rows"] += len(report["funding"])
            totals["rounded_volumes"] += report["rounded_volumes"]
            totals["placeholders_unsettled"] += report["placeholders_unsettled"]
            for used in report["source_rows"].values():
                for name, value in used.items():
                    totals["source_rows"][name] += value
            gaps = {key: value for key, value in report["gaps"].items() if value}
            if gaps:
                totals["gaps"][symbol] = gaps
            totals["per_symbol"][symbol] = {"rows": rows, "bars": report["rows"], "funding": len(report["funding"]),
                                            "source_rows": report["source_rows"]}
            log(f"[{count}/{len(jobs)}] {symbol}: {rows} bars, {len(report['funding'])} funding, prepared "
                f"{report['seconds']}s" + (f", {report['restated']} stored placeholder minutes restated"
                                           if report["restated"] else "")
                + (f", {report['daily_kept']} stored minutes kept as the daily archive's, which the monthly one and REST "
                   "now give otherwise" if report["daily_kept"] else "")
                + (f", {report['placeholders_unsettled']} placeholder minutes REST left as the archive's"
                   if report["placeholders_unsettled"] else ""))
    finally:
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)  # none writes on in `work` once a refusal is read again (reread)

    if backfill:
        _check_funding_left(market, month, start_ms, end_ms, settlements)
    # Each table with new rows gets its whole file again: the stored rows and the new ones. A contract this import
    # did not prepare keeps its stored rows.
    bar_file = funding_file = terms_file = None
    if any(item["rows"] for item in totals["per_symbol"].values()):
        kept = sorted(({symbol for symbol, _ in stored_bars} | present) - set(prepared))
        bar_file = files.write_file(market, "bar", month, None, _month_bars(market, start_ms, end_ms, prepared, kept))
    if settlements:
        # An addition keeps the month's stored settlements but the added contracts' own, which only an addition that
        # crashed between its renames placed, and come again.
        funding_file = files.write_file(market, "funding", month, None, [_month_funding(
            market, start_ms, end_ms if adding else start_ms if held_ms is None else held_ms, settlements,
            set(prepared) if adding else set())])
    if appended_terms:
        appended_terms.sort(key=lambda row: row[0])
        terms_file = files.write_file(market, "instrument", None, None, _with_stored_terms(
            market, instrument_batch(appended_terms)))
    # The month's members are computed on what this import makes, its terms and bars included.
    members, new = _universe(market, month, first_month, items)
    member_files = [_members_file(market, month, new)] if new else []
    filled = _fill_universe(market, month, earliest, latest, items) if backfill else {}
    member_files += [_members_file(market, at, found) for at, found in filled.items() if found]
    grown = _grown_universe(market, month, items, set(prepared)) if adding and bar_file is not None else {}
    member_files += [_members_file(market, at, found) for at, found in grown.items()]
    failed = files.data_tests(market, universe.RULE)
    if failed:
        raise refuse("DATA_TESTS_FAILED", f"the import fails {', '.join(failed)}", missing=tuple(failed))
    # Members after the funding and terms a market day they unlock reads, bars last: the market's newest day comes from
    # them, and a month's last day from the next month's members.
    files.place(market, [item for item in (funding_file, terms_file, *member_files, bar_file) if item is not None])
    return {"universe_rule": universe.RULE, "scope": scope or "all", "through": clock.ms_day(end_ms).isoformat(),
            "instruments_appended": len(appended_terms), "funding_rows": totals["funding_rows"],
            "universe_members": members, "gaps": dict(sorted(totals["gaps"].items())),
            "source_rows": totals["source_rows"], "excluded": excluded,
            "rounded_volumes": totals["rounded_volumes"], "placeholders_unsettled": totals["placeholders_unsettled"],
            "per_symbol": dict(sorted(totals["per_symbol"].items())),
            "universe_filled": {f"{key:%Y-%m}": value for key, value in {**filled, **grown}.items()}}


def _month_bars(market: files.Market, start_ms: int, end_ms: int, prepared: dict[str, str], kept: list[str]):
    """The month's bar rows in key order: the workers' Arrow files, and the stored rows of `kept` contracts."""
    for symbol in sorted({*prepared, *kept}):
        if symbol in prepared:
            yield from _arrow_batches(prepared[symbol])
        else:
            yield from files.read_table(market, None, "bar", [symbol], start_ms, end_ms)


def _month_funding(market: files.Market, start_ms: int, end_ms: int,
                   settlements: list[tuple[str, int, str]], dropped: frozenset[str] | set[str] = frozenset()) -> pa.RecordBatch:
    """The settlements stored before `end_ms` but those of `dropped` contracts, and the new ones, in key order. `end_ms`
    is the day after the bars held (the month's start when they hold none) and the new ones lie from there on: rows
    stored there are what an import that crashed between its renames placed, and come again."""
    stored = [row for batch in files.scan(market, None, "funding", None, start_ms, end_ms)
              for row in zip(*(batch.column(name).to_pylist() for name in ("symbol", "funding_time", "rate")),
                             strict=True) if row[0] not in dropped]
    return funding_batch(sorted(stored + settlements, key=lambda row: row[:2]))


def _with_stored_terms(market: files.Market, new: pa.RecordBatch) -> list[pa.RecordBatch]:
    """The terms file with `new` observations added to the stored ones, in key order."""
    rows = pa.Table.from_batches([*files.scan(market, None, "instrument"), new], schema.INSTRUMENT.schema)
    return rows.sort_by([(name, "ascending") for name in schema.INSTRUMENT.key]).combine_chunks().to_batches()


def _arrow_batches(path: str):
    """The batches of a worker's Arrow file."""
    with pa.memory_map(path) as source:
        reader = pa.ipc.open_file(source)
        for index in range(reader.num_record_batches):
            yield reader.get_batch(index)


def funding_batch(rows: list[tuple]) -> pa.RecordBatch:
    """(symbol, funding_time, rate) rows, in key order, as rows of the funding table."""
    kind = schema.FUNDING.schema.field("rate").type
    try:
        rates = pa.array([Decimal(rate) for _, _, rate in rows], kind)
    except (pa.ArrowInvalid, InvalidOperation) as exc:
        raise refuse("SCALE_LOSS", f"a funding rate does not fit {kind} exactly: {exc}", missing=("funding",)) from exc
    return pa.RecordBatch.from_arrays([pa.array([row[0] for row in rows], pa.string()),
                                       pa.array([row[1] for row in rows], pa.int64()), rates],
                                      schema=schema.FUNDING.schema)


def instrument_batch(rows: list[tuple[str, int, dict]]) -> pa.RecordBatch:
    """(symbol, observed_at, terms) rows, in key order, as rows of the instrument table."""
    columns = [[symbol for symbol, _, _ in rows], [at for _, at, _ in rows],
               [terms["terms_source"] for _, _, terms in rows]]
    columns += [[None if terms[name] is None else str(terms[name]) for _, _, terms in rows] for name in instrument.TERMS]
    columns.append([json.dumps(terms["classification"], sort_keys=True) for _, _, terms in rows])
    layout = schema.INSTRUMENT.schema
    return pa.RecordBatch.from_arrays([pa.array(values, field.type) for values, field in zip(columns, layout, strict=True)],
                                      schema=layout)


def _members_file(market: files.Market, month: date, members: list[str]) -> files.Written:
    layout = schema.UNIVERSE_MONTH.schema
    batch = pa.RecordBatch.from_arrays([pa.array([universe.RULE] * len(members), pa.string()),
                                        pa.array([month] * len(members), pa.date32()),
                                        pa.array(members, pa.string())], schema=layout)
    return files.write_file(market, "universe_month", month, None, [batch])


def _stored_bars(market: files.Market, month: date) -> dict[tuple[str, str], tuple[int, str]]:
    """{(symbol, price_type): (rows, SHA-256 of _bar_bytes)} of the stored bars of `month`, one series in memory."""
    return {(symbol, price_type): (len(bars["ts_open"]), hashlib.sha256(_bar_bytes(bars)).hexdigest())
            for symbol, price_type, bars in history.bar_runs(market, None, files.data_file("bar", month), None)}


def month_contracts(market: files.Market, month: date) -> set[str]:
    """The contracts holding a stored bar in `month`."""
    return {symbol for symbol, _ in _present(market, clock.day_ms(month), clock.day_ms(clock.next_month(month)))}


def _present(market: files.Market, low: int, high: int) -> set[tuple[str, str]]:
    """The (symbol, price_type) series holding a stored bar in [low, high)."""
    found: set[tuple[str, str]] = set()
    for batch in files.scan(market, None, "bar", None, low, high):
        found.update(zip(batch.column("symbol").to_pylist(), batch.column("price_type").to_pylist(), strict=True))
    return found


def _stored_funding(market: files.Market, low: int, high: int) -> dict[str, dict[int, Decimal]]:
    found: dict[str, dict[int, Decimal]] = {}
    for batch in files.scan(market, None, "funding", None, low, high):
        for symbol, at, rate in zip(*(batch.column(name).to_pylist() for name in ("symbol", "funding_time", "rate")),
                                    strict=True):
            found.setdefault(symbol, {})[funding_slot(at)] = rate
    return found


def _compare_funding(symbol: str, stored: dict[int, Decimal], reread: list[tuple[int, str]], label: str) -> None:
    """The settlements of the days the month's file holds, reread from the sources, must equal the stored ones
    (MONTH_EXISTS otherwise)."""
    rates = {funding_slot(at): Decimal(rate) for at, rate in reread}
    if stored != rates:
        slots = sorted(slot for slot in set(stored) | set(rates) if stored.get(slot) != rates.get(slot))
        raise refuse("MONTH_EXISTS",
                     f"{symbol} funding: the sources now differ from the stored {label} settlements in hours "
                     f"{slots[:5]}", missing=(label, symbol))


def _terms_history(market: files.Market) -> dict[str, list[dict]]:
    """Each contract's stored terms rows, the earliest observed first."""
    found: dict[str, list[dict]] = {}
    for batch in files.scan(market, None, "instrument"):
        for row in batch.to_pylist():
            found.setdefault(row["symbol"], []).append(row)
    return {symbol: sorted(rows, key=lambda row: row["observed_at"]) for symbol, rows in found.items()}


def trading_days(market: files.Market, symbols: list[str] | None, low: date, high: date) -> dict[str, set[date]]:
    """Each contract's UTC days in [low, high) with at least one traded one-minute LAST bar; with `symbols` None, of
    every contract that has one."""
    found: dict[str, set[date]] = {symbol: set() for symbol in symbols or ()}
    if symbols is not None and not symbols:
        return found
    for batch in files.scan(market, None, "bar", symbols, clock.day_ms(low), clock.day_ms(high)):
        traded = batch.filter(pc.and_(pc.equal(batch.column("price_type"), "LAST"),
                                      pc.greater(batch.column("volume"), 0)))
        days = pa.table({"symbol": traded.column("symbol"),
                         "day": pc.divide(traded.column("ts_open"), DAY)}).group_by(["symbol", "day"]).aggregate([])
        for symbol, day in zip(days.column("symbol").to_pylist(), days.column("day").to_pylist(), strict=True):
            found.setdefault(symbol, set()).add(date(1970, 1, 1) + timedelta(days=int(day)))
    return found


def _first_members(first_month: date) -> date:
    """The first month that can have members when `first_month` is the earliest held: its look-back of
    LISTED_DAYS lies inside the held months."""
    first = first_month
    while first - timedelta(days=universe.LISTED_DAYS) < first_month:
        first = clock.next_month(first)
    return first


def _members(market: files.Market, month: date) -> set[str]:
    found: set[str] = set()
    for batch in files.scan(market, None, "universe_month", None, clock.day_ms(month),
                            clock.day_ms(clock.next_month(month))):
        found.update(batch.filter(pc.equal(batch.column("universe_rule"), universe.RULE)).column("symbol").to_pylist())
    return found


def _universe(market: files.Market, month: date, first_month: date,
              items: dict[str, dict]) -> tuple[list[str], list[str]]:
    """The universe of `month` alone: (members, members to write). Stored months cannot change
    (bars only extend, and a month's look-back lies before it), so only the imported month is computed;
    importing it again must give the stored members (UNIVERSE_CHANGED otherwise). The first month has
    none: no history before it is held. Its candidates are the contracts with stored terms or traded in its look-back
    that the import classifies eligible in it (universe.contract_in_month; `items` are exchangeInfo's contracts by
    symbol)."""
    first = _first_members(first_month)
    stored = _members(market, month)
    if month < first:
        if stored:
            raise refuse("UNIVERSE_CHANGED", f"{month:%Y-%m} has stored members before the second imported month",
                         missing=(f"{month:%Y-%m}",))
        return [], []
    computed = _computed(market, month, items)
    if stored and computed != stored:
        raise refuse("UNIVERSE_CHANGED", f"{month:%Y-%m} recomputes to other members than stored: "
                     + ", ".join(sorted(computed ^ stored)),
                     missing=(f"{month:%Y-%m}", *sorted(computed ^ stored)))
    return sorted(computed), ([] if stored else sorted(computed))


def _computed(market: files.Market, month: date, items: dict[str, dict]) -> set[str]:
    """The members of `month` its look-back in the stored bars gives."""
    seen = _terms_history(market)
    days = trading_days(market, None, month - timedelta(days=universe.LISTED_DAYS), month)
    classes = [universe.contract_in_month(symbol, seen.get(symbol, []), items.get(symbol), month)
               for symbol in sorted(set(seen) | set(days))]
    return set(universe.monthly_universe(classes, days, month))


def begun_members(market: files.Market, month: date) -> list[str]:
    """The members of `month`, which has begun, before the market holds its last look-back days: those of the stored bars,
    and Binance's daily klines for the days after them. Its import gives the same (_computed): a day has a traded minute
    where its kline has volume, and every contract with the whole look-back is stored once its first day is.
    UNIVERSE_NOT_COVERING_WINDOW before, and while a contract that traded to the bars' end is not the one Binance lists
    by its symbol now (it lists none, or one listed since): the klines would not be its own."""
    low, stored = month - timedelta(days=universe.LISTED_DAYS), files.last_day(market, "bar")
    if stored is None or stored < low:
        raise refuse("UNIVERSE_NOT_COVERING_WINDOW", f"the market's bars end on {stored}, before the {universe.LISTED_DAYS} "
                     f"days {month:%Y-%m} looks back on", missing=(f"{month:%Y-%m}",))
    items = {item["symbol"]: item for item in sources.rest_exchange_info()[1]}
    seen, days = _terms_history(market), trading_days(market, None, low, month)
    classes = [universe.contract_in_month(symbol, seen.get(symbol, []), items.get(symbol), month) for symbol in sorted(days)]
    held = {low + timedelta(days=at) for at in range((min(stored + timedelta(days=1), month) - low).days)}
    left = clock.day_ms(stored + timedelta(days=1)), clock.day_ms(month)
    whole = [item["symbol"] for item in classes if item["eligible"] and days[item["symbol"]] >= held] if left[0] < left[1] else []
    if other := [symbol for symbol in whole if symbol not in items or (items[symbol]["onboard_date"] or 0) >= clock.day_ms(low) + DAY]:
        raise refuse("UNIVERSE_NOT_COVERING_WINDOW", f"{month:%Y-%m} waits for its import: Binance no longer lists the contract "
                     f"the market holds of {', '.join(other)}", missing=(f"{month:%Y-%m}", *other))
    for symbol in whole:
        days[symbol] |= sources.traded_days(symbol, *left)
    return universe.monthly_universe(classes, days, month)


def _grown_universe(market: files.Market, month: date, items: dict[str, dict], added: set[str]) -> dict[date, list[str]]:
    """After adding contracts to `month`: {month: members to write} of the later months with stored members whose
    look-back reaches into it, each recomputed. One may only gain added contracts (UNIVERSE_CHANGED otherwise): a
    stored contract's days are as they were."""
    grown, at, end = {}, clock.next_month(month), clock.next_month(month)
    while at - timedelta(days=universe.LISTED_DAYS) < end:
        stored = _members(market, at)
        if stored:
            computed = _computed(market, at, items)
            if not stored <= computed or computed - stored - added:
                raise refuse("UNIVERSE_CHANGED", f"{at:%Y-%m} recomputes to other members than stored: "
                             + ", ".join(sorted(computed ^ stored)), missing=(f"{at:%Y-%m}", *sorted(computed ^ stored)))
            if computed != stored:
                grown[at] = sorted(computed)
        at = clock.next_month(at)
    return grown


def _check_empty(market: files.Market, month: date, start_ms: int, end_ms: int) -> None:
    """A backfilled month holds no bar row of any contract yet (MONTH_EXISTS); its members are checked by _universe and
    any funding rows by _check_funding_left."""
    label = f"{month:%Y-%m}"
    for batch in files.scan(market, None, "bar", None, start_ms, end_ms):
        if batch.num_rows:
            symbol = batch.column("symbol")[0].as_py()
            raise refuse("MONTH_EXISTS", f"the market already holds {symbol} rows in {label}", missing=(label, symbol))


def _check_funding_left(market: files.Market, month: date, start_ms: int, end_ms: int,
                        settlements: list[tuple[str, int, str]]) -> None:
    """Funding rows in a backfilled month with no bars are what a crashed backfill placed before its bars: the rows this
    import computed, or MONTH_EXISTS."""
    def rows_of(batches) -> set[tuple]:
        return {row for batch in batches for row in zip(*(batch.column(name).to_pylist() for name in
                                                          ("symbol", "funding_time", "rate")), strict=True)}
    stored = rows_of(files.scan(market, None, "funding", None, start_ms, end_ms))
    computed = rows_of([funding_batch(settlements)])
    if stored and stored != computed:
        label, symbol = f"{month:%Y-%m}", min((stored - computed) or (computed - stored))[0]
        raise refuse("MONTH_EXISTS", f"the market already holds other {symbol} funding rows in {label}",
                     missing=(label, symbol))


def _fill_universe(market: files.Market, month: date, earliest: date, latest: date,
                   items: dict[str, dict]) -> dict[date, list[str]]:
    """After backfilling `month` before `earliest`: the months whose look-back the backfill completes, {month: members
    to write}. A month that has members already must recompute to them
    (UNIVERSE_CHANGED otherwise). Later months already had their look-back and stay as stored."""
    filled, at = {}, _first_members(month)
    while at < _first_members(earliest) and at <= latest:
        filled[at] = _universe(market, at, month, items)[1]
        at = clock.next_month(at)
    return filled
