"""The runner's configuration: the runtime contract, the fixed account, the command line, the window,
the effective configuration and the in-image identity probe (``--describe``).

The account and market facts (balance, leverage, matching) are fixed here; everything else, sizing
included, is the strategy source. Nothing here executes source or opens market data.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import UTC, date, datetime
import hashlib
from decimal import Decimal, InvalidOperation
import importlib.metadata
import json
import os
import re
import stat
import sys
import tomllib
import uuid
from pathlib import Path
from typing import NamedTuple, TypedDict

from engine.tracks import TRACKS


# replay-contract@v8 (docs/plans/r1-runtime-contract-20261110.zh.md): the runner allocates and configures the
# source (HEDGING positions), warms it from its WARMUP declaration before on_start (engine.history), and applies
# one set of order rules and stop coverage in replay, Paper and Live (engine.order_rules, engine.protection). The
# execution environment is the runner argument `--execution` (never the source's): `bars`, one-minute execution
# bars; `quotes`, the exported best bid/ask quotes drive matching and the native liquidation with the
# `--initial-margin` and `--maintenance-margin` rates (engine.run.add_venue). It is part of the account contract,
# so of the effective configuration and the comparability of runs. A source written for another contract is
# refused, not run on these inputs.
RUNTIME_CONTRACT = "replay-contract@v8"
EXECUTIONS = ("bars", "quotes")
EXECUTION_BAR_MINUTES = 1  # design constant: one-minute bars, matched as such
MINUTE_NS = 60_000_000_000


class MetricsRhythm(NamedTuple):
    """Which rows of open interest and long/short ratios (engine.strategy.Metrics) or of an index kline's closes
    (engine.index_klines) a run delivers, in all three modes: each whose ts_event is `offset_ns` past a whole `period_ns`, `visible_ns` after it."""
    period_ns: int
    offset_ns: int
    visible_ns: int
    contracts: int = 0  # the most Paper and Live follow of the open interest: 4 requests each (engine.metrics)

    def takes(self, ts_event: int) -> bool:
        """Whether a stored row, one every five minutes, is one of this rhythm's."""
        return self.period_ns == 5 * MINUTE_NS or ts_event % self.period_ns == self.offset_ns


# By what the source declares as METRICS. Every five minutes, 200 contracts' rows leave 200 of Binance's 1 000 requests to
# read again those it has not published yet: 240 contracts lost 22 rows in a day (#6515). An hour's row is the one of minute
# 35, delivered at minute 55: a bar closing on the hour finds it 25 minutes old, and Binance's limit leaves 700 contracts'
# requests the time from minute 39.
METRICS_RHYTHMS = {"5-MINUTE": MetricsRhythm(5 * MINUTE_NS, 0, 10 * MINUTE_NS, 200),
                   "1-HOUR": MetricsRhythm(60 * MINUTE_NS, 35 * MINUTE_NS, 20 * MINUTE_NS, 700)}
# A one-minute hole in a contract's MARK data is valued at its latest MARK up to this age (uncalibrated example
# value); an older MARK leaves the position unvalued (CAPITAL_VALUATION_GAP). It is also the auditor's tolerance
# for bars that stop before the window's end (DATA_ENDS_WITHOUT_TERMINATION): a shorter trailing hole is a hole.
MARK_CARRY_MAX_MINUTES = 60
KLINE_VOLUME_SHORT = 0.01  # a longer kline holding this share less volume than its minutes is reported (#6231:
# outside Binance's incident days none lacks over 0.31%)


def instrument_id(symbol: str) -> str:
    """The native ID of a Binance USD-M contract in replay, Paper and Live, a non-ASCII coin as Binance names it: a source
    may sort, hash or compare its text. Only a lifecycle episode's differs (market.lifecycle.native_symbol)."""
    return f"{symbol}-PERP.BINANCE"


def symbol_of(native_id) -> str:
    """The contract symbol of a native ID, a replay episode's SYMBOL-E<n>-PERP.BINANCE included."""
    return str(native_id).split("-", 1)[0]


# A contract as the market holds it and replay, Paper and Live take it: letters and digits of any script (a non-ASCII
# coin included); no separator, quote or underscore
SYMBOL = re.compile(r"[^\W_]+\Z")

# The runtime source files hashed into the identity: with AUDIT_PATH, the import closure of engine.run,
# engine.audit and engine.compare, which is all the replay image holds (runtime.image.LAYOUTS and
# engine/runtime/replay.Dockerfile name the same paths; tests/runtime/test_replay_closure.py keeps them equal).
ROOT = Path(__file__).resolve().parents[1]
RUNTIME_SOURCE_PATHS = (
    "engine/__init__.py",
    "engine/config.py",
    "engine/run.py",
    "engine/recovery.py",
    "engine/settle_at.py",
    "engine/held.py",
    "engine/load.py",
    "engine/source_check.py",
    "engine/report.py",
    "engine/compare.py",
    "engine/strategy.py",
    "engine/fill.py",
    "engine/flow.py",
    "engine/index_klines.py",
    "engine/tracks.py",
    "engine/order_rules.py",
    "engine/protection.py",
    "engine/warmup.py",
    "engine/history.py",
    "engine/native_csv.py",
    "engine/audit_prices.py",
)
AUDIT_PATH = "engine/audit.py"


class AccountContract(TypedDict):
    execution: str  # bars | quotes
    liquidation_enabled: bool
    margin_model: str  # the venue's margin model: Nautilus's default or StandardMarginModel
    initial_margin_rate: str  # the instruments' rates: quotes, the runner's; bars, 1 (Binance: notional / leverage)
    maintenance_margin_rate: str
    """The value types of ACCOUNT_CONTRACT's terms."""
    venue: str
    oms_type: str
    account_type: str
    book_type: str
    base_currency: str
    starting_balance_usdt: str
    default_leverage: str
    support_gtd_orders: bool
    support_contingent_orders: bool
    reject_stop_orders: bool
    bar_execution: bool
    bar_adaptive_high_low_ordering: bool
    fill_model: str
    prob_fill_on_limit: str
    prob_slippage: str
    liquidity_consumption: bool
    queue_position: bool
    trader_id: str
    time_bars_timestamp_on_close: bool
    time_bars_skip_first_non_full_bar: bool
    validate_data_sequence: bool
    max_order_submit_rate: str
    chunk_size: int


# The native submit rate of replay, Paper and Live: Binance USD-M's own per-account order limit (exchangeInfo
# rateLimits ORDERS: 300 per 10 seconds and 1200 per minute), owner 2026-12-12 「三条链路统一用 Binance 限额」 (#5168).
# Nautilus's risk engine holds one submit window for the whole engine and denies an order past it (OrderDenied
# RATE_LIMIT_EXCEEDED, never queued, in rc7 and rc10 alike); it counts submits, not cancels or modifies. Behind it in
# Live, Nautilus's Binance adapter holds both Binance windows for every order request (cancels too) and waits instead
# of refusing; a flow within this window never makes it wait for submits. Replay and Paper do not model the minute
# window (a source would need over 20 orders a second for a whole minute).
MAX_ORDER_SUBMIT_RATE = "300/00:00:10"
# The account states a strategy can read back: Live purges older ones every ACCOUNT_PURGE_MINUTES (engine.live_node),
# Paper too (engine.paper_account), and a replay as it streams (engine.report.AccountReport).
ACCOUNT_LOOKBACK_MINUTES = 24 * 60
ACCOUNT_PURGE_MINUTES = 60


ACCOUNT_CONTRACT: AccountContract = {
    "venue": "BINANCE",
    "oms_type": "HEDGING",  # a position per entry order, as the source's (Binance Hedge Mode in Live)
    "account_type": "MARGIN",
    "book_type": "L1_MBP",
    "base_currency": "USDT",
    "starting_balance_usdt": "100000",
    # The account's leverage (--leverage; user 2026-11-11: default 3, the 3x equity entry cap's lowest). With the
    # bars rates of 1, rc7's default margin model locks notional / leverage for an order and for a position, as
    # Binance does (docs/plans/r1-2d-leverage-terms-20261111.zh.md).
    "default_leverage": "3",
    "support_gtd_orders": True,
    "support_contingent_orders": True,
    "reject_stop_orders": False,
    "execution": "bars",
    "bar_execution": True,
    "liquidation_enabled": False,
    "margin_model": "default",
    "initial_margin_rate": "1",
    "maintenance_margin_rate": "1",
    # Fill model (engine.fill.MinuteFillModel, user decision 2026-10-20: Nautilus's default one, except that a limit
    # meets only its own minute's trades, owner 2026-12-16, #5317): a resting limit fills only
    # when a bar trades through its price, never on a touch alone (prob_fill_on_limit 0); no model slippage
    # (prob_slippage 0). Both probabilities are 0, so the model draws no random numbers and needs no seed.
    # Adaptive ordering visits the bar extreme nearer the open first. Consumed liquidity is on (owner 2026-12-12,
    # #5209): off, the venue matches a resting order against the same bar again after every command processed at
    # its timestamp, so fills grew with the source's own orders. A level's taken size returns only when the level's
    # size changes, so a bar that repeats a price with the same quarter fills less there, and market orders sent at
    # one stamp share the close's quarter: one finding it all taken is REJECTED ("No market"), which fails the run.
    # Queue tracking stays off: on bars it never fills limits.
    "bar_adaptive_high_low_ordering": True,
    "fill_model": "MinuteFillModel",
    "prob_fill_on_limit": "0.0",
    "prob_slippage": "0.0",
    "liquidity_consumption": True,
    "queue_position": False,
    "trader_id": "R1-PORTFOLIO-001",
    "time_bars_timestamp_on_close": True,
    "time_bars_skip_first_non_full_bar": False,
    "validate_data_sequence": True,
    "max_order_submit_rate": MAX_ORDER_SUBMIT_RATE,
    "chunk_size": 50_000,
}


def execution_account(execution: str, margin_rates: tuple[str, str] | None,
                      starting_balance: str = ACCOUNT_CONTRACT["starting_balance_usdt"],
                      leverage: str = ACCOUNT_CONTRACT["default_leverage"]) -> AccountContract:
    """engine.execution_account: the account and matching terms of one execution environment, with the runner's
    starting balance and leverage. `quotes`: the exported quotes drive matching on the L1 book (bar execution off),
    the native liquidation is on with the standard margin model (maintenance = notional x the rate, not divided by
    leverage) and the instruments carry the (initial, maintenance) rates; `bars`: ACCOUNT_CONTRACT's terms."""
    account: AccountContract = {**ACCOUNT_CONTRACT, "starting_balance_usdt": starting_balance,
                                "default_leverage": leverage}
    if execution == "bars":
        return account
    assert execution == "quotes" and margin_rates is not None  # parse_configuration checked both
    # Quotes keep consumed liquidity off: #5209 switched and measured bars only.
    return {**account, "execution": "quotes", "bar_execution": False, "fill_model": "DefaultFillModel", "liquidation_enabled": True,
            "liquidity_consumption": False,
            "margin_model": "StandardMarginModel", "initial_margin_rate": margin_rates[0],
            "maintenance_margin_rate": margin_rates[1]}


# Refusals. Every code the runner raises (here, in engine.load, engine.run and engine.report) and
# engine.compare_reports raises is in REFUSALS; the auditor's finding codes are in engine.audit.FINDINGS.

REFUSALS: dict[str, str] = {
    "UNKNOWN_OPTION": "The command line holds an option the runner does not define, such as a strategy parameter.",
    "REPLAY_ARGUMENT_MISSING": "A replay lacks the strategy file, class, hash or output, or an option lacks its value.",
    "SYMBOL_DUPLICATE": "A contract appears twice in --symbols.",
    "HELD_RECOVERY_CHECK": "--held and --recovery-check together: a held cut's child cannot replay again.",
    "WINDOW_TIMEZONE_MISSING": "A window boundary has no Z or UTC offset.",
    "WINDOW_TIMESTAMP_INVALID": "A window boundary is not ISO-8601, has an offset with seconds or more than six "
                                "fractional digits.",
    "WINDOW_NOT_ALIGNED": "A window boundary is not on the execution bar grid.",
    "WINDOW_ORDER_INVALID": "The window does not satisfy start <= trade_start < end.",
    "UNIVERSE_FILE_INVALID": "The universe membership file is not JSON with a membership object of integer pairs.",
    "ENGINE_VERSION_UNAVAILABLE": "The image holds no engine distribution metadata.",
    "DEPENDENCY_LOCK_MISSING": "The image holds no dependency lock file.",
    "SOURCE_FILE_MISSING": "A runtime source file that is hashed into the identity is missing.",
    "EXECUTION_BINDING_MISMATCH": "The execution binding is not JSON, names another contract or another effective "
                                  "configuration than the runner resolves.",
    "MARKET_RECEIPT_MISMATCH": "An export receipt names another market day, window or bar timeframe.",
    "TERMS_APPROXIMATION_MISSING": "An export receipt lacks the historical-terms approximation mark.",
    "EPISODE_MAPPING_MISMATCH": "An export receipt lists no piece, or a piece's number or Catalog directory is not "
                                "its episode's.",
    "INSTRUMENT_NOT_UNIQUE": "An exported Catalog does not hold exactly one USDT instrument of the receipt's ID.",
    "CONTRACT_NAME_COLLISION": "Two contracts share a short name or strategy identifier.",
    "NO_ACTIVE_INSTRUMENT": "No contract's lifecycle intersects the input window.",
    "QUOTES_MISSING": "The quote environment is chosen but an active contract's export holds no quotes in some UTC "
                      "month of its trading window.",
    "TRADES_MISSING": "Trade ticks are exported but an active contract's export holds no trade in some UTC month of "
                      "its trading window.",
    "CACHE_WRITE": "A strategy called a cache write (add, purge, reset, dispose, snapshot); the native reports are "
                   "read from the cache.",
    "TRADES_NOT_SERVED": "A strategy subscribed to trades the run does not stream (no --trade-ticks, native "
                         "subscribe_trades, or paper trading); it would see none.",
    "SUBSCRIPTION_OUTSIDE_CONTRACT": "A strategy subscribed to data no run serves (quotes, books, subscribe_index_prices, "
                                     "option data, a native type through subscribe_data, the Binance client's own custom data "
                                     "other than a subscribed kline's BinanceBar, or bars "
                                     "other than Binance's LAST klines, 1-MINUTE or a period "
                                     "WARMUP declares, as -LAST-EXTERNAL; anything of a contract the run does not hold; a "
                                     "custom type nobody publishes, or one a run streams with more than the metadata instrument_id).",
    "ORDER_RULE": "A strategy's order command broke the order rules of engine.order_rules; it was not sent.",
    "METRICS_MISSING": "--metrics is given but some UTC month of an active contract's trading window is not imported. Days "
                       "without rows in an imported month are a limitation of the result. So are those of a month in which the contract, "
                       "no member, did not trade by its stored minutes, or that ends before its first stored minute.",
    "METRICS_NOT_SERVED": "A strategy subscribed to metrics the run does not stream (no --metrics, or a contract "
                          "outside the run); it would see none.",
    "PREMIUM_INDEX_MISSING": "--premium-index is given but some UTC month of an active contract's trading window is not "
                             "imported. Days without rows in an imported month are a limitation of the result.",
    "PREMIUM_INDEX_NOT_SERVED": "A strategy subscribed to the premium index in a run that does not stream it (no "
                                "--premium-index, or a contract outside the run); it would see none.",
    "INDEX_PRICE_MISSING": "--index-price is given but some UTC month of an active contract's trading window is not "
                           "imported. Days without rows in an imported month are a limitation of the result.",
    "INDEX_PRICE_NOT_SERVED": "A strategy subscribed to the index price in a run that does not stream it (no "
                              "--index-price, or a contract outside the run); it would see none.",
    "KLINE_FLOW_MISSING": "The market does not hold the trade count, quote volume and taker buys of a contract's period to "
                          "the last kline a source reads in a UTC month (its warm-up's, or in the window): they are still "
                          "to be imported. Single klines without them are a limitation of the result.",
    "KLINE_FLOW_NOT_SERVED": "A strategy subscribed to klines' trades and taker buys (BinanceBar), or reads their "
                             "history (on_historical_data), in a run that does not stream them (no --kline-flow, or a "
                             "contract outside the run); it would see none.",
    "SOURCE_SHUTDOWN": "A source called shutdown_system: the replay stopped feeding there and is not a result; the "
                       "message names the source's reason.",
    "DATA_COUNT_MISMATCH": "The engine consumed another number of events than the export receipts hold.",
    "LIFECYCLE_NATIVE_COUNT_INVALID": "A native lifecycle count is not a nonnegative integer, or an instance repeats.",
    "LIFECYCLE_BUNDLE_MISSING": "The summary counts lifecycle events but the inputs name no lifecycle bundle.",
    "LIFECYCLE_COVERAGE_MISMATCH": "The coverage receipt's format, window or market day differs from the summary.",
    "LIFECYCLE_COUNT_MISMATCH": "Receipt, episode and native lifecycle counts disagree.",
    "LIFECYCLE_EVENT_INVALID": "A lifecycle event is not a native event, has inconsistent clocks or an invalid close.",
    "LIFECYCLE_DUPLICATE_EVENT": "A lifecycle event of one type, instance and time appears twice.",
    # engine.load_strategy
    "SOURCE_UNREADABLE": "A file the runner reads (the strategy source, universe or execution binding) is not a "
                         "regular file, is a link or cannot be read.",
    "CONTENT_HASH_INVALID": "The expected content hash is not 64 lowercase hexadecimal characters.",
    "CONTENT_HASH_MISMATCH": "The source bytes' SHA-256 differs from the expected content hash.",
    "SOURCE_REACH": "The source imports beyond the standard computation modules and the native strategy API, "
                    "executes or reads attributes by name, introspects dunders or frames, or assigns to an "
                    "imported object, or defines __new__ or names StrategyConfig (the runner allocates and configures the "
                    "strategy), or reaches the cache, clock, order factory or shutdown through super() or a strategy class.",
    "SOURCE_EXECUTION_FAILED": "Executing the source as its own module raised.",
    "ENTRY_CLASS_INVALID": "The entry class is not one identifier declared in the source as a native Strategy.",
    "HOOK_MISSING": "replay_diagnostics or replay_integrity_findings is not callable.",
    "WARMUP_INVALID": "WARMUP is not a dict from Binance kline periods (1, 3, 5, 15, 30 minutes; 1, 2, 4, 6, 8, 12 "
                      "hours; 1 day) to whole numbers of bars, and FUNDING to a whole number of settlements.",
    "CALLBACK_UNKNOWN": "The source defines an on_... method that no run calls and the source never does.",
    "DECLARATION_UNKNOWN": "A name near WARMUP or METRICS, or one of them at module level or set on self, that nothing reads.",
    "METRICS_INVALID": "METRICS is not one of the rhythms of open interest and long/short ratios (5-MINUTE, 1-HOUR).",
    "METRICS_OVER_LIMIT": "Paper or Live: the source follows the open interest and ratios of more contracts than Binance's "
                          "1 000 requests in 5 minutes serve in its rhythm with room to read missing ones again (200 every five minutes, 700 every hour).",
    "STOP_LOSS_REQUIRED": "The source declares USES_STOP_LOSS other than True; every source protects its positions "
                          "with a stop.",
    "ON_STOP_DEFINED": "A source class defines on_stop; the runner ends every run itself.",
    # engine.strategy.require_source_config
    "SOURCE_CONFIG": "The constructed source no longer has the configuration the runner allocated it with: its "
                     "__init__ passed one to the native Strategy.__init__.",
    "ENVIRONMENT_DECLARED": "The source declares QUOTE_EXECUTION or a margin rate; the execution environment is the "
                            "runner's --execution, --initial-margin and --maintenance-margin, never the source's.",
    "MARGIN_RATES_INVALID": "--execution quotes needs --initial-margin and --maintenance-margin as decimal strings with "
                            "0 < maintenance <= initial < 1; --execution bars takes none (the instrument's rates).",
    # engine.warmup, engine.history and engine.mark_timestamps
    "WARMUP_NOT_ADJACENT": "A declared WARMUP history is not its number of adjacent bars, the last 1 ms before the "
                           "start's bucket of its period, or Paper's or Live's first minute does not follow the start.",
    "KLINE_INTERVAL_NOT_HELD": "A declared WARMUP period has no Binance kline in the export: the market does not hold "
                               "that interval for the contract (market import-klines).",
    "WARMUP_INSUFFICIENT": "No contract's declared WARMUP history is adjacent at any start in the window, or Binance's "
                           "klines or funding-rate history hold too little of it for a Paper or Live start.",
    "WARMUP_TIMEOUT": "Paper or Live could not fetch or deliver the declared WARMUP history within 55 "
                      "seconds of the start (45 when the first minute ends an hour, or not all it needs could be "
                      "subscribed before it), or before the first live bar.",
    "EXPORT_MARKS_UNREADABLE": "An exported MARK file is missing, damaged or has no ts_event column.",
    # engine.configure_strategy
    "STRATEGY_CONSTRUCTION_FAILED": "The source's entry class raised while it was constructed.",
    # engine.write_native_reports, engine.write_order_events, engine.summary_statistics and engine.diagnostics
    "NATIVE_ACCOUNT_MISSING": "The portfolio holds no account of the venue.",
    "EQUITY_SNAPSHOT_UNAVAILABLE": "The final equity snapshot is missing, stale, unpriced or not in USDT.",
    "GTD_DEADLINE_MISSING": "A GTD order has no expiry time in the cache, or the cache lacks the order.",
    "SELF_CHECK_FINDINGS_INVALID": "replay_integrity_findings returned something other than nonempty strings.",
    "DIAGNOSTICS_NOT_DICT": "replay_diagnostics returned something other than a dict.",
    "DIAGNOSTICS_RESERVED_KEY": "replay_diagnostics used a native report fact's key.",
    "DIAGNOSTICS_NOT_JSON": "replay_diagnostics returned a value JSON cannot hold.",
    "ORDER_WITHOUT_EVENTS": "A cached order has no native event.",
    "NON_FINITE_EVENT_FIELD": "A native order event holds NaN or infinity, which JSON cannot hold unchanged.",
    "TRADING_WINDOW_EMPTY": "The trading window does not end after it starts.",
    "STARTING_BALANCE_NOT_POSITIVE": "The starting balance is not positive.",
    "LEVERAGE_INVALID": "--leverage is not an integer from 1 to 125 (Binance's range).",
    # engine.compare_reports
    "REPORT_DIR_MISSING": "A report directory to compare is missing or lacks a table file or summary.json.",
    "REPORT_TABLE_UNREADABLE": "A table to compare does not parse or lacks its business keys, or a summary lacks the "
                               "engine version or the account metrics.",
    "SAME_REPORT_DIRECTORY": "The reference and candidate are the same report directory.",
    # engine.paper (paper trading on live public data; see its module docstring)
    "PAPER_CREDENTIALS_PRESENT": "An exchange credential variable is in the paper runner's environment; it starts "
                                 "only with an allowlisted one.",
    "PAPER_NOT_IN_UNIVERSE": "A paper run's contract is not in the universe at its input start.",
    "PAPER_RECOVERY_UNAVAILABLE": "Paper has no consistent native checkpoint or cannot safely continue it; the "
                                  "original run is retained instead of starting a new account.",
    "RECOVERY_DIVERGES": "A replay recovered as Paper recovers it (engine.recovery) made other decisions than the "
                         "uninterrupted replay, or its instances did not start again. Instances that act on state they "
                         "share on the bar that writes it can differ here without a restart too: Nautilus calls one "
                         "bar's subscribers in random order.",
    "RECOVERY_UNSUPPORTED": "A source that declares Paper recovery sets a timer, or has other subscriptions than "
                            "the fixed ones a Paper checkpoint can hold, so Paper could never resume it.",
    "RECOVERY_UNCHECKED": "A recovery check recovered nothing: its window had no cut after an instance started, or the "
                          "market lacks klines of a history the source declares, up to the cut.",
    # engine.main
    "NATIVE_EXECUTION_FAILED": "A strategy constructor or callback raised during the replay.",
    "INTEGRITY_FINDINGS": "The summary's integrity findings are not empty.",
}

class Refusal(ValueError):
    """A catalogued runner refusal; its text starts with the code."""

    def __init__(self, code: str, message: str):
        REFUSALS[code]  # an uncatalogued code is a KeyError
        super().__init__(f"{code}: {message}")
        self.code = code


# Window

@dataclass(frozen=True)
class Window:
    """[start, trade_start) warm-up and [trade_start, end) trading, as UTC nanoseconds and Z strings."""
    start_ns: int
    trade_start_ns: int
    end_ns: int
    start: str
    trade_start: str
    end: str


def utc_datetime(value: str) -> datetime:
    """Parse an explicit ISO-8601 timezone without consulting the host timezone."""
    try:
        if re.search(r"[+-]\d{2}(?::?\d{2})?(?::?\d{2})?[.,]\d+$", value):
            raise Refusal("WINDOW_TIMESTAMP_INVALID", "fractional UTC offsets are unsupported")
        if any(len(fraction) > 6 for fraction in re.findall(r"[.,](\d+)", value)):
            raise Refusal("WINDOW_TIMESTAMP_INVALID", "time precision must not exceed six fractional digits")
        parsed = datetime.fromisoformat(value)
    except Refusal:
        raise
    except (TypeError, ValueError) as exc:
        raise Refusal("WINDOW_TIMESTAMP_INVALID",
                      f"{value!r} is not an ISO-8601 datetime with explicit Z or UTC offset") from exc
    offset = parsed.utcoffset()
    if parsed.tzinfo is None or offset is None:
        raise Refusal("WINDOW_TIMEZONE_MISSING", f"{value!r} must include explicit Z or UTC offset")
    if offset.seconds % 60 or offset.microseconds:
        raise Refusal("WINDOW_TIMESTAMP_INVALID", f"{value!r} has an offset with seconds")
    try:
        return parsed.astimezone(UTC)
    except OverflowError as exc:
        raise Refusal("WINDOW_TIMESTAMP_INVALID", f"{value!r} is outside the representable UTC range") from exc


def ns(value: str) -> int:
    elapsed = utc_datetime(value) - datetime(1970, 1, 1, tzinfo=UTC)
    return ((elapsed.days * 86400 + elapsed.seconds) * 1_000_000 + elapsed.microseconds) * 1000


def utc_text(value_ns: int) -> str:
    """The Z-terminated text of a whole-second UTC instant."""
    return datetime.fromtimestamp(value_ns // 1_000_000_000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_window(start: str, trade_start: str | None, end: str) -> Window:
    """engine.parse_window: explicit UTC boundaries on the execution bar grid, start <= trade_start < end."""
    values = {"start": ns(start), "end": ns(end)}
    values["trade_start"] = ns(trade_start) if trade_start is not None else values["start"]
    step = EXECUTION_BAR_MINUTES * MINUTE_NS
    for name, value in values.items():
        if value % step:
            raise Refusal("WINDOW_NOT_ALIGNED", f"--{name.replace('_', '-')} is not on the "
                                                f"{EXECUTION_BAR_MINUTES}-minute grid")
    if not values["start"] <= values["trade_start"] < values["end"]:
        raise Refusal("WINDOW_ORDER_INVALID", "the window needs start <= trade-start < end")
    return Window(values["start"], values["trade_start"], values["end"], utc_text(values["start"]),
                  utc_text(values["trade_start"]), utc_text(values["end"]))


# Arguments

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        code = "UNKNOWN_OPTION" if "unrecognized arguments" in message else "REPLAY_ARGUMENT_MISSING"
        raise Refusal(code, message)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--describe", action="store_true", help="print the runtime identity and resolved configuration")
    strategy = parser.add_argument_group("strategy reference")
    strategy.add_argument("--strategy-file", type=Path)
    strategy.add_argument("--strategy-class")
    strategy.add_argument("--strategy-sha256")
    strategy.add_argument("--execution-binding", type=Path)
    inputs = parser.add_argument_group("inputs: one market day exported per contract (market.export)")
    inputs.add_argument("--market-root", type=Path, required=True, help="directory of per-contract Catalogs")
    inputs.add_argument("--market-day", required=True, help="the market day (YYYY-MM-DD) they were exported from")
    inputs.add_argument("--universe", type=Path, help="universe membership JSON handed to every strategy")
    inputs.add_argument("--symbols", nargs="+", required=True, help="Binance symbols, e.g. BTCUSDT")
    for track in TRACKS.values():
        if track.flag:
            inputs.add_argument(track.flag, action="append_const", const=track.name, dest="tracks",
                                help=f"the export holds every active contract's {track.name} over its trading window (custom "
                                     f"data; else {track.code}_MISSING); not part of the effective configuration, the "
                                     "export receipts count it")
    inputs.add_argument("--held", type=Path,
                        help="a held replay's instructions (engine.held): stay at each cut for the next day's export; "
                             "not part of the effective configuration")
    inputs.add_argument("--recovery-check", action="store_true",
                        help="replay again with a simulated Paper recovery at each cut and refuse a source whose "
                             "orders differ (engine.recovery); not part of the effective configuration")
    window = parser.add_argument_group("window")
    window.add_argument("--start", required=True, help="ISO-8601 datetime with explicit Z or UTC offset")
    window.add_argument("--end", required=True, help="ISO-8601 datetime with explicit Z or UTC offset")
    window.add_argument("--trade-start", help="ISO-8601 datetime with explicit Z or UTC offset")
    environment = parser.add_argument_group("execution environment (part of the effective configuration)")
    environment.add_argument("--execution", choices=EXECUTIONS, default="bars",
                             help="bars: one-minute execution bars; quotes: exported best bid/ask quotes drive "
                                  "matching and the native liquidation")
    environment.add_argument("--initial-margin", help="quotes only: the instruments' initial margin rate, e.g. 0.05")
    environment.add_argument("--maintenance-margin", help="quotes only: the maintenance margin rate, e.g. 0.025")
    environment.add_argument("--starting-balance", default=ACCOUNT_CONTRACT["starting_balance_usdt"],
                             help="the account's starting balance in USDT, a positive decimal (default %(default)s)")
    environment.add_argument("--leverage", default=ACCOUNT_CONTRACT["default_leverage"],
                             help="the account's leverage, an integer from 1 to 125 (default %(default)s)")
    parser.add_argument("--output", type=Path)
    return parser


@dataclass(frozen=True)
class RunnerConfiguration:
    describe: bool
    strategy_file: Path | None
    strategy_class: str | None
    strategy_sha256: str | None
    execution_binding: Path | None
    market_root: Path
    market_day: str
    universe_path: Path | None
    symbols: tuple[str, ...]
    window: Window
    output: Path | None
    execution: str = "bars"
    margin_rates: tuple[str, str] | None = None  # (initial, maintenance) decimal strings, quotes only
    starting_balance: str = ACCOUNT_CONTRACT["starting_balance_usdt"]  # canonical decimal text
    leverage: str = ACCOUNT_CONTRACT["default_leverage"]  # canonical integer text
    recovery_check: bool = False
    held: Path | None = None
    tracks: tuple[str, ...] = ()  # the engine.tracks.TRACKS its flags require


def starting_balance_of(text: str) -> str:
    """The starting balance as canonical decimal text ("100000", "100.5"): a positive finite decimal."""
    try:
        value = Decimal(text)
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite() or value <= 0:
        raise Refusal("STARTING_BALANCE_NOT_POSITIVE", f"--starting-balance must be a positive decimal, got {text!r}")
    return format(value.normalize(), "f")


def is_leverage(value: object) -> bool:
    """Whether `value` is a leverage as canonical integer text ("3"): an integer from 1 to 125, Binance's range. The
    one definition: the runners, Paper and the Live control each wrap it in their own refusal."""
    return isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,2}", value) is not None and int(value) <= 125


def leverage_of(text: str) -> str:
    """The leverage as canonical integer text ("3"): an integer from 1 to 125, Binance's range."""
    if not is_leverage(text):
        raise Refusal("LEVERAGE_INVALID", f"--leverage must be an integer from 1 to 125, got {text!r}")
    return text


def margin_rates_of(execution: str, initial: str | None, maintenance: str | None) -> tuple[str, str] | None:
    """The (initial, maintenance) rates of the quote environment, decimal strings with 0 < maintenance <= initial
    < 1 (the Binance bracket of the strategy's largest position); None for bars, which take none."""
    if execution == "bars":
        if initial is not None or maintenance is not None:
            raise Refusal("MARGIN_RATES_INVALID", "--execution bars takes no margin rates: its account contract fixes both at 1")
        return None
    values = []
    for name, text in (("--initial-margin", initial), ("--maintenance-margin", maintenance)):
        try:
            value = Decimal(text) if text is not None else None
        except InvalidOperation:
            value = None
        if value is None or not value.is_finite() or not 0 < value < 1:
            raise Refusal("MARGIN_RATES_INVALID", f"{name} must be a decimal in (0, 1), got {text!r}")
        values.append(value)
    if values[1] > values[0]:
        raise Refusal("MARGIN_RATES_INVALID", "--maintenance-margin must not exceed --initial-margin")
    return format(values[0], "f"), format(values[1], "f")


def parse_configuration(argv: list[str] | None = None) -> RunnerConfiguration:
    """engine.parse_configuration: the runner's inputs, without executing source or opening data."""
    args = build_parser().parse_args(argv)
    if not args.describe:
        missing = [option for option in ("strategy_file", "strategy_class", "strategy_sha256", "output")
                   if getattr(args, option) is None]
        if missing:
            raise Refusal("REPLAY_ARGUMENT_MISSING",
                          "a replay needs " + ", ".join("--" + name.replace("_", "-") for name in missing))
    window = parse_window(args.start, args.trade_start, args.end)
    if len(args.symbols) != len(set(args.symbols)):
        raise Refusal("SYMBOL_DUPLICATE", "--symbols must be unique")
    if args.held is not None and args.recovery_check:  # the check disposes of the engine, a forked child must not
        raise Refusal("HELD_RECOVERY_CHECK", "a held replay (--held) takes no --recovery-check")
    return RunnerConfiguration(args.describe, args.strategy_file, args.strategy_class, args.strategy_sha256,
                               args.execution_binding, args.market_root, args.market_day,
                               args.universe, tuple(args.symbols), window, args.output, args.execution,
                               margin_rates_of(args.execution, args.initial_margin, args.maintenance_margin),
                               starting_balance_of(args.starting_balance), leverage_of(args.leverage),
                               args.recovery_check, args.held, tuple(dict.fromkeys(args.tracks or ())))


def read_regular_file(path: Path) -> bytes:
    """Read through one descriptor; never follow a symlink at the file boundary. Besides the strategy source it
    reads the universe file, the execution binding and Live's records, so its refusal names the path."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise Refusal("SOURCE_UNREADABLE", f"not a regular file: {path}")
        descriptor = os.open(path, flags)
    except OSError as error:
        raise Refusal("SOURCE_UNREADABLE", f"cannot read {path}: {error}") from error
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise Refusal("SOURCE_UNREADABLE", f"not a regular file: {path}")
        return stream.read()


def month_end_ns(at_ns: int) -> int:
    """The first instant of the UTC month after the one holding `at_ns`."""
    moment = datetime.fromtimestamp(at_ns // 10**9, UTC)
    following = date(moment.year + moment.month // 12, moment.month % 12 + 1, 1)
    return int(datetime(following.year, following.month, 1, tzinfo=UTC).timestamp()) * 10**9


def read_universe(universe_path: Path | None, symbols: list[str]) -> dict[str, tuple[tuple[int, int], ...]]:
    """engine.config.read_universe: each contract's membership as [start_ns, end_ns) intervals (empty without a file)."""
    if universe_path is None:
        return {symbol: () for symbol in symbols}
    try:
        value = json.loads(read_regular_file(universe_path))
        if not isinstance(value, dict) or not isinstance(value.get("membership"), dict):
            raise ValueError("the file holds no membership object")
        found = {}
        for symbol in symbols:
            intervals = value["membership"].get(symbol, [])
            if not isinstance(intervals, list) or any(
                    not isinstance(pair, list) or len(pair) != 2 or any(type(item) is not int for item in pair)
                    for pair in intervals):
                raise ValueError(f"the membership of {symbol} is not a list of integer pairs")
            found[symbol] = tuple((a, b) for a, b in intervals)
        return found
    except (ValueError, UnicodeDecodeError) as exc:
        raise Refusal("UNIVERSE_FILE_INVALID", f"{universe_path}: {exc}") from exc


def sync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(path: Path, data: bytes, mode: int | None = None) -> None:
    """Replace `path` with `data` durably: written and synced beside it, renamed over it, the directory synced. Every
    engine record file is written this way; `mode` (e.g. 0o600 for Live's private records) is set before the rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    try:
        with partial.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(partial, mode)
        os.replace(partial, path)
        sync_directory(path.parent)
    finally:
        partial.unlink(missing_ok=True)


@dataclass(frozen=True)
class EffectiveConfiguration:
    values: dict
    digest: str


HOST_PATH_KEYS = ("market_root", "universe_path")
# The execution binding the replay entry writes and execution_metadata checks.
EXECUTION_BINDING_FIELDS = frozenset({"runtime_identity", "effective_config", "effective_config_sha256"})


def key_difference(found, required) -> str:
    """'missing a, b; extra c': how a key set differs from the required one."""
    missing, extra = sorted(set(required) - set(found)), sorted(set(found) - set(required))
    return "; ".join([*([f"missing {', '.join(missing)}"] if missing else []),
                      *([f"extra {', '.join(extra)}"] if extra else [])])


def config_sha256(values: dict) -> str:
    """The digest of the values without their host paths (canonical JSON)."""
    hashed = {key: value for key, value in values.items() if key not in HOST_PATH_KEYS}
    encoded = json.dumps(hashed, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def effective_configuration(config: RunnerConfiguration) -> EffectiveConfiguration:
    """engine.effective_configuration: what the runner resolves, comparable between host and image."""
    universe = config.universe_path
    values = {
        "runtime_contract": RUNTIME_CONTRACT,
        "execution_bar_minutes": EXECUTION_BAR_MINUTES,
        "market_root": str(config.market_root),
        "market_day": config.market_day,
        "universe_path": str(universe) if universe is not None else None,
        "universe_sha256": hashlib.sha256(read_regular_file(universe)).hexdigest() if universe is not None else None,
        "symbols": list(config.symbols),
        "start": config.window.start,
        "trade_start": config.window.trade_start,
        "end": config.window.end,
        "account": execution_account(config.execution, config.margin_rates, config.starting_balance, config.leverage),
    }
    return EffectiveConfiguration(values, config_sha256(values))


def runtime_source_metadata() -> dict:
    """The runtime source files' hashes, independent of any strategy revision."""
    return {
        "source_files_sha256": {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
                                for path in RUNTIME_SOURCE_PATHS},
    }


def runtime_lock(lock: bytes) -> dict:
    """`uv.lock` as the images install it (`uv sync --no-dev`): its `requires-python` and the package entries the
    project's runtime dependencies reach, each with what it needs (an extra's dependencies included, markers kept),
    without the project's own version, which only a release changes. The dev group (ruff, mypy, type stubs) and
    what only it reaches are left out: no image installs them and no replay reads them."""
    data = tomllib.loads(lock.decode())
    packages = data.get("package", [])
    project = next(package for package in packages if package.get("source") == {"editable": "."})
    found: dict[tuple, dict] = {}
    pending = [{key: value for key, value in project.items() if key not in ("version", "dev-dependencies", "metadata")}]
    while pending:
        package = pending.pop()
        key = (package["name"], package.get("version"))
        if key in found:
            continue
        found[key] = package
        needs = list(package.get("dependencies", []))
        for dependency in needs:
            for extra in dependency.get("extra", []):
                needs += [item for item in _locked(packages, dependency).get("optional-dependencies", {})
                          .get(extra, []) if item not in needs]
        pending += [_locked(packages, dependency) for dependency in needs]
    return {"requires-python": data.get("requires-python"),
            "package": [found[key] for key in sorted(found, key=lambda key: (key[0], str(key[1])))]}


def _locked(packages: list[dict], dependency: dict) -> dict:
    """The one package entry a dependency names (by its version too when the lock pins several)."""
    named = [package for package in packages if package["name"] == dependency["name"]
             and dependency.get("version", package.get("version")) == package.get("version")]
    if len(named) != 1:
        raise ValueError(f"uv.lock names {len(named)} packages for {dependency['name']}")
    return named[0]


def dependency_lock_sha256(lock: bytes) -> str:
    """The hash of `uv.lock`'s runtime pins (runtime_lock), serialized canonically."""
    return hashlib.sha256(json.dumps(runtime_lock(lock), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def describe(config: RunnerConfiguration) -> dict:
    """engine.describe: the executing image's runtime code and the configuration it would resolve."""
    try:
        engine_version = importlib.metadata.version("nautilus_trader")
    except importlib.metadata.PackageNotFoundError as exc:
        raise Refusal("ENGINE_VERSION_UNAVAILABLE", "no nautilus_trader distribution metadata") from exc
    lock = ROOT / "uv.lock"
    if not lock.is_file():
        raise Refusal("DEPENDENCY_LOCK_MISSING", f"{lock} is missing")
    missing = [path for path in (*RUNTIME_SOURCE_PATHS, AUDIT_PATH) if not (ROOT / path).is_file()]
    if missing:
        raise Refusal("SOURCE_FILE_MISSING", ", ".join(missing))
    metadata = runtime_source_metadata()
    effective = effective_configuration(config)
    return {
        "runtime_contract": RUNTIME_CONTRACT,
        "engine_version": engine_version,
        "python_version": sys.version.split()[0],
        "dependency_lock_sha256": dependency_lock_sha256(lock.read_bytes()),
        "source_files_sha256": metadata["source_files_sha256"],
        "audit_source_sha256": hashlib.sha256((ROOT / AUDIT_PATH).read_bytes()).hexdigest(),
        "effective_config": effective.values,
        "effective_config_sha256": effective.digest,
    }


def execution_metadata(config) -> dict:
    """The execution binding checked against the configuration this runner resolves itself."""
    if config.execution_binding is None:
        return {}
    try:
        binding = json.loads(read_regular_file(config.execution_binding))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        raise Refusal("EXECUTION_BINDING_MISMATCH",
                      f"the execution binding is unreadable or not JSON: {error}") from error
    if not isinstance(binding, dict) or set(binding) != EXECUTION_BINDING_FIELDS:
        found = key_difference(binding, EXECUTION_BINDING_FIELDS) if isinstance(binding, dict) else \
            f"it is a {type(binding).__name__}, not an object"
        raise Refusal("EXECUTION_BINDING_MISMATCH", "the execution binding must hold exactly the runtime and "
                                                    f"effective configuration: {found}")
    effective = effective_configuration(config)
    stated = binding["effective_config"]
    if stated != effective.values or binding["effective_config_sha256"] != effective.digest:
        differing = (sorted(key for key in set(stated) | set(effective.values)
                            if stated.get(key) != effective.values.get(key))
                     if isinstance(stated, dict) else ["effective_config"])
        raise Refusal("EXECUTION_BINDING_MISMATCH", "the execution binding differs from the resolved runner "
                                                    "configuration in " + (", ".join(differing) or
                                                                           "effective_config_sha256"))
    identity = binding["runtime_identity"]
    if not isinstance(identity, dict) or identity.get("runtime_contract") != RUNTIME_CONTRACT:
        named = identity.get("runtime_contract") if isinstance(identity, dict) else None
        raise Refusal("EXECUTION_BINDING_MISMATCH", f"the execution binding names runtime contract {named!r}, the "
                                                    f"runner is {RUNTIME_CONTRACT}")
    return {"runtime_identity": identity, "effective_config_sha256": effective.digest}
