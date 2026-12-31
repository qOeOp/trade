"""market: the market directory's imports and reads (init, import, import-trades,
import-metrics, import-klines, follow, lifecycle, coverage, bars, state)."""

from __future__ import annotations

import argparse
from datetime import date
import importlib
import json
from pathlib import Path
import re
import sys
import threading

from cli.common import (LEDGER, MARKET, MARKET_DAY, Option, _count, _new_temporary, command, option,
                        research_profile)
from ledger import db
from shared import profiles
from shared.errors import Refusal
from shared.refusals import refuse


NOUNS = {"market": "market data"}
def month(which: str) -> Option:
    """--month of a month import: which months it takes."""
    return option("--month", required=True, help=f"UTC month, YYYY-MM: {which}")


IMPORT_LOCK = "Runs as the import role, holding the market's import lock (another import holding it is refused)"
CACHE = option("--cache-root", help="download cache directory (default: trade-market-cache in the temporary directory)")


def _month_start(month: str) -> date:
    """The first day of a YYYY-MM month argument (MONTH_INVALID); an import refuses a month not begun itself."""
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise refuse("MONTH_INVALID", f"{month!r} is not YYYY-MM", expected="YYYY-MM")
    try:
        return date.fromisoformat(month + "-01")
    except ValueError as exc:
        raise refuse("MONTH_INVALID", f"{month!r} is not a month", expected="YYYY-MM") from exc


def _market_cache(cache_root: str | None) -> Path:
    from market import store
    return Path(cache_root) if cache_root else store.default_cache()


def _market_log(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def _month_arg(value: str) -> date:
    """_month_start as an argument type: a malformed month is a usage error."""
    try:
        return _month_start(value)
    except Refusal:
        raise argparse.ArgumentTypeError(f"{value!r} is not YYYY-MM") from None


def _day_arg(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not YYYY-MM-DD") from None


def market_init(args):
    """An empty market directory and its profile (market.directory); `--kind active` needs the user's authority,
    isolated and temporary markets are plain directories."""
    from market import directory
    return directory.init_market(args.name, Path(args.root), args.kind)


def _month_import(module: str, *between: str):
    """The handler of `market <verb> --month M`: market.<module>.import_month of the month's named (or member)
    contracts, with the options named in `between` (args attributes) passed between the cache and --symbols."""
    def run(args):
        imports = importlib.import_module(f"market.{module}").import_month
        return imports(profiles.market(args.market), _month_start(args.month), _market_cache(args.cache_root),
                       *(getattr(args, name) for name in between), args.symbols, log=_market_log)
    return run


def market_follow(args):
    """Keep the configured range of the market's bars and the named contracts' metrics and complete aggTrades
    imported, unattended; runs until stopped."""
    from market import follow, health, notices, scope as ranges
    if args.bars_from is None and args.scope_file is None:
        raise refuse("USAGE_ERROR", "market follow needs --bars-from or --scope-file", missing=("--bars-from",))
    if (args.notice_requests is None) != (args.notice_cache is None):
        raise refuse("USAGE_ERROR", "--notice-requests and --notice-cache go together", missing=("--notice-cache",))
    scope = None if args.bars_from is None else ranges.scope_of(
        args.bars_from, args.symbols, args.metrics_from, args.trades_from, args.bar_symbols, args.metrics_pool)
    if args.notice_requests is not None:
        threading.Thread(target=notices.serve, args=(Path(args.notice_requests), Path(args.notice_cache)),
                         name="notices", daemon=True).start()
    return follow.follow(profiles.market(args.market), scope, _market_cache(args.cache_root),
                         Path(args.status) if args.status else health.default_status(),
                         scope_file=Path(args.scope_file) if args.scope_file else None, log=_market_log,
                         report=lambda line: print(line, flush=True))


def market_lifecycle(args):
    """The lifecycle evidence bundle lifecycle-<market_day> of a market day, from Binance's notices and the stored
    trades (registration.record_lifecycle)."""
    from registration import inputs
    profile = research_profile(args)
    return inputs.record_lifecycle(profile, profiles.market(args.market), args.market_day, args.notice_codes,
                                   args.check)


def market_coverage(args):
    """Per-contract coverage facts at a market day, with lifecycle receipts."""
    from market import coverage, files as market_files
    from registration import inputs, seams
    market, at, symbols, start, end = profiles.market(args.market), args.market_day, args.symbols, args.start, args.end
    lifecycle = None
    if args.lifecycle_bundle is not None:
        if args.ledger is None:
            raise refuse("USAGE_ERROR", "--lifecycle-bundle needs --ledger")
        market_day = market_files.resolve_day(market_files.open_market(market, "reader"), at)
        _, files = inputs.load_lifecycle(db.profile(args.ledger), args.lifecycle_bundle, market_day,
                                         market=seams.current.market(market))
        lifecycle = (json.loads(files[inputs.LIFECYCLE].decode("utf-8")), files)
    expanded = symbols is None
    if symbols is None:
        symbols = coverage.universe_members(market, at, start, end)
    found = coverage.diagnose_coverage(market, at, list(symbols), start, end, lifecycle, args.klines)
    found["scope"] = {"symbols": list(symbols), "start": start, "end": end, "expanded": expanded}
    return found


def market_state(args):
    """The newest market day the market directory names and the digest of its data files (market.files.files_digest)."""
    from market import files as market_files
    market = market_files.open_market(profiles.market(args.market), "reader")
    return {"market_day": market_files.resolve_day(market, None), "files": market_files.files_digest(market)}


def market_bars(args):
    """One contract's stored bars and funding settlements at a market day, inline up to --limit bar periods or whole
    into a new temporary file."""
    from market import read
    target = _new_temporary(args.output) if args.output else None
    found = read.stored_bars(profiles.market(args.market), args.market_day, args.symbol, args.price_type,
                             args.timeframe, args.start, args.end, None if target else args.limit)
    if target is None:
        return {**found, "output": None}
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    target.write_text(json.dumps(found, ensure_ascii=False) + "\n", encoding="utf-8")
    return {**found, "output": str(target), "bars": {key: value for key, value in found["bars"].items() if key != "rows"},
            "funding": {key: value for key, value in found["funding"].items() if key != "rows"}}


COMMANDS = [
    command(market_init, "market", "init", "create an empty market directory and its profile", (
        "the market directory at --root with its lock alone (the first import writes the first file) and the profile "
        "file {name, holds: market, kind, root}",
        "name, holds, kind, root, profile"),
         option("--name", required=True, help="profile name, new: no profile file of that name"),
         option("--kind", required=True, choices=profiles.KINDS,
                help="active (needs the user's authority; only while no active market exists), isolated or temporary"),
         option("--root", required=True, type=Path,
                help="the market directory (absent or empty); an active one outside the checkout and the temporary "
                     "root, any other outside the active one's directory")),
    command(_month_import("store", "workers"), "market", "import", "import one month of bars, funding and terms", (
        "bars, funding, instrument terms and the month's universe members (a backfill also the members of the "
        "stored months whose look-back it completes), each table's whole file written and renamed into place after "
        "data_tests, bars last",
        "month, universe_rule, scope, through, instruments_appended, funding_rows, universe_members, gaps, "
        "source_rows, excluded, rounded_volumes, placeholders_unsettled (new LAST minutes at a placeholder that keep the "
        "archive's flat row: public REST answers nothing of them, e.g. a contract it no longer knows), per_symbol (each "
        "prepared contract: "
        "rows (new bars), bars (by price type), funding, source_rows), universe_filled (a backfill: the stored months it "
        "gave members), rows (all contracts' new bars), market_day, seconds; progress lines on stderr"), MARKET,
         month("the first import takes any closed month (the market needs a closed UTC day); after that only the "
               "latest month, to extend it while it is not complete, the month after it once it is complete, or the "
               "month just before the earliest (a backfill, while it holds no bars or other funding rows); never a "
               "skipped month or one not begun; on the current month's first day the import writes its members only"),
         CACHE,
         option("--workers", type=_count, default=4, help="parallel import processes (default: 4)"),
         option("--symbols", nargs="+",
                help="only these contracts, each once and well formed (default: every eligible contract)"),
         epilog=f"{IMPORT_LOCK}; a file changed under the import is refused too. Reads Binance public data: "
                "exchangeInfo, monthly and daily 1m kline and mark price archives (checked against their published "
                "CHECKSUM and cached under --cache-root), REST fill-ins and funding. The month's members must equal "
                "the stored ones, and stored rows the sources."),
    command(_month_import("tradeimport"), "market", "import-trades", "import one ended month of complete source aggTrades, one file per contract",
         (
        "all eight source fields in agg_trade, one file per contract and month, placed in symbol order; a refused "
        "contract leaves the others' files in place; no change to bars or replay exports",
        "month, codec (binance-aggtrades-int64-scale8-v1: price and quantity exactly x1e8), per_symbol (each contract "
        "in symbol order: rows, seconds, and filled {day: breaks, fill_rows, omitted_rows (of them, those at no break), absent_run_inside, absent_run_elsewhere, "
        "quote_changes, timestamp_differences, excluded_single_aggregates} for a day whose break the raw trades "
        "archive filled into agg_trade_fill), rows (all contracts), market_day, seconds; a line per placed contract on "
        "stderr"), MARKET, month("an ended month not yet held; any earlier month in any order"),
         option("--symbols", required=True, nargs="+",
                help="USD-M perpetual contracts, each once and well formed, written at once"), CACHE,
         epilog=f"{IMPORT_LOCK}; one worker process per contract written at once. Reads Binance's official daily "
                "aggTrades ZIPs and the eve, checksum-verified under --cache-root, downloaded and parsed in bounded "
                "chunks. A refusal is the first refused contract's, naming the contracts written. No rounding or "
                "fallback: a value inexact or outside signed int64 refuses the whole month; a sequence gap within or "
                "between batches, days or the eve refuses unless the day's raw trades archive fills it."),
    command(_month_import("klines", "intervals"), "market", "import-klines", "import one month of Binance's own klines of longer "
         "intervals through the stored minutes", (
        "the month's kline file with each contract's klines of the intervals whose close the stored minutes reach "
        "added after its stored ones, and in kline_flow the trades, quote volume and taker buys Binance gives with each stored "
        "kline; a refused contract leaves the others written; no change to bars. Klines of "
        "3m or 5m are in the input identity only of a replay or registration whose sources declare them, so importing them "
        "changes no other",
        "month, intervals, per_symbol (each contract in symbol order: rows (new klines), intervals (each: rows, checked "
        "(klines over every minute, equal in price to them), unchecked (over missing minutes), without_minutes, missing "
        "(whole buckets of minutes without a kline), unlike_minutes (public REST's klines stored where the archive's "
        "differs from the minutes and REST's does too), volume_replaced (public REST's klines stored where the archive's "
        "holds over 1% less volume than the minutes and REST's holds theirs), volume_short (klines holding over 1% less "
        "volume than their minutes, REST's too, stored as given), source_rows), flow (kline_flow: rows, quote_outside (quote volumes "
        "outside the kline's volume at its low and high, stored as given), refused {interval: why no source gives some of "
        "its klines with sound taker buys; the klines stand})), rows (all contracts), market_day, seconds; a line per "
        "contract on stderr"), MARKET, month("a month that has begun"),
         option("--intervals", required=True, nargs="+", help="Binance kline intervals, each once: 3m 5m 15m 30m 1h "
                                                               "2h 4h 6h 8h 12h 1d"),
         option("--symbols", nargs="+", help="contracts holding LAST minutes that month (default: every contract "
                                             "with LAST minutes that month)"), CACHE,
         epilog=f"{IMPORT_LOCK}. Reads Binance's monthly and daily kline archives of each interval (checksum-verified "
                "under --cache-root) and public REST for what no archive holds. A kline over every minute must equal "
                "those minutes in open, high, low and close, else public REST's is stored (without one the month refuses), "
                "and two sources that "
                "disagree refuse; a stored kline that differs from the sources now refuses, but for an archive kline "
                "public REST settles when its minutes were restated. A contract refused for its own "
                "data leaves the others imported, any other failure ends the import; the refusal names the contracts refused and those written."),
    command(_month_import("metrics"), "market", "import-metrics", "import the days of one month of open interest and long/short ratios not yet "
         "held", (
        "sum_open_interest and the three long/short ratios at each create_time in metrics: the month's file with the "
        "published days each contract lacks added, through the last closed UTC day; a refused contract leaves the others "
        "written; no change to bars, quotes, trades or replay exports",
        "month, per_symbol (each contract: from, through (exclusive end day), readings (daily rows, "
        "repeated_rows merged, dropped_rows unusable, empty ratios), unpublished (days without a usable archive), rows), rows (all contracts), "
        "market_day, seconds; daily progress on stderr"), MARKET,
         month("a month with a closed UTC day not yet held (at least one day published)"),
         option("--symbols", nargs="+", help="contracts (default: the month's universe members and every other "
                                             "contract whose stored klines have volume in it, from its first such day)"), CACHE,
         epilog=f"{IMPORT_LOCK}. Reads Binance's official daily metrics ZIPs, checksum-verified under --cache-root. "
                "Identical repeated rows are merged and counted, any other unusable row is dropped and counted, an unusable "
                "archive counts as absent; a ratio is rounded half-up to 16 decimals. A member without a usable archive of the "
                "month, while others hold rows of it, is stored as an imported month without rows. A contract refused for its own "
                "data leaves the others imported, any other failure ends the import; the refusal names the contracts refused and those written."),
    command(market_follow, "market", "follow", "keep the configured range of the bars, and the named contracts' metrics and "
         "complete aggTrades, imported, until stopped", (
        "each round: market import of the bars' months from --bars-from through the last closed UTC day (--bar-symbols "
        "only; a day is sealed only once every contract's daily klines archive is out, or 3 days after it closed; a "
        "stored range after --bars-from is first extended back, month by month); per contract market import-metrics of "
        "each month from --metrics-from with days missing; market import-klines of every bar month whose "
        "contracts lack a closed kline of the prepared intervals (15m to 1d) or of any interval held anywhere; "
        "market import-trades (the contracts due that month in one "
        "call) of every closed "
        "month after the contract's latest, from --trades-from when it holds none; a month 40 days "
        "closed and not out, or whose next closed month is wholly out, is passed over; once a month, each month from the "
        "configured one to a contract's latest aggTrades that is not held, when its archives are new to the "
        "cache or were republished; then, for at most an hour a round, the kline_flow rows stored klines lack, newest month "
        "first; then, for as long, the metrics the pool's history lacks (--metrics-pool with --metrics-from), and the premium index and the index price the "
        "members of every stored month and the contracts with stored klines in it lack (the newest month's before the aggTrades); "
        "after each import and each round, every archive under --cache-root whose data the "
        "market holds and no later import reads deleted with its .CHECKSUM (a hole's archives and its eve stay); "
        "--status marked running at the start and rewritten after every "
        "round",
        "nothing until stopped; one JSON line per round on stdout, as written to --status: at, last_closed_day, "
        "kinds {bars {scope}, metrics, trades {contract}, klines {interval, * for the whole kind}: state "
        "(caught_up, waiting, lagging: still missing 3 days after it closed, stopped, unknown), refusal, retry, rows; "
        "bars through; klines left (imports to retry), missing_from (the earliest close left to import); metrics "
        "missing_from, missing_days, unpublished (days long closed with no usable archive, not asked for again until the "
        "process restarts); trades next_month, skipped, filled; kline_flow {*}: left (contract months to go on with), quote_outside, "
        "skipped (intervals with a kline no source gives), missing_from as for premium_index; metrics_history {*}: left, skipped (contract months refused); premium_index and index_price {*} likewise, missing_from (once lagging, the first day no contract holds)}, round_refusal, "
        "next_round (an hour later while anything waits or the market is unreadable, else 00:30 UTC of the next "
        "day); import progress on stderr"), MARKET,
         option("--bar-symbols", nargs="+", help="contracts of the bars (default: every eligible contract)"),
         option("--bars-from", type=_month_arg, help="first month of the bars, YYYY-MM"),
         option("--symbols", nargs="+", default=[], help="contracts whose metrics and aggTrades to keep "
                "(default: none, bars only); it needs the two options below"),
         option("--metrics-from", type=_day_arg, help="first day of the metrics, YYYY-MM-DD"),
         option("--metrics-pool", action="store_true",
                help="also keep the metrics of the newest month's universe members and of the contracts that trade in it before "
                     "they are members and, with --metrics-from, fill every earlier month's from that day"),
         option("--trades-from", type=_month_arg, help="first month of the aggTrades, YYYY-MM"), CACHE,
         option("--status", help="status file rewritten every round (default: market-import/status.json "
                                 "in the temporary directory)"),
         option("--scope-file", help="a file holding the range instead (the MCP service's market_follow tool writes "
                                     "it): once it exists it replaces the range options, and it is read again every "
                                     "30 s between rounds, a change starting a round; without --bars-from, wait for it"),
         option("--notice-requests", help="a file of Binance announcement codes the MCP service, which has no "
                "internet, asks for (market lifecycle there): each is fetched from the CMS API into --notice-cache, "
                "3 s apart, beside the rounds"),
         option("--notice-cache", help="where the requested announcements go (with --notice-requests)"),
         epilog="Imports through market import, import-metrics, import-klines and import-trades; adds no import rule. "
                "What is due is what the configured range lacks on disk, so an empty directory fills from the "
                "configured starts. The first round starts 5 minutes after start. The healthcheck is "
                "market.health.check(): unhealthy while anything is stopped, lagging or unknown, or the status is "
                "older than 26 hours; skipped months are not. Each round reads what the market directory holds from its "
                "paths and footers, and downloads the daily archives each import reads into --cache-root (aggTrades "
                "streamed outside the import lock). --symbols is checked at start; after that rounds never exit: "
                "ARCHIVE_NOT_PUBLISHED, CONCURRENT_IMPORT, MARKET_UNREACHABLE, MARKET_EMPTY, SOURCE_UNREACHABLE, "
                "CHECKSUM_MISMATCH and (but for bars) MONTH_EXISTS retry next round; an aggTrades SEQUENCE_GAP downloads "
                "the month again once, then skips the month (a gap on the eve stops the contract's kind instead); "
                "DATA_TESTS_FAILED stops everything; any other refusal or error stops its contract's kind (for bars, the "
                "bars: a month missing between the stored ones is MONTH_INVALID); stops last until the process "
                "restarts."),
    command(market_lifecycle, "market", "lifecycle", "write the lifecycle bundle of a market day from Binance notices", (
        "the ledger bundle lifecycle-<market day> (lifecycle.json and the notices it cites), nothing with --check; "
        "the same content again is a replay",
        "bundle, market_day, extends (the earlier bundle read), files {path: sha256}, episodes (count per contract), "
        "uncovered {symbol: [{stop, resume, reason}]}, unused_notices, write_status, ledger_commit"),
         LEDGER, MARKET, MARKET_DAY,
         option("--notice-code", action="append", dest="notice_codes", default=[],
                help="a published Binance announcement code (32 hex digits) of a delisting or relaunch"),
         option("--check", action="store_true", help="build and validate the bundle, write nothing"),
         epilog="""Reads the market day's stored trades (their halts), the newest earlier lifecycle bundle, and each
announcement it cites and each --notice-code from Binance's CMS API, 3 s apart, and exchangeInfo's delisting times. Where
Binance limits the requests (HTTP 418, 429) it waits as asked, up to 15 minutes a read, and goes on. The
notices must cover a contract, and the delisting notice of every contract exchangeInfo shows delisted at its last halt must be
among them (LIFECYCLE_INPUT names the contracts without one, with --check too); the manifest must fit the market day. A bundle of that name with different content is refused: a
correction belongs to a new market day.
The product, not the caller, sets every clock (market/notices.py): CLOSE is the one UTC clock a
delisting notice naming the contract states 0 to 10 minutes before its stored data stop, exchangeInfo's when a notice states several; PRE_CLOSE the publication
of the first notice of that delisting (one stating that clock, or an earlier one settling the contract at a clock
since postponed); when the stored data ends (no trade after the stop) before a settlement the delisting notices state up
to a day later, CLOSE is the data end and PRE_CLOSE the first such notice's publication; a contract that traded again starts a new episode at the one launch
clock 0 to 10 minutes before its first traded minute. Each span of trading is listed when the notices give both its
start and its end; a halt without such a clock is listed under uncovered and the spans it starts or ends are left out
(the export derives them from the stored trades: a CLOSE at their data end). No settlement price is stated, so no
InstrumentClose is written. Every bundle reads again each announcement of the newest earlier one, so a later market
day needs only the announcements published since."""),
    command(market_coverage, "market", "coverage", "per-contract coverage facts at a market day", (
        "nothing",
        "market_day, scope {symbols, start, end, expanded}, input_interval_ms, coverage [per contract], lifecycle, "
        "lifecycle_missing, interpretation"), MARKET, MARKET_DAY,
         option("--symbols", nargs="+", help="Binance symbols (default: every universe member in the window)"),
         option("--start", required=True, help="input interval start, UTC ISO-8601 with Z, whole minutes, before "
                                               "--end"),
         option("--end", required=True, help="input interval end, UTC ISO-8601 with Z, whole minutes"), LEDGER,
         option("--lifecycle-bundle", help="lifecycle-<market_day> bundle to add lifecycle episodes (needs --ledger)"),
         option("--klines", action="store_true",
                help="add each contract's stored klines and the days they differ from its minutes, in price or volume; read it "
                     "before a source uses the volume or taker buys of a longer kline (reads every stored "
                     "minute's prices of the window's months)"),
         epilog="""Facts only: it judges no contract, window or line.
coverage[].funding: rows, first_ms, last_ms; spacing [{spacing_ms, from_ms, to_ms}], the runs of equal
spacing between consecutive settlements, each time taken at its nearest whole UTC hour (a new run is a
spacing change); missing_settlements [{after_ms, before_ms, missing}], where a single interval is a
whole multiple k >= 2 of the spacing beside it (the same on both sides): k - 1 settlements missing;
uncovered_intervals_ms, the [from, to) parts at either end of the contract's traded minutes in the interval without a
settlement for more than 8 hours, Binance's longest settlement interval (all of them with no settlement at all).
Settlement times themselves: market bars.
coverage[].trades: months [{month, rows}], the contract's complete aggregate trade files meeting the interval (a
replay exports them with --trade-ticks), rows at the market day; first_ms and last_ms, the first and last stored trade
in the interval; uncovered_intervals_ms, the [from, to) parts of the interval no file holds.
coverage[].quotes: rule, and the months [{month}] and uncovered_intervals_ms of those trades, which a quote-execution
export infers its best bid/ask from at use (the market stores no quotes).
coverage[].metrics: open interest and long/short ratios (market import-metrics): months [{month, rows, empty (rows
per ratio left empty), missing_rows (five-minute rows the held days lack), missing_days (days up to the market day it
does not hold)}], first_ms, last_ms (create_time), uncovered_intervals_ms (missing days included).
coverage[].premium_index, index_price: the closes of Binance's 5-minute premium index and index price klines: months [{month, rows}], first_ms, last_ms (opens),
uncovered_intervals_ms (the parts not imported; an imported month may have no rows).
coverage[].terms: the terms row a replay of the market day trades on for the whole window, the latest
observed at the market day (CURRENT_SNAPSHOT_APPROXIMATION): observed_at, terms_source (exchange_info, or
inferred: computed from the first stored month of a coin exchangeInfo no longer lists, observed at its first minute),
price_increment, size_increment, min_quantity, max_quantity (LOT_SIZE), max_market_quantity
(MARKET_LOT_SIZE; null when not observed), min_notional, min_price,
max_price (null for inferred terms).
coverage[].klines (with --klines): intervals {interval: {rows}}, the stored klines (market import-klines) that open
and close in the interval; unlike_minutes [{day, intervals {interval: klines}}], the UTC days holding klines whose
bucket holds every stored minute and whose open, high, low or close differs from those minutes: public REST's,
stored where the archive's differed (Binance incident days), what a strategy's warm-up of that period receives;
volume_short [{day, intervals {interval: klines}, least}], the UTC days holding klines over 1% short of their minutes'
volume, and the smallest share of it one holds: a volume read from them is too small, and a buy share too high."""),
    command(market_bars, "market", "bars", "one contract's stored bars and funding at a market day", (
        "nothing in any database; with --output, one new file under the temporary root",
        "market_day, symbol, price_type, timeframe, interval {start, end, ms}, next_start, bars {columns, count, rows}, "
        "funding {columns, count, rows}, output"), MARKET, MARKET_DAY,
         option("--symbol", required=True, help="one Binance symbol such as BTCUSDT, a contract at the market day"),
         option("--price-type", choices=("LAST", "MARK"), default="LAST",
                help="LAST trade bars or MARK price bars (default: LAST; a kline interval is LAST only)"),
         option("--timeframe", choices=("1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d"),
                default="1m", help="1m stored minutes or Binance's own klines of a longer interval the market holds for "
                                  "the contract (default: 1m)"),
         option("--start", required=True,
                help="interval start, UTC ISO-8601 with Z, whole minutes (on a kline interval's grid), before --end"),
         option("--end", required=True, help="interval end (exclusive), UTC ISO-8601 with Z, whole minutes"),
         option("--limit", type=_count, default=1440,
                help="most bar periods returned inline (default: 1440, one day of minutes)"),
         option("--output", help="new JSON file under the temporary root for the whole interval"),
         epilog="""The source reviewer's price read: no trial, no exposure. Prices and volumes are decimals at the
stored scale. ts_event_ms is when the Catalog delivers the bar to a strategy: its close, ts_open_ms
plus the period minus 1 ms. 1m MARK bars become one mark price per minute at that close. A longer
interval reads Binance's own LAST klines (market import-klines), the Catalog's bars of that period, which a
strategy whose WARMUP declares the period receives as its history. Funding rows are the settlements in the same interval, each
delivered at its funding_time_ms. Without --output at most --limit bar periods from --start are
returned and next_start names where the rest begins (null when the interval is complete); with
--output the whole interval goes to the file, rows included, and the printed result keeps only the
counts. Lifecycle episodes are not applied (one contract as stored). Read through the exporter's own reads
(market.read_bars, market.stored_klines, market.read_funding)."""),
    command(market_state, "market", "state", "the newest market day and a digest of the data files", (
        "nothing",
        "market_day (from the bars' and followed metrics' last complete days), files (a sha256 that changes when an "
        "import writes a data file)"), MARKET),
]
