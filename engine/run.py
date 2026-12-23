"""Replay one complete strategy over exported market data in one native Nautilus BacktestEngine account.

The runner takes four things: the strategy reference, the inputs (one market day exported per
contract, the contracts, their universe membership and lifecycle episodes), the window and the
account. Execution is on one-minute bars. The account and
market facts (balance, leverage, fees, funding, matching) are fixed in ``engine.config``; everything
else, sizing included, is the strategy source. ``--describe`` prints the image's runtime identity
and the resolved configuration instead of replaying.
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from nautilus_trader.backtest import BacktestEngine, BacktestEngineConfig
from nautilus_trader.common import DataActor, LoggerConfig, LogLevel
from nautilus_trader.data import DataEngineConfig
from nautilus_trader.execution import MakerTakerFeeModel
from nautilus_trader.model import (
    StandardMarginModel, CryptoPerpetual,
    AccountType,
    BarType,
    BookType,
    Currency,
    CustomData,
    DataType,
    InstrumentId,
    Money,
    NautilusDataType,
    OmsType,
    Price,
    StrategyId,
    TradeTick,
    TraderId,
    Venue,
)
from nautilus_trader.persistence import DataCatalogConfig, ParquetDataCatalog
from nautilus_trader.risk import RiskEngineConfig
from nautilus_trader.trading import Strategy

from engine import report, strategy as strategy_runtime
from engine.fill import minute_levels, replay_model
from engine.order_rules import MARKET_CAP, OrderRules, set_caps
from engine.config import (
    ACCOUNT_CONTRACT,
    AccountContract,
    execution_account,
    EXECUTION_BAR_MINUTES,
    EXECUTION_BINDING_FIELDS,
    MARK_CARRY_MAX_MINUTES,
    MINUTE_NS,
    RUNTIME_CONTRACT,
    Refusal,
    Window,
    describe,
    key_difference,
    read_universe,
    utc_text,
    effective_configuration,
    parse_configuration,
    read_regular_file,
    runtime_source_metadata,
)
from engine.load import (
    LIFECYCLE_COUNTS,
    LoadedStrategy,
    catalog_files,
    file_bounds,
    months_missing,
    episode_membership,
    load_strategy,
    read_market,
    strategy_metadata,
    termination,
    terms_approximations,
    trading_end,
)
from engine import flow, held as held_replay, history, recovery, warmup
from engine.strategy import Metrics, metrics_data_type


def execution_metadata(config) -> dict:
    """The execution binding checked against the configuration this runner resolves itself."""
    if config.execution_binding is None:
        return {}
    try:
        binding = json.loads(read_regular_file(config.execution_binding))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        raise Refusal("EXECUTION_BINDING_MISMATCH", f"the execution binding is unreadable or not JSON: {error}") from error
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


# Engine components. The capital observer registers itself here however it was built: a replay keeps the one
# engine.capital_observer returns, and a BacktestNode, which hands out no actor, leaves its observer only here
# (the observer and strategy classes stay importable for a BacktestNode configuration).

OBSERVERS: list = []
SHUTDOWN: list = []  # reasons of ShutdownSystem requests the sources made
ROWS: dict[str, dict] = {}  # instrument ID -> the export row its instance's warm-up reads klines' taker buys from


@dataclass
class StrategyInputs:
    instrument_id: str
    trade_start_ns: int  # T: the instance's warm-up and first decision (engine.plan_instances)
    strategy_id: str
    universe_membership: list
    funding_history: list = field(default_factory=list)  # [settled_ns, rate text]: the declared settlements by T


class _Configured(history.Warming, OrderRules, strategy_runtime.Subscriptions):
    """Construct the source's entry class from the runner's inputs; nothing strategy-specific. At T the runner
    warms the source from the export (engine.history) and then runs its on_start."""

    _source_constructor_args: tuple[tuple, dict]
    _runner_warmup: tuple[tuple[str, int], ...]
    _runner_funding: int

    def __new__(cls, config: StrategyInputs):
        instrument_id = InstrumentId.from_str(config.instrument_id)
        args = (instrument_id, BarType.from_str(f"{instrument_id}-1-MINUTE-LAST-EXTERNAL"))
        strategy_id = StrategyId(str(config.strategy_id))  # a node's importable config passes a StrategyId
        kwargs = dict(
            trade_start_ns=config.trade_start_ns,
            execution_bar_minutes=EXECUTION_BAR_MINUTES,
            strategy_id=strategy_id,
            universe_membership=tuple(tuple(interval) for interval in config.universe_membership),
        )
        return strategy_runtime.allocate_strategy(cls, strategy_id, args, kwargs)

    def __init__(self, config: StrategyInputs):
        args, kwargs = self._source_constructor_args
        del self._source_constructor_args
        declared = vars(type(self))["_runner_warmup"]
        strategy_runtime.declare(self, declared)
        self._warming_setup(kwargs["strategy_id"], args[0], config.trade_start_ns, declared,
                            vars(type(self))["_runner_funding"], settlements=[
                                warmup.funding_update(args[0], int(at), rate) for at, rate in config.funding_history])
        super().__init__(*args, **kwargs)
        strategy_runtime.require_source_config(self, kwargs["strategy_id"])
        self._replay_input_start_ns = config.trade_start_ns
        strategy_runtime.STRATEGIES[config.instrument_id] = self  # type: ignore[assignment]  # self is a combined Strategy subclass
        self._runner_inputs = config  # what engine.recovery builds the instance again from

    def _warming_flow(self, period: str, bar_type, first: int, last: int) -> list | None:
        iid = str(bar_type.instrument_id)
        if iid not in strategy_runtime.SERVED[flow.KIND]:
            self._warming_stop("KLINE_FLOW_NOT_SERVED", f"{iid}: the source reads its warm-up klines' trades and taker buys "
                                                        "(on_historical_data), which this run does not stream")
            return None
        return flow.history(ROWS[iid], bar_type, first, last)

    def shutdown_system(self, reason=None):
        SHUTDOWN.append(reason)  # the streamed run stops feeding, as BacktestNode does
        return super().shutdown_system(reason)


def _runner_class(loaded: LoadedStrategy, fresh: bool = False) -> type:
    """The runner's class around the source's entry class, made once per process under a name holding the
    content hash and entry class, so `engine.run:<name>` resolves inside this exact process; `fresh` makes it again."""
    name = f"NodeExternal_{loaded.content_hash}_{loaded.entry_class}"
    if fresh or name not in globals():
        globals()[name] = type(name, (_Configured, loaded.strategy_class), {
            "__module__": __name__, "_runner_warmup": loaded.warmup, "_runner_funding": loaded.funding,
            **strategy_runtime.deferred_start(strategy_runtime.guarded_callbacks(loaded.strategy_class))})
    return globals()[name]


def configure_strategy(strategy: LoadedStrategy, inputs: Any, class_of=_runner_class) -> Strategy:
    """Retain the replay factory and its importable dynamic-class namespace."""
    return strategy_runtime.configure_strategy(strategy, inputs, class_of)


# Lifecycle episodes (engine.episode_active, engine.episode_membership)

def episode_active(episode: dict | None, start_ns: int, end_ns: int) -> bool:
    """engine.episode_active: a lifecycle that intersects the input window gets an instance; missing
    bars never matter. PRE_CLOSE is not a termination: positions opened before it still need closing."""
    if episode is None:
        return True
    end = termination(episode)
    return episode.get("start_ns", 0) < end_ns and (end is None or end > start_ns)


MARK_CARRY_MAX_NS = MARK_CARRY_MAX_MINUTES * MINUTE_NS


def resident_bytes() -> int:
    """This process's resident memory (Linux /proc; elsewhere the peak from getrusage)."""
    try:
        with open("/proc/self/statm") as stream:
            return int(stream.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak if sys.platform == "darwin" else peak * 1024


@dataclass
class CapitalObserverConfig:
    instrument_ids: tuple[str, ...]
    exposure_path: str
    lifecycle_ids: tuple[str, ...] = ()
    progress_seconds: float = 60.0


class CapitalObserver(DataActor):
    """Value the positions held between input bar timestamps, and count the lifecycle events delivered.

    The sample labelled with bar timestamp T holds the positions open as of T, as
    the account read at or before T does: every fill and funding adjustment
    stamped at or before T, none after. The first MARK of the next timestamp
    shows T's events complete; a position open then or closed since is taken as
    it stood at T (engine.report.position_at, rebuilt natively from its own
    events when one is later), valued with the native ``Position.notional_value``
    and ``Position.unrealized_pnl`` at T's MARK, and written at once. A contract
    without a MARK at T (a hole in its one-minute data) is valued at its latest
    MARK while that is at most MARK_CARRY_MAX_MINUTES old; each such hole is kept
    as one interval in ``carried`` (a coverage fact of the summary). A position
    without such a MARK is one CAPITAL_VALUATION_GAP finding per contiguous interval.
    The runner values the last timestamp with ``finish`` once every component
    stopped. Every ``progress_seconds`` of wall time it prints one progress line
    to standard error.
    """

    findings: list[str]
    _ts: int | None
    _marks: dict[InstrumentId, Price]
    _latest: dict[InstrumentId, tuple[int, Price]]

    def __new__(cls, config=None):
        return DataActor.__new__(cls)

    def __init__(self, config: CapitalObserverConfig):
        super().__init__(None)
        self.instrument_ids = [InstrumentId.from_str(value) for value in config.instrument_ids]
        self.lifecycle_ids = [InstrumentId.from_str(value) for value in config.lifecycle_ids]
        self.timestamps, self.findings, self.marks_seen = 0, [], 0
        self.lifecycle = {str(value): {key: 0 for key in LIFECYCLE_COUNTS} for value in self.lifecycle_ids}
        self._ts, self._marks, self._latest, self._held = None, {}, {}, report.HeldPositions()
        self.carried: list[dict] = []
        self._carrying: dict[str, dict] = {}  # instrument -> the open carry interval
        self._gaps: dict[str, dict] = {}  # instrument -> the open valuation-gap interval
        self._writer = report.ExposureWriter(Path(config.exposure_path))
        self._progress_seconds, self._started = config.progress_seconds, time.monotonic()
        self._reported = self._started
        OBSERVERS.append(self)

    def on_start(self):
        for instrument_id in self.instrument_ids:
            self.subscribe_mark_prices(instrument_id)
        for instrument_id in self.lifecycle_ids:
            self.subscribe_instrument_status(instrument_id)
            self.subscribe_instrument_close(instrument_id)

    def on_instrument_status(self, status):
        self.lifecycle[str(status.instrument_id)]["instrument_status"] += 1

    def on_instrument_close(self, close):
        self.lifecycle[str(close.instrument_id)]["instrument_close"] += 1

    def on_mark_price(self, mark):
        self.marks_seen += 1
        if self._ts is not None and mark.ts_event < self._ts:
            self.findings.append(f"CAPITAL_VALUATION_GAP: capital observation received MARK {mark.ts_event} after "
                                 f"{self._ts}")
            return
        if self._ts is not None and mark.ts_event > self._ts:
            self._value(self._ts, self.cache)
            self._progress(mark.ts_event)
        if self._ts is None or mark.ts_event > self._ts:
            self._ts, self._marks = mark.ts_event, {}
        self._marks[mark.instrument_id] = mark.value
        self._latest[mark.instrument_id] = (mark.ts_event, mark.value)

    def _progress(self, ts: int) -> None:
        now = time.monotonic()
        if now - self._reported < self._progress_seconds:
            return
        self._reported = now
        print(json.dumps({"progress": {"sim_time": datetime.fromtimestamp(ts // 10**9, UTC).isoformat(),
                                       "marks": self.marks_seen, "valued_timestamps": self.timestamps,
                                       "rss_mb": resident_bytes() // 2**20,
                                       "elapsed_s": round(now - self._started)}}), file=sys.stderr, flush=True)

    def finish(self, cache) -> None:
        """Value the last timestamp after strategies stopped, including any closing fills; close the table."""
        if self._ts is not None:
            self._value(self._ts, cache)
            self._ts = None
        for instrument in list(self._carrying):
            self._close_carry(instrument)
        for instrument in list(self._gaps):
            self._close_gap(instrument)
        self._writer.close()

    def exposures(self) -> report.ExposureWriter:
        """The exposure table it writes (engine.held moves a child's)."""
        return self._writer

    def abandon(self) -> None:
        """Close the table of a replay refused before it ends; its rows are not a result."""
        self._writer.close()

    def _close_carry(self, instrument: str) -> None:
        self.carried.append(self._carrying.pop(instrument))

    def _close_gap(self, instrument: str) -> None:
        gap = self._gaps.pop(instrument)
        self.findings.append(f"CAPITAL_VALUATION_GAP: capital observation cannot value {instrument} at "
                             f"{gap['labels']} labels from {gap['from_ns']} to {gap['to_ns']} ({gap['why']})")

    def _value(self, ts: int, cache) -> None:
        self.timestamps += 1
        unvalued: dict[str, str]
        carried, unvalued = set(), {}
        for position in self._held.at(cache, ts):
            instrument = str(position.instrument_id)
            price = self._marks.get(position.instrument_id)
            if price is None:
                latest = self._latest.get(position.instrument_id)
                if latest is None or ts - latest[0] > MARK_CARRY_MAX_NS:
                    unvalued.setdefault(instrument, f"no MARK within {MARK_CARRY_MAX_MINUTES} minutes")
                    continue
                price = latest[1]
                carried.add((instrument, latest[0]))
            try:
                self._writer.write((ts, str(position.id), str(position.notional_value(price)),
                                    str(position.unrealized_pnl(price)), str(position.realized_pnl)))
            except Exception as exc:
                self.findings.append(f"EXPOSURE_WRITE_FAILED: {type(exc).__name__}: {exc}")
                raise
        for instrument, mark_ns in carried:
            found = self._carrying.get(instrument)
            if found is not None and found["mark_ns"] != mark_ns:
                self._close_carry(instrument)
                found = None
            if found is None:
                self._carrying[instrument] = found = {"instrument_id": instrument, "mark_ns": mark_ns,
                                                      "from_ns": ts, "to_ns": ts, "labels": 0}
            found["to_ns"], found["labels"] = ts, found["labels"] + 1
        for instrument in [key for key in self._carrying if key not in {name for name, _ in carried}]:
            self._close_carry(instrument)
        for instrument, why in unvalued.items():
            gap = self._gaps.setdefault(instrument, {"from_ns": ts, "to_ns": ts, "labels": 0, "why": why})
            gap["to_ns"], gap["labels"] = ts, gap["labels"] + 1
        for instrument in [key for key in self._gaps if key not in unvalued]:
            self._close_gap(instrument)


def capital_observer(instrument_ids: tuple[str, ...], exposure_path: Path,
                     lifecycle_ids: tuple[str, ...] = ()) -> CapitalObserver:
    """engine.capital_observer: the one observer valuing every open position at each input bar timestamp
    into the exposure table, and counting the lifecycle events of `lifecycle_ids`."""
    return CapitalObserver(CapitalObserverConfig(tuple(instrument_ids), str(exposure_path), tuple(lifecycle_ids)))


# The input stream. BacktestNode, given one data configuration per contract and type, loads every
# configuration whole and merge-sorts them before streaming chunks to its engine, so its memory grows
# with the window. The runner streams the same events in the same order straight from the exported
# Catalogs: bars, MARK updates (and quotes and trades) through ParquetDataCatalog queries, one per file and window
# of whole SESSION_WINDOWs that holds about SESSION_EVENTS of them (a Nautilus query costs about 2 ms a file
# whatever it reads, so a day of 600 contracts' minutes spent more time there than in the engine); the few
# funding and lifecycle events read whole, metrics (custom data, one row per five minutes) file by file. Equal
# ts_init keep the order of the configurations the node would have had, contract by contract MARK, quotes,
# trades, metrics, funding, bars, status, close: a market order a
# trade prompts fills at the quote its millisecond ends with, and one millisecond's trades keep their
# aggregate trade ID order. The engine gets the node's chunks: chunk_size events, extended to the last
# event's ts_init, each run up to it.

STREAM_TYPES = ("MarkPriceUpdate", "QuoteTick", "TradeTick", "Metrics", "FundingRateUpdate", "Bar",
                "InstrumentStatus", "InstrumentClose")
RUN_ID = "r1-native-replay"
SESSION_WINDOW_NS = 86_400 * 10**9  # a stream window is whole days
SESSION_EVENTS = 2_000_000  # about the most input events of a window, held at once (~0.3 KB each at the peak)
SLOTS = 32  # a stream type's order slots: two per bar period (engine.warmup.PERIODS), its bars and what follows each


def _small_events(row: dict, kind: str) -> list:
    """The funding, status or close events of one contract, in ts_init order."""
    catalog = ParquetDataCatalog(str(row["catalog_path"]))
    return catalog.query(getattr(NautilusDataType, kind), identifiers=[str(row["instrument_id"])])


def _keyed(events, order: int, bound: tuple[int, int] | None = None):
    """(ts_init, configuration order, sequence, event) of one source, lazily; with `bound`, only those in
    [start, end) (a held replay's later cut streams its own day's: engine.held)."""
    for sequence, event in enumerate(events):
        if bound is None or bound[0] <= event.ts_init < bound[1]:
            yield event.ts_init, order, sequence, event


def trade_data_type(instrument_id) -> DataType:
    """engine.trade_data_type: the custom data type an exported trade of the contract reaches a strategy as, a
    native TradeTick in CustomData.data: subscribe_data(DataType("TradeTick", metadata={"instrument_id":
    str(instrument_id)})), then on_data. Nautilus routes a native TradeTick to the venue, whose L1 book takes its
    price and size whatever trade_execution says; custom data reaches only subscribers."""
    return DataType("TradeTick", metadata={"instrument_id": str(instrument_id)})


METRICS_BATCH = 288  # rows read at a time: one day of a contract


def _metrics_events(row: dict):
    """The exported metrics of one contract in ts_init order, lazily, file by file."""
    import pyarrow.parquet as parquet
    data_type, instrument_id = metrics_data_type(row["instrument_id"]), row["instrument_id"]
    files = [(bounds, path) for path in catalog_files(row, "Metrics") if (bounds := file_bounds(path)) is not None]
    for _, path in sorted(files):
        for batch in parquet.ParquetFile(path).iter_batches(batch_size=METRICS_BATCH):
            for item in batch.to_pylist():
                yield CustomData(data_type, Metrics(instrument_id, **item))


def market_events(rows: list[dict], start: int, end: int, quotes: bool = False, periods: tuple[str, ...] = (),
                  levels: list | None = None, held: bool = False):
    """Every input event of the replay in BacktestNode's order, streamed (see above); `start` and `end`
    bound the exported events' ts_init. A contract's bars of one ts_init come one-minute first, then Binance's klines of
    the declared `periods`, the shorter first, each followed by its trades and taker buys (engine.flow) where the receipt counts them
    (--kline-flow; Paper and Live hold a kline for its minute: engine.boundary). Exported quotes are streamed only with `quotes` (a QUOTE_EXECUTION
    source): in the bar environment they would move the venue's book between bars. Exported trades are
    streamed for every contract whose receipt counts them (the entry's --trade-ticks), each as custom data
    (trade_data_type): the venue never sees them, so they move no book and fill no order. Exported metrics
    likewise (the entry's --metrics), as metrics_data_type. With `levels`, each one-minute bar that renews no level
    in the book comes after its MINUTE_LEVEL (engine.fill.minute_levels): `levels[0]` grows by the levels given and
    `levels[1]` carries each contract's last level across calls. Funding, status, close and metrics events are all the
    export's (a recovered instance's funding history precedes `start`), or with `held` only those in [start, end)."""
    import heapq
    from operator import attrgetter
    import pyarrow.parquet as parquet
    bound = (start, end) if held else None
    sources, small = list[Any](), []  # (order, native type, path, first, last, one-minute bar step or None, carried level)
    for index, row in enumerate(rows):
        base, instrument_id = index * len(STREAM_TYPES), row["instrument_id"]
        bars = {}
        for rank, period in enumerate(sorted({f"{EXECUTION_BAR_MINUTES}-MINUTE", *periods}, key=warmup.period_ns)):
            bars[warmup.bar_type(instrument_id, period)] = (base + STREAM_TYPES.index("Bar")) * SLOTS + 2 * rank
        kinds = [("Bar", NautilusDataType.Bar), ("MarkPriceUpdate", NautilusDataType.MarkPriceUpdate)]
        if quotes:
            kinds.append(("QuoteTick", NautilusDataType.QuoteTick))
        if "trade" in row["counts"]:
            kinds.append(("TradeTick", NautilusDataType.TradeTick))
        carried = levels[1].setdefault(str(instrument_id), [None]) if levels is not None else [None]
        for kind, native in kinds:
            for path in catalog_files(row, kind):
                if kind == "Bar":
                    order = bars.get(BarType.from_str(unquote(Path(path).parent.name)))
                    if order is None:
                        continue  # klines of an undeclared period, never replayed (names are %-encoded)
                else:
                    order = (base + STREAM_TYPES.index(kind)) * SLOTS
                bounds = file_bounds(path)
                if bounds is not None:
                    step = row["instrument"].size_increment if levels is not None and order % SLOTS == 0 \
                        and kind == "Bar" else None
                    rate = parquet.ParquetFile(path).metadata.num_rows / max(bounds[1] - bounds[0], MINUTE_NS)
                    sources.append((order, native, path, *bounds, step, carried, rate * (1 if step is None else 2)))
        if "kline_flow" in row["counts"]:
            for kind_of, order in bars.items():
                for path in map(str, flow.files(row, kind_of) if order % SLOTS else ()):
                    if (bounds := file_bounds(path)) is not None:
                        rate = parquet.ParquetFile(path).metadata.num_rows / max(bounds[1] - bounds[0], MINUTE_NS)
                        sources.append((order + 1, kind_of, path, *bounds, None, carried, rate))
        if "metrics" in row["counts"]:
            small.append(_keyed(_metrics_events(row), (base + STREAM_TYPES.index("Metrics")) * SLOTS, bound))
        small.extend(_keyed(_small_events(row, kind), (base + STREAM_TYPES.index(kind)) * SLOTS, bound)
                     for kind in ("FundingRateUpdate", "InstrumentStatus", "InstrumentClose"))
    sources.sort(key=lambda source: (source[0], source[3]))  # a stream's files in time order
    pending = heapq.merge(*small, key=lambda item: item[:3])  # each source is in file (ts_init) order
    following = next(pending, None)
    stamp, wrapped, trades = attrgetter("ts_init"), dict[Any, DataType](), any("trade" in row["counts"] for row in rows)

    def density(low: int, high: int) -> float:  # about the events of [low, high), each file at its mean rate
        return sum(source[-1] * (min(high, source[4] + 1) - max(low, source[3])) for source in sources
                   if source[3] < high and source[4] >= low)
    # Per window (whole days, widened while about SESSION_EVENTS hold), each file's events of it, the streams in
    # configuration order, and the few small events due before its end; one stable sort by ts_init then gives
    # BacktestNode's order: time, then configuration, then each stream's own.
    low = start - start % SESSION_WINDOW_NS
    while low < end:
        high, parts = low + SESSION_WINDOW_NS, []
        while high < end and density(low, high + SESSION_WINDOW_NS) <= SESSION_EVENTS:
            high += SESSION_WINDOW_NS
        for order, native, path, first, last, step, carried, _ in sources:
            # a kline before the window is a warm-up history's (engine.warmup.klines_held), never streamed
            low_at, high_at = (max(low, start), min(high, end)) if order % SLOTS else (low, high)
            if first >= high_at or last < low_at:
                continue
            if isinstance(native, BarType):  # what follows a kline: its own type's rows, wrapped for their subscribers
                parts.append((order, flow.read(path, native, low_at, high_at - 1)))
                continue
            events = ParquetDataCatalog(str(Path(path).parents[3])).query(  # this file only: an optimized query
                native, files=[path], start=low_at, end=high_at - 1, optimize_file_loading=False)  # reads its directory
            if step is not None:
                events = minute_levels(events, step, carried, levels or [0])
            parts.append((order, events))
        due: dict[int, list] = {}
        while following is not None and following[0] < high:
            due.setdefault(following[1], []).append(following[3])
            following = next(pending, None)
        parts.extend(due.items())
        parts.sort(key=lambda part: part[0])  # stable: a stream's parts stay in time order
        window = [event for _, events in parts for event in events]
        del parts
        window.sort(key=stamp)  # stable
        for event in window:
            yield CustomData(wrapped.get(event.instrument_id) or wrapped.setdefault(event.instrument_id, trade_data_type(
                event.instrument_id)), event) if trades and type(event) is TradeTick else event
        del window  # before the next window's queries
        low = high
    while following is not None:
        yield following[3]
        following = next(pending, None)


def stream(engine: BacktestEngine, events, chunk_size: int, account_report: report.AccountReport) -> int:
    """BacktestNode's streaming run: aligned chunks, each run up to its last ts_init, the last to the end; a
    shutdown a source requested during a chunk ends the feed (the engine already ended the run). A recovery check's
    cut (engine.recovery.Cuts) ends a chunk and runs after it. A held replay's cut (engine.held.Held) ends a chunk
    too, before the next event is read (its next day's export may not exist yet): in the forked child it ends the
    run there."""
    iterator, consumed = iter(events), 0
    following = next(iterator, None)
    if following is None:
        engine.end()
        return 0
    start = None
    while following is not None:
        if isinstance(following, held_replay.Held):  # a held replay's cut, after the events up to `start`
            if following(start):
                engine.end()
                return consumed
            following = next(iterator, None)
            continue
        chunk, following, cut = [following], None, None
        for event in iterator:
            if isinstance(event, held_replay.Held):
                following = event
                break
            if isinstance(event, recovery.Cuts):
                following, cut = next(iterator, None), event
                break
            if len(chunk) < chunk_size or event.ts_init == chunk[-1].ts_init:
                chunk.append(event)
            else:
                following = event
                break
        end = chunk[-1].ts_init if following is not None else None
        engine.add_data(chunk, None, False, True)
        engine.run(start, end, RUN_ID, True)
        engine.clear_data()
        consumed += len(chunk)
        if SHUTDOWN or strategy_runtime.BREACHES:
            return consumed
        account_report.drain(end)  # the account's events after each chunk, purged but after the last
        if cut is not None and following is not None:
            cut(chunk[-1].ts_init)
        start = end
    engine.end()
    return consumed


def funding_settlements(rows: list[dict], strategy: LoadedStrategy) -> dict[str, list]:
    """Per contract, the export's funding updates a declared funding history can come from (engine.warmup): every
    settlement of the window, as the replay streams them; none without one."""
    if not strategy.funding:
        return {}
    return {str(row["instrument_id"]): _small_events(row, "FundingRateUpdate") for row in rows}


def plan_instances(rows: list[dict], window: Window, strategy: LoadedStrategy,
                   stamps: dict[str, dict], settled: dict[str, list] | None = None) -> tuple[list[tuple], list[str]]:
    """[(row, T)] of the contracts that get an instance, and the limitations.

    A contract whose lifecycle meets the window gets one at the first whole minute T from the later of the trade start
    and its listing at which its WARMUP's histories are adjacent (engine.warmup: `stamps`, and the export's minutes of
    the window, read a contract at a time) and its funding settlements are known (`settled`, the export's); else none.
    """
    planned, limitations, waiting = [], [], 0
    needed = any(count for _, count in strategy.warmup) or strategy.funding > 0
    for row in rows:
        episode = row["episode"]
        if not episode_active(episode, window.trade_start_ns, window.end_ns):
            continue
        earliest = max(window.trade_start_ns, (episode or {}).get("start_ns") or 0)
        end = trading_end(episode, window.end_ns)
        ready = warmup.funding_start([update.ts_event for update in (settled or {}).get(str(row["instrument_id"]), [])],
                                     strategy.funding)
        own = stamps.get(str(row["instrument_id"]), {})
        if ready is not None and dict(strategy.warmup).get("1-MINUTE"):  # the export's minutes of the window
            own = own | {"1-MINUTE": warmup.bar_stamps(row, "1-MINUTE", window.start_ns, window.end_ns)}
        found = None if ready is None else warmup.first_start(own, strategy.warmup, max(earliest, ready), end)
        if found is None:
            waiting += needed
            limitations.append(f"{row['symbol']}: its declared warm-up {declared_text(strategy)} never holds in the "
                               "window; it has no strategy instance" if needed else
                               f"{row['symbol']}: no whole minute of its trading window; it has no strategy instance")
            continue
        if needed and found > earliest:
            limitations.append(f"{row['symbol']}: its warm-up first holds at {utc_text(found)}; its strategy instance "
                               "starts there")
        planned.append((row, found))
    if not planned:
        if waiting:
            raise Refusal("WARMUP_INSUFFICIENT", f"no contract's declared warm-up {declared_text(strategy)} holds in "
                                                 "the window")
        raise Refusal("NO_ACTIVE_INSTRUMENT", "no contract's lifecycle intersects the trading window")
    return planned, limitations


def declared_text(strategy: LoadedStrategy) -> dict:
    """The source's WARMUP as it declared it."""
    return dict(strategy.warmup) | ({warmup.FUNDING: strategy.funding} if strategy.funding else {})


def fee_model(rows: list[dict]) -> MakerTakerFeeModel:
    """engine.fee_model: the venue's maker and taker rates, each contract's from its export receipt's assumption."""
    rates = {row["instrument_id"]: (Decimal(row["receipt"]["assumed"]["maker_fee"]),
                                    Decimal(row["receipt"]["assumed"]["taker_fee"])) for row in rows}
    return MakerTakerFeeModel(*next(iter(rates.values())), overrides=rates)


def add_venue(engine: BacktestEngine, fees: MakerTakerFeeModel, account=ACCOUNT_CONTRACT) -> None:
    """engine.add_venue: the one simulated venue, charging `fees`, with the account and matching terms of the chosen execution
    environment (engine.execution_account): in the quote environment the exported quotes drive matching and the
    native liquidation (bar execution off, liquidation on, the standard margin model: maintenance = notional x
    the instrument's rate, not divided by leverage)."""
    currency = Currency.from_str(account["base_currency"])
    engine.add_venue(
        Venue(account["venue"]), getattr(OmsType, account["oms_type"]), getattr(AccountType, account["account_type"]),
        [Money.from_decimal(Decimal(account["starting_balance_usdt"]), currency)], base_currency=currency,
        default_leverage=Decimal(account["default_leverage"]), book_type=getattr(BookType, account["book_type"]),
        margin_model=StandardMarginModel() if account["margin_model"] == "StandardMarginModel" else None,
        reject_stop_orders=account["reject_stop_orders"], support_gtd_orders=account["support_gtd_orders"],
        support_contingent_orders=account["support_contingent_orders"], bar_execution=account["bar_execution"],
        bar_adaptive_high_low_ordering=account["bar_adaptive_high_low_ordering"], fill_model=replay_model(engine, account),
        fee_model=fees, liquidity_consumption=account["liquidity_consumption"], queue_position=account["queue_position"],
        liquidation_enabled=account["liquidation_enabled"])


def with_margins(made: CryptoPerpetual, rates: tuple[str, str]) -> CryptoPerpetual:
    """engine.with_margins: the exported instrument with the environment's (initial, maintenance) margin rates;
    every other term stays the Catalog's."""
    return CryptoPerpetual(
        instrument_id=made.id, raw_symbol=made.raw_symbol, base_currency=made.base_currency,
        quote_currency=made.quote_currency, settlement_currency=made.settlement_currency, is_inverse=made.is_inverse,
        price_precision=made.price_precision, size_precision=made.size_precision, price_increment=made.price_increment,
        size_increment=made.size_increment, ts_event=made.ts_event, ts_init=made.ts_init, multiplier=made.multiplier,
        lot_size=made.lot_size, max_quantity=made.max_quantity, min_quantity=made.min_quantity,
        max_notional=made.max_notional, min_notional=made.min_notional, max_price=made.max_price,
        min_price=made.min_price, margin_init=Decimal(rates[0]), margin_maint=Decimal(rates[1]),
        tick_scheme=made.tick_scheme, info=made.info)


def plan(rows: list[dict], window: Window, strategy: LoadedStrategy, pool: dict, quotes: bool,
         metrics: bool, kline_flow: bool = False) -> tuple[list[tuple], list[str], dict[str, list], dict[str, dict]]:
    """(each planned contract's row and StrategyInputs, the limitations, the funding settlements, the history stamps)
    of a replay of `rows` over `window` (plan_instances). Every trading month of a planned instance holds the exported
    quotes (quote environment), trade ticks (when exported) and metrics (--metrics) it streams: else QUOTES_MISSING,
    TRADES_MISSING or METRICS_MISSING. With `kline_flow` (--kline-flow) every kline of a declared period it reads, its
    history's too, holds its trades and taker buys: else KLINE_FLOW_MISSING."""
    stamps = warmup.history_stamps(rows, window, strategy)
    settled = funding_settlements(rows, strategy)
    planned, limitations = plan_instances(rows, window, strategy, stamps, settled)
    limitations += terms_approximations(rows, window.end_ns)
    for kind, code, chosen in (("QuoteTick", "QUOTES_MISSING", "the quote environment is chosen"),
                               ("TradeTick", "TRADES_MISSING", "trade ticks are exported"),
                               ("Metrics", "METRICS_MISSING", "--metrics is given")):
        missing = []
        for row, trade_start in planned:
            if not (quotes if kind == "QuoteTick" else metrics if kind == "Metrics" else "trade" in row["counts"]):
                continue
            months = months_missing(row, kind, trade_start, trading_end(row["episode"], window.end_ns))
            if months:
                missing.append(f"{row['symbol']} {', '.join(months)}")
        if missing:
            raise Refusal(code, f"{chosen} but the export holds none in these UTC months of the trading window: "
                                f"{'; '.join(missing)}")
    missing = [text for row, trade_start in planned for text in warmup.flow_missing(
        row, strategy.warmup, trade_start, trading_end(row["episode"], window.end_ns))] if kline_flow else []
    if missing:
        raise Refusal("KLINE_FLOW_MISSING", "--kline-flow is given but the export holds no trades and taker buys of these "
                      f"klines: {'; '.join(missing[:20])}" + (f"; and {len(missing) - 20} more" if len(missing) > 20 else ""))
    inputs = [(row, StrategyInputs(
        instrument_id=str(row["instrument_id"]),
        trade_start_ns=trade_start,
        strategy_id=row["strategy_id"],
        universe_membership=[[max(low, trade_start), high] for low, high in
                             episode_membership(pool[row["symbol"]], row["episode"]) if high > trade_start],
        funding_history=[[update.ts_event, str(update.rate)] for update in warmup.funding_history(
            settled.get(str(row["instrument_id"]), []), trade_start, strategy.funding)],
    )) for row, trade_start in planned]
    return inputs, limitations, settled, stamps


def replay(rows: list[dict], window: Window, strategy: LoadedStrategy, pool: dict, output_dir: Path,
           account: AccountContract = ACCOUNT_CONTRACT, *, metrics: bool = False, kline_flow: bool = False, cuts=None,
           held=None, following=None):
    """engine.replay: one venue and engine of the `account` environment, each contract's one-minute bars, MARK
    and funding updates, lifecycle events and (quote environment) quotes streamed in time order, one strategy
    instance per contract whose lifecycle (and declared history) holds in the window, and exactly one capital
    observer; afterwards the native result is checked against the receipts. With `metrics` (--metrics) every
    trading month of an active contract must hold exported metrics, with `kline_flow` (--kline-flow) every kline it reads its trades and taker buys; a recovery check's run is cut (`cuts`,
    engine.recovery). A held replay (`held`, engine.held) stays at each cut for the next one's (rows, window), which
    `following`(instruction) reads; its child ends the run there and returns. Returns (Replay, instances by coin,
    limitations)."""
    quotes = account["execution"] == "quotes"
    inputs, limitations, settled, stamps = plan(rows, window, strategy, pool, quotes, metrics, kline_flow)
    # Keep the trusted plan outside source instances: their attributes and diagnostics are mutable.
    trade_start_by_strategy = {given.strategy_id: given.trade_start_ns for _, given in inputs}
    engine = BacktestEngine(BacktestEngineConfig(
        trader_id=TraderId(account["trader_id"]),
        logging=LoggerConfig(stdout_level=LogLevel.WARNING, print_config=False),
        # Paper's and Live's cache: the declared history fits and one tick a contract is kept (#5269).
        cache=history.cache_config(strategy.warmup),
        data_engine=DataEngineConfig(time_bars_timestamp_on_close=account["time_bars_timestamp_on_close"],
                                     time_bars_skip_first_non_full_bar=account["time_bars_skip_first_non_full_bar"],
                                     validate_data_sequence=account["validate_data_sequence"]),
        risk_engine=RiskEngineConfig(max_order_submit_rate=account["max_order_submit_rate"]),
        # Declared histories are requested from the export.
        catalogs=[DataCatalogConfig(path=str(row["catalog_path"])) for row in rows] if strategy.warmup else [],
    ))
    add_venue(engine, fee_model(rows), account)
    rates = (account["initial_margin_rate"], account["maintenance_margin_rate"])
    for row in rows:
        engine.add_instrument(with_margins(row["instrument"], rates))
    set_caps({str(row["instrument_id"]): (row["instrument"].info or {}).get(MARKET_CAP) for row in rows})
    OBSERVERS.clear()
    SHUTDOWN.clear()
    strategy_runtime.begin_run(output_dir, {kind: {str(row["instrument_id"]) for row in rows if count in row["counts"]}
                                            for kind, count in (("TradeTick", "trade"), ("Metrics", "metrics"),
                                                                (flow.KIND, "kline_flow"))})
    ROWS.clear()
    ROWS.update({str(row["instrument_id"]): row for row in rows})
    if any(period != "1-MINUTE" for period, _ in strategy.warmup):
        engine.add_actor(history.WarmupActor())
    for _, given in inputs:
        engine.add_strategy(configure_strategy(strategy, given))
    observer = capital_observer(tuple(str(row["instrument_id"]) for row in rows), output_dir / report.EXPOSURES,
                                tuple(str(row["instrument_id"]) for row in rows if row["episode"] is not None))
    engine.add_actor(observer)
    account_report = report.AccountReport(engine, Venue(account["venue"]), output_dir)
    periods = tuple(period for period, _ in strategy.warmup if period != "1-MINUTE")
    levels: list[Any] = [0, {}]  # the levels given, each contract's last (engine.fill.minute_levels); none with quotes
    events = market_events(rows, window.start_ns, window.end_ns, quotes, periods, None if quotes else levels)
    if held is not None:
        held.begin(rows, window, limitations, held_replay.holding(rows, inputs), (observer.exposures(), account_report))
        events = held.feed(events, lambda instruction: held.advance(*following(instruction), lambda found, at:
                           market_events(found, at[0], at[1], quotes, periods, None if quotes else levels, held=True)))
    if cuts is not None:
        events = cuts.mark(events, settled, trade_start_by_strategy.values())
    del stamps, settled, inputs  # read only to plan and construct: not held through the stream (#4792)
    stream(engine, events, account["chunk_size"], account_report)
    if held is not None:  # the child, ending the run at its cut
        rows, window, limitations = held.rows, held.window, held.limitations
    found = strategy_runtime.breaches()
    if found is not None or SHUTDOWN:  # a source that ended its own run left events unread: no data mismatch
        observer.abandon()
        code, subscriptions = found or ("SOURCE_SHUTDOWN", [f"the source called shutdown_system: {SHUTDOWN[0]!s:.1000}"])
        hint = {"TRADES_NOT_SERVED": ". Replay with --trade-ticks (quote environment) and subscribe through subscribe_data",
                "METRICS_NOT_SERVED": ". Replay with --metrics and subscribe through subscribe_data",
                "KLINE_FLOW_NOT_SERVED": ". Replay with --kline-flow"}.get(code, "")
        raise Refusal(code, "; ".join(subscriptions[:5]) + (
            f"; and {len(subscriptions) - 5} more" if len(subscriptions) > 5 else "") + hint)
    result = engine.get_result()
    skipped = ("kline_flow",) if quotes else ("quote", "kline_flow")  # the export's, of periods not declared too
    expected_iterations = sum(sum(value for key, value in row["counts"].items() if key not in skipped)
                              for row in rows) + levels[0] + warmup.klines_held(rows, periods, window.start_ns, window.end_ns) + sum(
                                  len(flow.stamps(row, warmup.bar_type(row["instrument_id"], period), window.start_ns, window.end_ns - 1))
                                  for row in rows if "kline_flow" in row["counts"] for period in periods)
    if result.iterations != expected_iterations:
        raise Refusal("DATA_COUNT_MISMATCH", f"the engine consumed {result.iterations} events, the export receipts "
                                             f"and its declared klines hold {expected_iterations}")
    strategies = {row["coin"]: strategy_runtime.STRATEGIES.get(str(row["instrument_id"])) for row in rows}
    finished = report.Replay(engine, result, observer, trade_start_by_strategy, account_report)
    finished.observer.finish(finished.cache)
    return finished, strategies, limitations


def main(argv: list[str] | None = None) -> None:
    """engine.main: replay the candidate and write the native reports; any failure exits nonzero.

    An exception that ends a stage before the verdict (the execution binding, loading the strategy,
    reading the inputs, the replay, the reports) is recorded as a runtime failure of that stage, with
    its refusal code, before it goes on."""
    config = parse_configuration(argv)
    if config.describe:
        described = describe(config)
        if config.market_root.is_dir():
            # The precheck mounts the exported inputs: reading the Catalog's instruments and each stream's first
            # event here refuses, before a trial opens, an export this image cannot read (doctor 20261028-11).
            # Live's identity probe mounts no market.
            rows = read_market(config.market_root, list(config.symbols), config.market_day,
                               config.window.start_ns, config.window.end_ns)
            next(iter(market_events(rows, config.window.start_ns, config.window.end_ns,
                                    quotes=config.execution == "quotes")), None)
        print(json.dumps(described, sort_keys=True))
        return
    # parse_configuration refuses a replay without these (REPLAY_ARGUMENT_MISSING); only --describe omits them.
    assert config.output is not None and config.strategy_file is not None and config.strategy_class is not None \
        and config.strategy_sha256 is not None
    # This main's receipts, from its first stage; the replay stage begins the run again there (engine.strategy.begin_run).
    strategy_runtime.clear_failures()
    strategy_runtime.FAILURE_PATH = config.output / "runtime_failures.jsonl"
    stage = "execution_binding"
    try:
        executed = execution_metadata(config)
        effective = effective_configuration(config)
        stage = "load"
        strategy = load_strategy(config.strategy_file, config.strategy_class, config.strategy_sha256)
        stage = "inputs"
        window = config.window
        rows = read_market(config.market_root, list(config.symbols), config.market_day, window.start_ns,
                           window.end_ns)
        universe = read_universe(config.universe_path, list(config.symbols))
        config.output.mkdir(parents=True, exist_ok=True)
        stage = "replay"
        account = execution_account(config.execution, config.margin_rates, config.starting_balance, config.leverage)
        held = held_replay.Held(config.held, config.output) if config.held is not None else None
        following = held_replay.Following(config, strategy, account, window, plan) if held is not None else None
        finished, strategies, limitations = replay(rows, window, strategy, universe, config.output, account,
                                                   metrics=config.metrics, kline_flow=config.kline_flow,
                                                   cuts=recovery.cuts(config.recovery_check),
                                                   held=held, following=following)
        output = config.output
        if held is not None:  # the child at a cut writes in the cut's directory; a parent the run ended, in its own
            rows, window = held.rows, held.window
            if held.child:
                output = held.cut_dir()
                held_replay.KEPT.append((finished, strategies, rows))
        stage = "reports"
        identity = {
            **strategy_metadata(strategy), **runtime_source_metadata(), **executed,
            "effective_config_sha256": effective.digest,
            "engine_version": importlib.metadata.version("nautilus_trader"),
            "market_day": following.market_day if following is not None else config.market_day,
        }
        _, findings = report.write_native_reports(output, finished, strategies, rows, identity, window,
                                                  account, limitations, report.mark_timestamps(rows))
        if config.recovery_check and not findings and not strategy_runtime.FAILURES:
            stage = "recovery_check"
            recovery.check(config, rows, window, strategy, universe, account, finished, replay, _runner_class)
    except Exception as exc:
        strategy_runtime.execution_failure(stage, exc, None)
        raise
    finally:
        try:
            if strategy_runtime.FAILURES:
                strategy_runtime.write_failures()  # the final counts
        except Exception as error:  # the failure that ends the run must stay the one raised
            print(f"runtime failure receipts not written: {error}", file=sys.stderr)
    if strategy_runtime.FAILURES:
        shown = strategy_runtime.FAILURES[:20]
        raise Refusal("NATIVE_EXECUTION_FAILED", "; ".join(
            f"{item['exception_type']} in {item['stage']} ({item['instrument_id']}) x{item['count']}"
            for item in shown) + (f"; and {len(strategy_runtime.FAILURES) - 20} more records" if len(strategy_runtime.FAILURES) > 20 else ""))
    if findings:
        raise Refusal("INTEGRITY_FINDINGS", "; ".join(findings[:20]) + (f"; and {len(findings) - 20} more"
                                                                         if len(findings) > 20 else ""))


if __name__ == "__main__":
    # Run inside the importable module, so the Node finds this process's strategy and observer registries.
    from engine.run import main as run_main
    from engine import held as held_child
    held_child.run(run_main)
