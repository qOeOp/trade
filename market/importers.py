"""What the market importers share (bars, klines, metrics, complete aggTrades): the contracts named, a month's
bounds, the import lock around one month's run (`import_contracts`), and one file per contract and month written in a
process pool and placed in order (`contract_files`)."""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager, nullcontext
from datetime import UTC, date, datetime
import hashlib
from pathlib import Path
import shutil
import tempfile
import time
from typing import NoReturn

from market import files, sources
from engine.config import SYMBOL
from shared import clock, pools
from shared.errors import Refusal
from shared.refusals import refuse


def scope_of(symbols) -> list[str] | None:
    if symbols is None:
        return None
    if (not isinstance(symbols, (list, tuple)) or not symbols or len(set(symbols)) != len(symbols)
            or any(not isinstance(item, str) or not SYMBOL.fullmatch(item) for item in symbols)):
        raise refuse("EMPTY_SYMBOLS",
                     "the engineering symbol allowlist is empty, repeats a contract or names a malformed one",
                     missing=("--symbols",))
    return sorted(symbols)


def month_bounds(month: date) -> tuple[int, int]:
    """[start, end) of an import of `month`: the month through the last closed UTC day (MONTH_INVALID for
    a malformed or future month)."""
    if not isinstance(month, date) or isinstance(month, datetime) or month.day != 1:
        raise refuse("MONTH_INVALID", f"{month!r} is not the first day of a month", missing=(str(month),))
    start = clock.day_ms(month)
    end = min(clock.day_ms(clock.next_month(month)), clock.day_ms(datetime.now(UTC).date()))
    if start > end:
        raise refuse("MONTH_INVALID", f"{month:%Y-%m} has not begun", missing=(f"{month:%Y-%m}",))
    return start, end


def closed_month(month: date) -> tuple[int, int]:
    """[start, end) of a month an import takes only whole, once it has ended: its file is never written again, and
    nothing says a shorter one is short (MONTH_INVALID)."""
    start, end = month_bounds(month)
    if end < clock.day_ms(clock.next_month(month)):
        raise refuse("MONTH_INVALID", f"{month:%Y-%m} has not ended; this table is imported a whole month at a time",
                     missing=(f"{month:%Y-%m}",))
    return start, end


def import_contracts(profile: dict, month: date, symbols, bounds, run, empty: str | None = None, locked: bool = True) -> dict:
    """The skeleton of the imports (bars, aggTrades, metrics, klines): the contracts named (`symbols`, None for
    the default; EMPTY_SYMBOLS), the month's [start, end) (`bounds(month)`, refusing MONTH_INVALID), the market under
    its import lock unless `run` takes it itself, once it has gathered what to write (`locked`) (MARKET_EMPTY with the message `empty` when it holds no bars), `run(market, scope, start, end)`
    -> {per_symbol: {symbol: {rows, ...}}, ...} and one result: {month, per_symbol, the kind's own fields, rows (all
    contracts), market_day, seconds}."""
    started = time.monotonic()
    scope = scope_of(symbols)
    start, end = bounds(month)
    market = files.open_market(profile, "import")
    with files.lock(market) if locked else nullcontext():
        if empty is not None and market.empty:
            raise refuse("MARKET_EMPTY", empty)
        found = run(market, scope, start, end)
        market_day = files.latest_market_day(market)
    return {"month": f"{month:%Y-%m}", **found, "rows": sum(item["rows"] for item in found["per_symbol"].values()),
            "market_day": market_day, "seconds": round(time.monotonic() - started, 1)}


# Refusals of what a contract's archives hold: a cached one of them may be a copy Binance has replaced since.
REPUBLISHED = frozenset({"SOURCE_CONFLICT", "SOURCE_SHAPE", "SCALE_LOSS", "MONTH_EXISTS"})
# Refusals of one contract's month that its next import would meet again (a source error, a stored row the sources now
# contradict, no minutes): the other contracts go on (market.follow, klines.import_month, metrics.import_month).
RECURRING = REPUBLISHED | {"BARS_NOT_HELD", "CHECK_FAILED"}


def reread(cache: Path, month: date, run, held, symbols: list[str] | None = None):
    """`run()`, and once more when it refuses what a contract's archives hold and Binance has republished one of them since
    it was cached (sources.refresh): a cached copy agrees with its own .CHECKSUM, so nothing else fetches it again. The
    stored rows are compared with the new copy as with any. `held(contract)`: what sources.refresh keeps by. `symbols`: the
    contracts, by default those the refusal names. The refusal stands when Binance cannot be asked."""
    try:
        return run()
    except Refusal as exc:
        named = [] if exc.code not in REPUBLISHED else symbols or [item for item in exc.missing if SYMBOL.fullmatch(str(item))]
        try:
            changed = any([sources.refresh(cache, item, f"{month:%Y-%m}", held(item)) for item in named])
        except Refusal:
            changed = False
        if not changed:
            raise
    return run()


@contextmanager
def working(market: files.Market):
    """The import's working directory. One an import of this market left when it was killed goes first: the import lock is held."""
    prefix = f"market-load-{hashlib.sha256(str(market.root.resolve()).encode()).hexdigest()[:16]}-"
    for left in Path(tempfile.gettempdir()).glob(f"{prefix}*"):
        shutil.rmtree(left, ignore_errors=True)
    work = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        yield work
    finally:
        shutil.rmtree(work, ignore_errors=True)


# One file per contract and month (complete aggTrades)

def worker_market(job: dict) -> files.Market:
    """The market a worker process writes one contract's file into: the calling process holds the import lock."""
    return files.Market(Path(job["root"]), "import", locked=True)


def contract_files(market: files.Market, jobs: list[dict], write, workers: int, log) -> dict[str, dict]:
    """{symbol: result} of each job's file written by `write(job)` -> {written, result} (and `first`, files placed
    before it), in a process pool when there are several, and placed in job order. A refused contract leaves the other contracts' files; the refusal raised is
    the first contract's, naming the contracts placed."""
    done: dict[str, dict] = {}
    failed: tuple[str, BaseException] | None = None
    pool = ProcessPoolExecutor(min(workers, len(jobs)), initializer=pools.ends_with_parent) \
        if workers > 1 and len(jobs) > 1 else None
    try:
        futures = [pool.submit(write, job) for job in jobs] if pool is not None else None
        for index, job in enumerate(jobs):
            try:
                found = futures[index].result() if futures is not None else write(job)
                files.place(market, [*found.get("first", ()), found["written"]])
            except Exception as exc:  # the other contracts go on; raised below
                failed = failed or (job["symbol"], exc)
                continue
            done[job["symbol"]] = found["result"]
            log(f"{job['symbol']}: {found['written'].relative}")
    finally:
        if pool is not None:
            pool.shutdown(wait=True, cancel_futures=True)  # no worker writes past the lock
    if failed is not None:
        symbol, error = failed
        reraise_naming(error, symbol, list(done))
    return done


def reraise_naming(error: BaseException, symbol: str, placed: list[str], others: Sequence[tuple[str, Exception]] = ()) -> NoReturn:
    """Raise the error of `symbol`, a refusal naming the contracts the import wrote beside it and the `others` refused."""
    if (placed or others) and isinstance(error, Refusal):
        also = "; ".join(f"{name}: {exc.code}: {exc.message}" if isinstance(exc, Refusal) else f"{name}: {exc}" for name, exc in others)
        raise refuse(error.code, f"{symbol}: {error.message}" + (f"; refused too: {also}" if also else "")
                     + (f"; written meanwhile: {', '.join(placed)}" if placed else ""), missing=error.missing) from error
    raise error


def earlier_file(market: files.Market, table: str, symbol: str, start_ms: int) -> bool:
    """Whether the market holds a file of `table` for `symbol` starting before `start_ms`."""
    return any(entry.start_ms < start_ms for entry in files.entries(market, table, [symbol]))
