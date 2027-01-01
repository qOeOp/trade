"""Shared native strategy construction and evidence boundaries for Replay, Paper and Live.

This module owns the existing process-local source registry and failure receipts.
It does not own execution, scheduling, orders, positions, or mode-specific inputs.
"""

from __future__ import annotations

import functools
import json
import re
import traceback
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from nautilus_trader import model
from nautilus_trader.adapters import binance
from nautilus_trader.model import CustomData, DataType, InstrumentId, OmsType, StrategyId
from nautilus_trader.trading import Strategy, StrategyConfig

from engine import flow, history, index_klines, order_rules
from engine.config import MetricsRhythm, Refusal, atomic
from engine.load import LoadedStrategy, catalog_files, file_bounds, termination
from engine.tracks import TRACKS


STRATEGIES: dict[str, Strategy] = {}


# The metrics a source receives, the same row in the three modes (engine.run streams it, engine.metrics reads it).

@dataclass(frozen=True)
class Metrics:
    """engine.Metrics: one row, of five minutes, of Binance open interest and long/short ratios, the payload of
    metrics_data_type, at the values Binance's public REST shows (the export receipt's metrics_rule). sum_open_interest
    is in the base asset; a ratio Binance left empty is None. ts_event is REST's timestamp, the instant
    the row describes (the archive's create_time); ts_init is when the run delivers it, 10 min after ts_event, or 20 to a source
    that declares METRICS = "1-HOUR" (engine.config.METRICS_RHYTHMS)."""

    instrument_id: InstrumentId
    sum_open_interest: Decimal
    count_toptrader_long_short_ratio: Decimal | None
    sum_toptrader_long_short_ratio: Decimal | None
    count_long_short_ratio: Decimal | None
    ts_event: int
    ts_init: int


def metrics_data_type(instrument_id) -> DataType:
    """engine.metrics_data_type: the custom data type an exported metrics row of the contract reaches a strategy
    as, a Metrics in CustomData.data: subscribe_data(DataType("Metrics", metadata={"instrument_id":
    str(instrument_id)})), then on_data. A replay streams it only with --metrics; Paper and Live read it from REST
    (engine.metrics)."""
    return DataType("Metrics", metadata={"instrument_id": str(instrument_id)})


METRICS_BATCH = 288  # rows read at a time: one day of a contract


def metrics_events(row: dict, rhythm: MetricsRhythm, end: int):
    """The exported metrics of one contract its source's `rhythm` delivers before `end`, in ts_init order, lazily, file by
    file."""
    import pyarrow.parquet as parquet
    data_type, instrument_id = metrics_data_type(row["instrument_id"]), row["instrument_id"]
    files = [(bounds, path) for path in catalog_files(row, "Metrics") if (bounds := file_bounds(path)) is not None]
    for _, path in sorted(files):
        for batch in parquet.ParquetFile(path).iter_batches(batch_size=METRICS_BATCH):
            for item in batch.to_pylist():
                due = item["ts_event"] + rhythm.visible_ns
                if rhythm.takes(item["ts_event"]) and due < end:
                    yield CustomData(data_type, Metrics(instrument_id, **item | {"ts_init": due}))


def metrics_held(rows: list[dict], rhythm: MetricsRhythm, end: int) -> int:
    """How many exported metrics rows `rhythm` delivers before `end`, from the files' ts_event alone: no receipt counts
    them."""
    import pyarrow.compute as compute
    import pyarrow.parquet as parquet
    found = 0
    for path in (path for row in rows if "metrics" in row["counts"] for path in catalog_files(row, "Metrics")):
        for batch in parquet.ParquetFile(path).iter_batches(columns=["ts_event"]):
            stamps = batch.column(0).filter(compute.less(batch.column(0), end - rhythm.visible_ns)).to_numpy()
            found += int((stamps % rhythm.period_ns == rhythm.offset_ns).sum())
    return found


def fed(data) -> str | None:
    """The name, in a run's records, of the kind of row Paper and Live read from REST for a source (engine.feed) that `data` is:
    metrics or one of engine.index_klines.SERIES; None for any other data."""
    row = getattr(data, "data", None)
    if isinstance(row, index_klines.IndexClose):
        return index_klines.TYPES[data.data_type.type_name].name
    return "metrics" if isinstance(row, Metrics) else None


# What a source may subscribe to (docs/plans/r1-runtime-contract-20261110.zh.md, 4): Binance's LAST klines, one-minute
# and of each period its WARMUP declares, as EXTERNAL bars (docs/plans/venue-klines-20261208.zh.md), MARK, funding, instrument status and close, and the
# custom trades and metrics a replay streams. Quotes, books, native index prices, option data and native trades exist in
# none of replay, Paper and Live alike, nor do instrument updates, signals, topics or socket states a source
# could act on, so the run is refused once the current chunk (replay) or tick (Paper) ends,
# or at once (Live). Trades and metrics reach a strategy only as custom data (trade_data_type, metrics_data_type) of
# a contract the run serves them for: in a replay, one whose export counts them (the entry's --trade-ticks or
# --metrics); in Paper and Live, metrics of every contract of the run, read from REST (engine.feed), and no
# trades. An index kline's closes (engine.index_klines) likewise, each series by its own flag. A kline's trades, quote volume and taker buys (engine.flow) follow their own kline: a source subscribes to them
# after that kline, in a replay with --kline-flow and in Paper and Live always.
NOT_SERVED = {track.type_name: f"{track.code}_NOT_SERVED" for track in TRACKS.values() if track.name != "quote"}
SERVED: dict[str, set[str]] = {kind: set() for kind in NOT_SERVED}  # the instrument IDs this run streams it for
# Nautilus's market data types (QuoteTick, Bar), which no run gives a source as custom data: subscribe_data would accept
# one's name and give nothing (#6436).
NATIVE = {name for name in (*dir(model.NautilusDataType), "OrderBookDeltas")
          if hasattr(getattr(model, name, None), "ts_init")} - set(NOT_SERVED)
OUTSIDE = "SUBSCRIPTION_OUTSIDE_CONTRACT"
MINUTE_LEVEL = "MinuteLevel"  # the replay's own custom data for its fill model (engine.fill), ahead of its bar
BREACHES: list[tuple[str, str]] = []  # (refusal code, what the source did)
KLINE_BARS = re.compile(r"(?P<iid>.+?)-(?P<period>\d+-(MINUTE|HOUR|DAY))-LAST-EXTERNAL")
# The native subscriptions the contract serves as asked; Subscriptions checks bars and data itself and refuses
# native trades. Every other native subscribe_* and request_* of the installed Strategy is refused (_refused), so a
# Nautilus upgrade that adds one adds a refusal, not a gap. History arrives only through WARMUP (engine.warmup).
SERVED_SUBSCRIPTIONS = frozenset({"subscribe_mark_prices", "subscribe_funding_rates", "subscribe_instrument_status",
                                  "subscribe_instrument_close"})
# Per strategy ID: the periods its WARMUP declares (engine.warmup), the Binance klines it may subscribe to.
DECLARED: dict[str, frozenset[str]] = {}
# The (strategy ID, contract) metrics subscriptions of the process, and the most contracts they held at a time.
METRICS_FOLLOWED: set[tuple[str, str]] = set()
METRICS_PEAK = [0]
METRICS_ENDS: dict[str, int] = {}  # a replay: when a contract that ends does; Paper and Live would follow it no more


def metrics_ends(rows: list[dict]) -> None:
    """Take the ends of the contracts of a replay's rows into METRICS_ENDS."""
    for row in rows:
        if row["episode"] and (end := termination(row["episode"])) is not None:
            METRICS_ENDS[str(row["instrument_id"])] = end


def contract_bar_type(bar_type, periods=frozenset()) -> bool:
    """Binance's one-minute LAST kline, or its LAST kline of one of `periods` (WARMUP's keys), as an EXTERNAL bar type."""
    found = KLINE_BARS.fullmatch(str(bar_type))
    return found is not None and (found["period"] == "1-MINUTE" or found["period"] in periods)


def declare(source, warmup) -> None:
    """Register the source's WARMUP periods under its native strategy ID, before its own code runs."""
    DECLARED[str(Strategy.strategy_id.__get__(source, type(source)))] = frozenset(period for period, _ in warmup)


def deferred_start(callbacks: dict) -> dict:
    """`callbacks` (guarded_callbacks) with the source's on_start, on_historical_bars, on_historical_funding_rates
    and on_historical_data moved aside to _source_on_start and so on, for the
    runner's own to call once its warm-up holds; _runner_reads_flow: whether the source has on_historical_data and
    on_data."""
    moved = dict(callbacks)
    moved["_runner_reads_flow"] = tuple(callable(callbacks.get(name)) for name in ("on_historical_data", "on_data"))
    for name in ("on_start", "on_historical_bars", "on_historical_funding_rates", "on_historical_data"):
        moved["_source_" + name] = moved.pop(name, getattr(Strategy, name))
    return moved


def _refused(name: str):
    def subscribe(self, *args, **kwargs):
        return self._runner_breach(OUTSIDE, f"{self.strategy_id}: {name} {args[0] if args else ''}; no run serves it"
                                   + ("; declare history in WARMUP" if name.startswith("request_") else
                                      "; subscribe_data IndexPrice gives one every 5 minutes" if name == "subscribe_index_prices" else ""))
    subscribe.__name__ = name
    return subscribe


def klines_of(source) -> dict[str, set[str]]:
    """The klines (`bars`) and the klines' trades and taker buys (`flows`) a source has subscribed, by bar type."""
    return source.__dict__.setdefault("_runner_klines", {"bars": set(), "flows": set()})


class Subscriptions:
    """Refuses every subscription outside the contract; the rest go on as asked. `_runner_breach(code, text)` is
    the runner's: it records (replay, Paper) or raises (Live)."""

    def _runner_breach(self, code: str, text: str):
        BREACHES.append((code, text))

    def _runner_absent(self, name: str, instrument_id) -> bool:
        """Whether the run does not hold `instrument_id`, a breach: nothing of it would ever come (#6911). Paper's and Live's
        contracts are all in SERVED: one delisted before a later start is the run's, though Nautilus loads no instrument of it. So is
        the plain ID of a ticker listed twice, which a replay holds as its pieces (`-E1`, `-E2`)."""
        cache, asked = self.cache, str(instrument_id)  # type: ignore[attr-defined]
        if (any(asked in ids for ids in SERVED.values()) or cache.instrument(instrument_id) is not None
                or any(f"{held.raw_symbol}-PERP.BINANCE" == asked for held in cache.instruments())):
            return False
        self._runner_breach(OUTSIDE, f"{self.strategy_id}: {name} of {instrument_id}, a contract this run does not hold")  # type: ignore[attr-defined]
        return True

    def subscribe_bars(self, bar_type, *args, **kwargs):
        identity = str(Strategy.strategy_id.__get__(self, type(self)))
        if not contract_bar_type(bar_type, DECLARED.get(identity, frozenset())):
            return self._runner_breach(OUTSIDE, f"{identity}: subscribe_bars {bar_type}; bars are Binance's LAST "
                                                "klines, 1-MINUTE or a period WARMUP declares, as -LAST-EXTERNAL")
        if self._runner_absent("subscribe_bars", bar_type.instrument_id):
            return None
        klines_of(self)["bars"].add(str(bar_type))
        return super().subscribe_bars(bar_type, *args, **kwargs)  # type: ignore[misc]

    def unsubscribe_bars(self, bar_type, *args, **kwargs):
        """A kline's trades and taker buys end with it."""
        klines_of(self)["bars"].discard(str(bar_type))
        if str(bar_type) in klines_of(self)["flows"]:
            self.unsubscribe_data(flow.data_type(bar_type))
        return super().unsubscribe_bars(bar_type, *args, **kwargs)  # type: ignore[misc]

    def subscribe_data(self, data_type, *args, **kwargs):
        kind = data_type.type_name
        if kind == flow.KIND:
            return self._runner_flow(str((data_type.metadata or {}).get("bar_type")))
        # The Binance client's own types (tickers, liquidations): Paper and Live only, never a replay.
        if kind == MINUTE_LEVEL or kind in NATIVE or hasattr(binance, kind):
            return self._runner_breach(OUTSIDE, f"{self.strategy_id}: subscribe_data {kind}; no run serves it as custom data")
        if kind in NOT_SERVED:
            served = (data_type.metadata or {}).get("instrument_id")
            if served not in SERVED[kind]:
                return self._runner_breach(NOT_SERVED[kind], f"{self.strategy_id}: subscribe_data {kind} for {served}, "
                                                             "which this run does not stream")
            if set(data_type.metadata) != {"instrument_id"} or data_type.identifier:
                return self._runner_breach(OUTSIDE, f"{self.strategy_id}: subscribe_data {kind} with metadata {data_type.metadata} and "
                                                    f"identifier {data_type.identifier}; it takes the metadata instrument_id alone")
            read = getattr(self, "_runner_kinds", {}).get(kind)  # Paper's and Live's (engine.feed.Feed)
            if kind == "Metrics":
                now = self.clock.timestamp_ns() if METRICS_ENDS else 0  # type: ignore[attr-defined]
                contracts = len({contract for _, contract in METRICS_FOLLOWED if METRICS_ENDS.get(contract, now + 1) > now} | {served})
                if read is not None and contracts > read.rhythm.contracts:
                    return self._runner_breach("METRICS_OVER_LIMIT", f"{self.strategy_id}: subscribe_data Metrics for "
                                               f"{served}, contract {contracts} of at most {read.rhythm.contracts}")
                METRICS_FOLLOWED.add((str(self.strategy_id), served))
                METRICS_PEAK[0] = max(METRICS_PEAK[0], contracts)
            if read is not None:
                return self._runner_follow(read, served)  # type: ignore[attr-defined]
        elif not getattr(self, "_runner_publishes", True):  # engine.load
            return self._runner_breach(OUTSIDE, f"{self.strategy_id}: subscribe_data {kind}; no run streams it and the source publishes none")
        return super().subscribe_data(data_type, *args, **kwargs)  # type: ignore[misc]

    def _runner_flow(self, bar_type: str):
        """A kline's trades, quote volume and taker buys (engine.flow), of a longer kline this source has subscribed."""
        identity, found = str(self.strategy_id), KLINE_BARS.fullmatch(bar_type)  # type: ignore[attr-defined]
        if found is None or found["period"] == "1-MINUTE" or bar_type not in klines_of(self)["bars"]:
            return self._runner_breach(OUTSIDE, f"{identity}: subscribe_data BinanceBar of {bar_type}; metadata bar_type "
                                                "names a kline longer than a minute the source has subscribed with "
                                                "subscribe_bars")
        if found["iid"] not in SERVED[flow.KIND]:
            return self._runner_breach(NOT_SERVED[flow.KIND], f"{identity}: subscribe_data BinanceBar of {bar_type}, which "
                                                              "this run does not stream")
        klines_of(self)["flows"].add(bar_type)
        return super().subscribe_data(flow.data_type(bar_type))  # type: ignore[misc]

    def unsubscribe_data(self, data_type, *args, **kwargs):
        if data_type.type_name == flow.KIND:
            bar_type = str((data_type.metadata or {}).get("bar_type"))
            if bar_type not in klines_of(self)["flows"]:
                return None
            klines_of(self)["flows"].discard(bar_type)
            return super().unsubscribe_data(flow.data_type(bar_type))  # type: ignore[misc]
        served = (data_type.metadata or {}).get("instrument_id")
        if data_type.type_name == "Metrics":
            METRICS_FOLLOWED.discard((str(self.strategy_id), served))
        if (read := getattr(self, "_runner_kinds", {}).get(data_type.type_name)) is not None:
            return self._runner_unfollow(read, served)  # type: ignore[attr-defined]
        return super().unsubscribe_data(data_type, *args, **kwargs)  # type: ignore[misc]

    def publish_data(self, data_type, *args, **kwargs):
        if data_type.type_name in (MINUTE_LEVEL, flow.KIND):
            return self._runner_breach(OUTSIDE, f"{self.strategy_id}: publish_data {data_type.type_name}, the runner's own")
        return super().publish_data(data_type, *args, **kwargs)  # type: ignore[misc]

    def subscribe_trades(self, instrument_id, *args, **kwargs):
        return self._runner_breach("TRADES_NOT_SERVED", f"{self.strategy_id}: subscribe_trades {instrument_id}; "
                                                        "trades arrive only through subscribe_data(DataType("
                                                        "\"TradeTick\", metadata={\"instrument_id\": ...}))")


def _held(name: str):
    def subscribe(self, instrument_id, *args, **kwargs):
        return None if self._runner_absent(name, instrument_id) else \
            getattr(super(Subscriptions, self), name)(instrument_id, *args, **kwargs)
    subscribe.__name__ = name
    return subscribe


for _name in SERVED_SUBSCRIPTIONS:
    setattr(Subscriptions, _name, _held(_name))
for _name in dir(Strategy):
    if (_name.startswith(("subscribe_", "request_")) and _name not in SERVED_SUBSCRIPTIONS
            and _name not in Subscriptions.__dict__):
        setattr(Subscriptions, _name, _refused(_name))


def breaches() -> tuple[str, list[str]] | None:
    """(refusal code, what the sources did) of the first kind of contract breach in the run, or None."""
    if not BREACHES:
        return None
    code = BREACHES[0][0]
    return code, [text for found, text in BREACHES if found == code]


def source_config(strategy_id: StrategyId) -> StrategyConfig:
    """The native configuration the runner gives every source (docs/plans/r1-runtime-contract-20261110.zh.md, 3):
    its identity, HEDGING (each entry order opens its own position; docs/plans/cross-line-fusion-20261111.zh.md, 4)
    and UUID order IDs; the runner, not native management, ends the run, expires GTD orders
    at the venue and never links orders; a native market exit only reduces."""
    return StrategyConfig(strategy_id=strategy_id, oms_type=OmsType.HEDGING, use_uuid_client_order_ids=True,
                          manage_stop=False, manage_gtd_expiry=False, manage_contingent_orders=False,
                          market_exit_reduce_only=True)


def allocate_strategy(cls, strategy_id: StrategyId, args: tuple, kwargs: dict):
    """Allocate the combined class natively with source_config; `args` and `kwargs` wait for its __init__."""
    instance = Strategy.__new__(cls, source_config(strategy_id))  # type: ignore[call-arg]  # native: (cls, config)
    instance._source_constructor_args = (args, kwargs)
    return instance


_CONFIG_FIELDS = ("strategy_id", "order_id_tag", "oms_type", "use_uuid_client_order_ids", "manage_stop", "manage_gtd_expiry",
                  "manage_contingent_orders", "market_exit_reduce_only")


def require_source_config(source, strategy_id: StrategyId) -> None:
    """SOURCE_CONFIG unless the constructed source still has source_config: a source that passes a configuration
    to the native Strategy.__init__ replaces it (its own __init__ calls super().__init__() with none)."""
    expected = source_config(strategy_id)
    config = Strategy.config.__get__(source, type(source))
    if (not isinstance(config, StrategyConfig) or source.config is not config
            or Strategy.strategy_id.__get__(source, type(source)) != strategy_id
            or any(StrategyConfig.__dict__[name].__get__(config, type(config))
                   != StrategyConfig.__dict__[name].__get__(expected, type(expected)) for name in _CONFIG_FIELDS)):
        raise Refusal("SOURCE_CONFIG", f"{strategy_id}: the runner allocates the source with its configuration; "
                                       "the source's __init__ calls super().__init__() without one")


# Structured runtime failures (engine.execution_failure): a strategy's constructor or callback that
# raises, and any exception that ends main before its verdict, leaves a receipt in the process and in
# <output>/runtime_failures.jsonl before the exception goes on, so a failure the engine catches still
# fails the run (NATIVE_EXECUTION_FAILED). Each distinct (exception type, stage, instance, message) is
# one record with its count and its first traceback, so a callback failing on every bar stays one line.

FAILURE_FORMAT = "runtime-failure"
FAILURES: list[dict] = []  # the records, in order of first occurrence; `count` grows in place
FAILURE_PATH: Path | None = None  # the receipt file of this process's replay, once main set it
GUARDED_HOOKS = ("replay_diagnostics", "replay_integrity_findings")
MAX_FAILURE_RECORDS = 100  # distinct records kept; later new ones are counted in one overflow record
MAX_FAILURE_TEXT = 4000  # characters of a message, and (x 5) of a traceback, a record keeps
OVERFLOW_STAGE = "receipt_overflow"
OVERFLOW_SIGNATURE = (None, OVERFLOW_STAGE, None, None)
_SIGNATURES: dict[tuple, dict] = {}


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + f"... ({len(text) - limit} more characters)"


def _overflow() -> dict:
    return {"stage": OVERFLOW_STAGE, "exception_type": "various", "instrument_id": "various", "code": None,
            "message": f"failures beyond the first {MAX_FAILURE_RECORDS} distinct records", "traceback": ""}


def _record(signature: tuple, build) -> dict:
    """The record of `signature` (made by `build` the first time), its count raised by one; once
    MAX_FAILURE_RECORDS records exist, a new signature counts in the one overflow record instead."""
    receipt = _SIGNATURES.get(signature)
    if receipt is None and len(_SIGNATURES) >= MAX_FAILURE_RECORDS:
        signature, build = OVERFLOW_SIGNATURE, _overflow
        receipt = _SIGNATURES.get(signature)
    if receipt is None:
        receipt = {"format": FAILURE_FORMAT, **build(), "count": 0}
        _SIGNATURES[signature] = receipt
        FAILURES.append(receipt)
    receipt["count"] += 1
    return receipt


def write_failures() -> None:
    """Replace the receipt file with the current records (written beside it, then renamed into place)."""
    if FAILURE_PATH is None:
        return
    atomic(FAILURE_PATH, "".join(json.dumps(receipt, ensure_ascii=False, sort_keys=True) + "\n"
                                 for receipt in FAILURES).encode())


def execution_failure(stage: str, exc: BaseException, instance) -> None:
    """Record one constructor, callback or runner-stage exception; never raises itself.

    The file is rewritten when a record is new and when its count reaches a power of two (and once
    more when main ends), so a runner killed mid-replay leaves every distinct failure and each count
    at least half its true value."""
    kind = type(exc).__name__
    try:
        instrument = next((key for key, value in STRATEGIES.items() if value is instance), None) or "unconstructed"
        message = str(exc)
        receipt = _record((kind, stage, instrument, message), lambda: {
            "stage": stage, "exception_type": kind, "instrument_id": instrument,
            "code": exc.code if isinstance(exc, Refusal) else None, "message": _clip(message, MAX_FAILURE_TEXT),
            "traceback": _clip("".join(traceback.format_exception(exc)), 5 * MAX_FAILURE_TEXT)})
    except Exception as error:  # an exception that cannot even be described still fails the run
        failure = type(error).__name__  # bound here: `error` is unbound once the except clause ends
        receipt = _record((kind, stage, "unconstructed", None), lambda: {
            "stage": stage, "exception_type": kind, "instrument_id": "unconstructed", "code": None,
            "message": f"the exception could not be described: {failure}", "traceback": ""})
    if receipt["count"] & (receipt["count"] - 1):
        return
    try:
        write_failures()
    except Exception as error:  # the receipt is evidence; failing to write it must not hide the original
        note = f" (receipt not written: {error})"
        if not receipt["message"].endswith(note):
            receipt["message"] += note


def clear_failures() -> None:
    FAILURES.clear()
    _SIGNATURES.clear()


def begin_run(output: Path, served: dict[str, set[str]]) -> None:
    """Start this process's run (replay, Paper or Live): every registry above, engine.order_rules' and
    engine.history's empty, SERVED the instrument IDs `served` names per kind, receipts written under `output`."""
    global FAILURE_PATH
    STRATEGIES.clear()
    BREACHES.clear()
    DECLARED.clear()
    METRICS_FOLLOWED.clear()
    METRICS_PEAK[0] = 0
    METRICS_ENDS.clear()
    for kind, ids in SERVED.items():
        ids.clear()
        ids.update(served.get(kind, ()))
    order_rules.WARMING.clear()
    order_rules.CONTRACTS.clear()
    history.clear()
    clear_failures()
    FAILURE_PATH = output / "runtime_failures.jsonl"


# Data callbacks. An instance gets no data stamped before its start, nor an index kline that ends at it (engine.run.plan_instances: later than the
# replay's when its listing or declared history is); its history arrives through on_historical_bars and
# on_historical_funding_rates.
DATA_CALLBACKS = ("on_bar", "on_mark_price", "on_funding_rate", "on_index_price", "on_quote", "on_trade",
                  "on_instrument_status", "on_instrument_close", "on_data")


def guard_callback(name: str, method):
    """The source's callback, recording any exception it raises before raising it unchanged. A row stamped before the
    instance's start is dropped; before its on_start only the source itself can pass one, its warm-up's, which it would
    lose without a word: that raises (#6644), always in a replay; Paper and Live may hold such a row back and drop it."""
    data = name in DATA_CALLBACKS

    @functools.wraps(method)
    def guarded(self, *args, **kwargs):
        early = data and args and (at := getattr(args[0], "ts_event", None)) is not None and \
            at <= getattr(self, "_replay_input_start_ns", 0) and (
                at < self._replay_input_start_ns or isinstance(getattr(args[0], "data", None), index_klines.IndexClose))
        if early and str(getattr(self, "strategy_id", None)) not in order_rules.WARMING:
            return None
        try:
            if early:
                raise RuntimeError(f"{name} got a row of the warm-up from the source itself: keep it where "
                                   "on_historical_* hands it over")
            return method(self, *args, **kwargs)
        except Exception as exc:
            execution_failure(name, exc, self)
            raise
    return guarded


# Clock APIs that register a callback, with the callback's position among their arguments
# (nautilus_trader.common.Clock in the pinned version).
CLOCK_CALLBACK_APIS = {"set_timer": 4, "set_timer_ns": 4, "set_timer_zoned": 4, "set_time_alert": 2,
                       "set_time_alert_ns": 2, "register_default_handler": 0}


class GuardedClock:
    """The strategy's native clock, with every callback the source registers on it guarded."""

    def __init__(self, clock, instance):
        self._clock, self._instance = clock, instance

    def __getattr__(self, name):
        found = getattr(self._clock, name)
        if name not in CLOCK_CALLBACK_APIS:
            return found
        index = CLOCK_CALLBACK_APIS[name]

        def register(*args, **kwargs):
            if kwargs.get("callback") is not None:
                kwargs["callback"] = self._guard(name, kwargs["callback"])
            elif len(args) > index and args[index] is not None:
                args = (*args[:index], self._guard(name, args[index]), *args[index + 1:])
            return found(*args, **kwargs)
        return register

    def _guard(self, api: str, callback):
        instance, stage = self._instance, f"{api}:{getattr(callback, '__name__', 'callback')}"

        @functools.wraps(callback)
        def guarded(*args, **kwargs):
            try:
                return callback(*args, **kwargs)
            except Exception as exc:
                execution_failure(stage, exc, instance)
                raise
        return guarded


def _guarded_clock(self) -> GuardedClock:
    return GuardedClock(Strategy.clock.__get__(self, type(self)), self)


# Cache APIs that write (nautilus_trader.common.Cache in the pinned version): the native reports are read
# from the cache after the run, so a source that purged or reset it would erase its own trades.
CACHE_WRITES = ("add", "add_instrument_close", "add_yield_curve", "dispose", "reset", "snapshot_position")


class ReadOnlyCache:
    """The strategy's native cache with every write refused (CACHE_WRITE, raised in the calling callback)."""

    def __init__(self, cache):
        self._cache = cache

    def __getattr__(self, name):
        if name in CACHE_WRITES or name.startswith("purge_"):
            raise Refusal("CACHE_WRITE", f"a strategy cannot call cache.{name}: the native reports are read from "
                                         "the cache")
        return getattr(self._cache, name)


def _read_only_cache(self) -> ReadOnlyCache:
    return ReadOnlyCache(Strategy.cache.__get__(self, type(self)))


def guarded_callbacks(strategy_class: type) -> dict:
    """Every on_ callback and report hook the source's classes define, guarded, the most derived winning,
    a clock whose registered callbacks are guarded too, and a cache that refuses writes."""
    found = {"clock": property(_guarded_clock), "cache": property(_read_only_cache)}
    for cls in strategy_class.__mro__:
        if cls is Strategy:
            break
        for name, value in vars(cls).items():
            if (name.startswith("on_") or name in GUARDED_HOOKS) and callable(value) and name not in found:
                found[name] = guard_callback(name, value)
    return found


def configure_strategy(strategy: LoadedStrategy, inputs: Any, class_of) -> Strategy:
    """engine.configure_strategy: the source's entry class constructed from the runner's inputs alone,
    registered by contract; a constructor that raises leaves a receipt and refuses the replay."""
    try:
        return class_of(strategy)(inputs)
    except Exception as exc:
        execution_failure("constructor", exc, None)
        raise Refusal("STRATEGY_CONSTRUCTION_FAILED", f"{inputs.instrument_id}: {type(exc).__name__}: {exc}") from exc
