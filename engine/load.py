"""Load what one replay needs: the verified strategy source and its run identity, the exported market
inputs, universe membership, the source's self-reported diagnostics, and the
lifecycle events checked against the coverage receipt."""

from __future__ import annotations

from datetime import UTC, datetime
import difflib
import hashlib
import importlib.util
import inspect
import json
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

from nautilus_trader.execution import MakerTakerFeeModel
from nautilus_trader.model import CryptoPerpetual, InstrumentId
from nautilus_trader.persistence import ParquetDataCatalog
from nautilus_trader.trading import Strategy

from engine import source_check
from engine.tracks import TRACKS
from engine.warmup import FUNDING, absent_klines, declared as declared_warmup, declared_funding, flow_lacking, short_klines
from engine.config import (EXECUTION_BAR_MINUTES, KLINE_VOLUME_SHORT, METRICS_RHYTHMS, MINUTE_NS, RUNTIME_CONTRACT,
                           Refusal, Window, month_end_ns, parse_window, read_regular_file, utc_text)


TIMEFRAME = f"{EXECUTION_BAR_MINUTES}m"
LIFECYCLE_COUNTS = ("instrument_close", "instrument_status")
COVERAGE_FORMAT = "execution-input-coverage-v1"
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


# Strategy

ENVIRONMENT_NAMES = ("QUOTE_EXECUTION", "INITIAL_MARGIN_RATE", "MAINTENANCE_MARGIN_RATE")
DECLARATIONS: dict[str, type] = {"WARMUP": dict, "METRICS": str}


@dataclass(frozen=True)
class LoadedStrategy:
    source_path: Path
    content_hash: str
    entry_class: str
    strategy_class: type[Strategy]
    warmup: tuple[tuple[str, int], ...] = ()  # engine.warmup.declared
    funding: int = 0  # engine.warmup.declared_funding
    metrics: str = "5-MINUTE"  # METRICS: which rows of open interest and ratios it gets (engine.config.METRICS_RHYTHMS)


def declared_text(strategy: LoadedStrategy) -> dict:
    """The source's WARMUP as it declared it."""
    return dict(strategy.warmup) | ({FUNDING: strategy.funding} if strategy.funding else {})


def refuse_unanswered(source: bytes, module: ModuleType, strategy_class: type) -> None:
    """Refuse a name the source gives the runner that nothing answers to, which would leave it trading on less than its author
    wrote (#6911): an `on_...` method no run calls, a declaration at module level, on `self` or under another name than the ones
    read. A name the source itself reads is its own."""
    read = source_check.read_names(source)
    classes = [cls for cls in strategy_class.__mro__ if cls.__module__ == module.__name__]
    for name in sorted({name for cls in classes for name, value in vars(cls).items() if name.startswith("on_") and callable(value)} - read):
        if not hasattr(Strategy, name):
            near = difflib.get_close_matches(name, [known for known in dir(Strategy) if known.startswith("on_")], 1)
            raise Refusal("CALLBACK_UNKNOWN", f"no run calls {name} and the source never does"
                          + (f"; the native callback is {near[0]}" if near else ""))
    for holder in (*classes, module):
        for name, value in vars(holder).items():
            near = difflib.get_close_matches(name.upper().replace("_", ""), DECLARATIONS, 1, 0.85)
            if near and name not in read and isinstance(value, DECLARATIONS[near[0]]) and (holder is module or name != near[0]):
                raise Refusal("DECLARATION_UNKNOWN", f"{name} is read by no run and not by the source: declare {near[0]} in the "
                                                     "strategy class, or give it a name that is not so near")
    for name in sorted(source_check.set_on_self(source) & set(DECLARATIONS) - read):
        raise Refusal("DECLARATION_UNKNOWN", f"{name} is read from the strategy class before an instance sets it: declare it there")
    strategy_class._runner_publishes = "publish_data" in read  # type: ignore[attr-defined]  # Subscriptions.subscribe_data


def load_strategy(
    source_path: Path,
    entry_class: str,
    expected_content_hash: str,
) -> LoadedStrategy:
    """engine.load_strategy: execute exactly hash-checked source bytes that pass the source check
    (engine.source_check) and resolve a native class. The fixed runtime image supplies the execution boundary
    (no network, read-only inputs)."""
    if not isinstance(expected_content_hash, str) or not _SHA256.fullmatch(expected_content_hash):
        raise Refusal("CONTENT_HASH_INVALID", "strategy SHA-256 must be 64 lowercase hexadecimal characters")
    if not isinstance(entry_class, str) or not entry_class.isidentifier():
        raise Refusal("ENTRY_CLASS_INVALID", "strategy class must be one Python class name")
    source = read_regular_file(source_path)
    actual_sha256 = hashlib.sha256(source).hexdigest()
    if actual_sha256 != expected_content_hash:
        raise Refusal("CONTENT_HASH_MISMATCH", "strategy SHA-256 differs from the published source")
    source_check.check(source)
    source_path = source_path.resolve()
    module_name = f"_strategy_{actual_sha256}"
    module = sys.modules.get(module_name)
    if module is None:
        module = ModuleType(module_name)
        module.__file__ = str(source_path)
        module.__package__ = ""
        module.__spec__ = importlib.util.spec_from_loader(module_name, loader=None)
        sys.modules[module_name] = module
        try:
            exec(compile(source, str(source_path), "exec"), module.__dict__)
        except Exception as exc:
            sys.modules.pop(module_name, None)
            raise Refusal("SOURCE_EXECUTION_FAILED", f"{type(exc).__name__}: {exc}") from exc
        except BaseException:
            sys.modules.pop(module_name, None)
            raise
    strategy_class = getattr(module, entry_class, None)
    if (
        not inspect.isclass(strategy_class)
        or strategy_class is Strategy
        or not issubclass(strategy_class, Strategy)
        or strategy_class.__module__ != module_name
    ):
        raise Refusal("ENTRY_CLASS_INVALID", "strategy entry class must be declared here and extend native Strategy")
    for name in ("replay_diagnostics", "replay_integrity_findings"):
        if not callable(getattr(strategy_class, name, None)):
            raise Refusal("HOOK_MISSING", f"{RUNTIME_CONTRACT} strategy requires {name}")
    refuse_unanswered(source, module, strategy_class)
    warmup = declared_warmup(strategy_class)
    rhythm = getattr(strategy_class, "METRICS", "5-MINUTE")
    if not isinstance(rhythm, str) or rhythm not in METRICS_RHYTHMS:
        raise Refusal("METRICS_INVALID", f"METRICS is {rhythm!r}: one of {', '.join(METRICS_RHYTHMS)}")
    if getattr(strategy_class, "USES_STOP_LOSS", True) is not True:
        raise Refusal("STOP_LOSS_REQUIRED", "every source protects its positions with a stop: USES_STOP_LOSS is True "
                                            "or absent")
    stopping = [cls.__name__ for cls in strategy_class.__mro__
                if cls.__module__ == module_name and "on_stop" in vars(cls)]
    if stopping:
        raise Refusal("ON_STOP_DEFINED", f"{', '.join(stopping)} defines on_stop; the runner ends every run itself")
    declared = [name for name in ENVIRONMENT_NAMES if hasattr(strategy_class, name)]
    if declared:
        raise Refusal("ENVIRONMENT_DECLARED", "the execution environment is the runner's --execution and margin rates, "
                                              "not the source's " + ", ".join(declared))
    return LoadedStrategy(source_path, actual_sha256, entry_class, strategy_class, warmup,
                          declared_funding(strategy_class), rhythm)


def strategy_metadata(loaded: LoadedStrategy) -> dict:
    """engine.strategy_metadata: the run identity of the verified source, its hash and entry class."""
    return {"source_sha256": loaded.content_hash, "strategy_entry_class": loaded.entry_class}


RESERVED_DIAGNOSTICS = {"coin", "instrument", "quantity", "counts", "positions"}


def diagnostics(strategy: Strategy) -> dict:
    """engine.diagnostics: the source's own counters, kept apart from the native report facts."""
    value = strategy.replay_diagnostics()  # type: ignore[attr-defined]  # load_strategy refuses a source without it
    if not isinstance(value, dict):
        raise Refusal("DIAGNOSTICS_NOT_DICT", f"strategy diagnostics are a {type(value).__name__}, not a dict")
    if RESERVED_DIAGNOSTICS.intersection(value):
        raise Refusal("DIAGNOSTICS_RESERVED_KEY", "strategy diagnostics must not replace native report facts: "
                      + ", ".join(sorted(RESERVED_DIAGNOSTICS.intersection(value))))
    try:
        json.dumps(value, allow_nan=True)
    except (TypeError, ValueError) as exc:
        raise Refusal("DIAGNOSTICS_NOT_JSON", f"strategy diagnostics are not JSON: {exc}") from exc
    return value


# Inputs: a market day exported as one Catalog per contract (market/export.py)

def coin(symbol: str, episode: int | None = None) -> str:
    """The contract's short name: BTCUSDT -> BTC, 1000PEPEUSDT -> PEPE (a leading 1000 before letters);
    a lifecycle episode n of a reused ticker adds _E<n>."""
    base = symbol.removesuffix("USDT")
    name = base[4:] if base.startswith("1000") and base[4:5].isalpha() else base
    return name + (f"_E{episode}" if episode is not None else "")


def strategy_id(symbol: str, episode: int | None = None) -> str:
    """Nautilus identifiers are ASCII; a non-ASCII coin is spelled by its UTF-8 bytes."""
    name = coin(symbol)
    name = name if name.isascii() else "X" + name.encode().hex().upper()
    return f"R1-{name}" + (f"_E{episode}" if episode is not None else "")


def termination(episode: dict) -> int | None:
    """engine.termination: the earliest CLOSE status or InstrumentClose (delisting settlement) of an episode."""
    found = [int(event["ts_event"]) for event in episode.get("events") or ()
             if event.get("type") == "InstrumentClose" or event.get("action") == "CLOSE"]
    return min(found) if found else None


def trading_end(episode: dict | None, end_ns: int) -> int:
    """The earlier of `end_ns` and the episode's termination."""
    found = termination(episode) if episode else None
    return end_ns if found is None else min(end_ns, found)


def episode_bounds(episode: dict | None) -> tuple[int, int | None]:
    """When an episode's membership may begin and when it stops: at the listing and at the termination or an earlier
    PRE_CLOSE (None: neither). After a derived halt (no source) it begins with the next UTC month: the month's members
    were fixed at its start, when the contract did not trade."""
    if episode is None:
        return 0, None
    low = episode.get("start_ns") or 0
    if low and episode.get("sources") == []:
        low = month_end_ns(low)
    stops = [termination(episode), *(int(event["ts_event"]) for event in episode.get("events") or ()
                                     if event.get("action") == "PRE_CLOSE")]
    return low, min((stop for stop in stops if stop is not None), default=None)


def episode_membership(intervals: tuple[tuple[int, int], ...], episode: dict | None) -> tuple[tuple[int, int], ...]:
    """engine.episode_membership: membership cut at its episode_bounds; empty intervals are dropped."""
    low, high = episode_bounds(episode)
    return _cut(intervals, low, high)


def _cut(intervals, low: int, high: int | None) -> tuple[tuple[int, int], ...]:
    cut = ((max(start, low), end if high is None else min(end, high)) for start, end in intervals)
    return tuple((start, end) for start, end in cut if start < end)


def noticed(episode: Mapping | None) -> int | None:
    """When the Paper or Live run a comparison replays gave its source the PRE_CLOSE: the one a derived episode holds."""
    if not episode or episode.get("sources") != []:
        return None
    return next((event["ts_event"] for event in episode["events"] if event.get("action") == "PRE_CLOSE"), None)


def source_membership(intervals, episode, start_ns: int, end_ns: int) -> tuple[list[list[int]], int | None]:
    """What KnownMembership reads for an instance from `start_ns`: its contract's whole intervals from there on, and when
    they stop. A window that ends (`end_ns`) inside a month cut the file there, where the month's members stay so to its
    end. The run of a comparison's notice knew the pool's own intervals."""
    low, stop = (0, at) if (at := noticed(episode)) is not None else episode_bounds(episode)
    return [[start, month_end_ns(end - 1) if end == end_ns else end]
            for start, end in _cut(intervals, max(low, start_ns), None)], stop


class KnownMembership(Sequence):
    """A contract's `universe_membership` in a replay, as Paper and Live give it (engine.membership): `intervals` to the
    end of the current UTC month, and cut at `stop_ns`, the delisting's PRE_CLOSE or else the end of its trading, only
    from then on (#6590). A month's last kline, stamped a millisecond before the next month, reaches a run in that
    month, so the month grows then. Before `start_ns`, while the source is built and warmed, it is what holds there.
    `now`: the source's clock, None while the source is built."""

    def __init__(self, intervals, start_ns: int, stop_ns: int | None):
        self._intervals, self._start_ns, self._stop_ns = intervals, start_ns, stop_ns
        self.now: Callable[[], int] | None = None
        self._view: tuple[tuple[int, int], ...] = ()
        self._until = 0  # when the view next changes

    def _held(self) -> tuple[tuple[int, int], ...]:
        at = self._start_ns if self.now is None else max(self.now(), self._start_ns)
        if at >= self._until:
            month, stop = month_end_ns(at + 1_000_000), self._stop_ns
            known = stop is None or at >= stop
            self._view = _cut(self._intervals, 0, month if stop is None or not known else min(month, stop))
            self._until = month - 1_000_000 if stop is None or known else min(month - 1_000_000, stop)
        return self._view

    def __getitem__(self, index):
        return self._held()[index]

    def __len__(self) -> int:
        return len(self._held())

    def __iter__(self):
        return iter(self._held())

    def __repr__(self) -> str:
        return repr(self._held())


def run_end(coverage: Mapping, symbol: str, end: int) -> int:
    """When the Paper run of a coverage receipt saw the contract delisted (its run_settlements, {symbol: [when (ns),
    price or None]}), else `end`."""
    return ((coverage.get("input_identity") or {}).get("run_settlements") or {}).get(symbol, [end])[0]


def _settled_span(piece, episode, settled: Mapping) -> bool:
    """Whether the episode ends at the settlement (time, price) the replay's Paper run made of the contract (`settled`,
    the coverage receipt's run_settlements by symbol): the CLOSE status, then the InstrumentClose."""
    given = settled.get(episode.get("symbol"))
    kinds = [event.get("type") if isinstance(event, dict) else None for event in episode["events"]]
    return (isinstance(given, list | tuple) and kinds == ["InstrumentStatus", "InstrumentClose"]
            and [event.get("ts_event") for event in episode["events"]] == [given[0]] * 2
            and Decimal(episode["events"][1]["close_price"]) == Decimal(given[1]))


def _unnoticed(piece, noticed: Mapping):
    """The piece without the PRE_CLOSE at its episode's start that the comparison's run gave its source (`noticed`, the
    coverage receipt's run_notices: {symbol: when (ns)}); any other stays, and _derived_span refuses it."""
    episode = piece.get("episode") if isinstance(piece, dict) else None
    if not noticed or not isinstance(episode, dict):
        return piece
    events = episode.get("events")
    if not isinstance(events, list) or not events or not isinstance(events[0], dict):
        return piece
    given = {"type": "InstrumentStatus", "action": "PRE_CLOSE", "instrument_id": piece.get("instrument_id"),
             "ts_event": noticed.get(episode.get("symbol"))}
    if given["ts_event"] is None or any(events[0].get(key) != value for key, value in given.items()):
        return piece
    return {**piece, "episode": {**episode, "events": events[1:]}}


def _derived_span(piece, settled: Mapping) -> bool:
    """Whether a piece's episode is one the exporter derived from stored trades (no evidence bundle): no source, no
    exported bar before its start, and at most one event, a CLOSE status (no price) at the close of
    its last exported bar, or with no bar in the window; or a Paper run's own settlement at or after it
    (_settled_span)."""
    episode = piece.get("episode") if isinstance(piece, dict) else None
    if (not isinstance(episode, dict) or episode.get("sources") != [] or type(episode.get("start_ns")) is not int
            or not isinstance(episode.get("events"), list) or len(episode["events"]) > (2 if settled else 1)
            or episode.get("instrument_id") != piece.get("instrument_id")):
        return False
    start, first, last = episode["start_ns"], piece.get("first_bar_ns"), piece.get("last_bar_ns")
    if first is not None and first < start:
        return False
    if not episode["events"]:
        return True
    event = episode["events"][0]
    if len(episode["events"]) == 2:
        return _settled_span(piece, episode, settled) and event.get("instrument_id") == piece.get("instrument_id") and (
            last is None or event["ts_event"] > last)
    return (isinstance(event, dict) and event.get("type") == "InstrumentStatus" and event.get("action") == "CLOSE"
            and event.get("instrument_id") == piece.get("instrument_id")
            and type(event.get("ts_event")) is int and (last is None or event["ts_event"] == last + 1_000_000))


def derived_instruments(pieces, settled: Mapping | None = None, noticed: Mapping | None = None) -> set[str]:
    """engine.derived_instruments: the instruments of a contract's exported pieces whose episodes the exporter derived
    from where its stored trades end and resume: the contract's one piece, which then stops or resumes in the window,
    or numbered pieces in time order, each but the last stopped before the next starts. Empty otherwise.
    `settled`: the settlements of the Paper run a comparison replays, the one source of a derived price;
    `noticed`: when a Paper or Live run gave each contract's PRE_CLOSE, the one source of a derived one."""
    if not isinstance(pieces, list) or not pieces or not all(
            _derived_span(_unnoticed(piece, noticed or {}), settled or {}) for piece in pieces):
        return set()
    if len(pieces) == 1:
        episode = pieces[0]["episode"]
        ok = pieces[0].get("index") is None and bool(episode["start_ns"] or episode["events"])
    else:
        ok = all(piece.get("index") == number for number, piece in enumerate(pieces, start=1)) and all(
            (stop := termination(before["episode"])) is not None and 0 < stop < after["episode"]["start_ns"]
            for before, after in zip(pieces, pieces[1:], strict=False))
    return {piece["instrument_id"] for piece in pieces} if ok else set()


def entry_windows(coverage: dict, summary: dict) -> dict[str, tuple[tuple[int, int], ...]]:
    """engine.entry_windows: each exported instrument's entry intervals from trusted input receipts.

    Membership is intersected with its episode and the input window. Overlapping or adjacent
    intervals form one interval; an empty membership permits only reduce-only orders.
    """
    if not isinstance(coverage, dict) or coverage.get("format") != COVERAGE_FORMAT:
        raise ValueError("input-coverage.json is missing or has an unknown format")
    config = coverage["effective_config"]
    window = parse_window(config["start"], config["trade_start"], config["end"])
    stated = parse_window(summary["input_start_utc"], summary["period_start_utc"], summary["period_end_utc"])
    membership = coverage["membership"]
    if (window != stated or coverage["input_identity"]["market_day"] != summary["market_day"]
            or membership["market_day"] != summary["market_day"]):
        raise ValueError("entry scope window or market day differs from the summary")
    members = membership["membership"]
    if not isinstance(members, dict) or not isinstance(coverage["export_receipts"], dict):
        raise ValueError("input receipt has no membership or export mapping")
    allowed = {}
    for symbol, receipt in coverage["export_receipts"].items():
        intervals = members.get(symbol, [])
        if not isinstance(intervals, list) or any(
                not isinstance(pair, list) or len(pair) != 2 or any(type(value) is not int for value in pair)
                or pair[0] >= pair[1] for pair in intervals):
            raise ValueError(f"{symbol}: membership is not a list of nonempty integer intervals")
        pieces = receipt["pieces"]
        if not isinstance(pieces, list) or not pieces:
            raise ValueError(f"{symbol}: no exported instances")
        identity = coverage["input_identity"]
        derived = derived_instruments(pieces, identity.get("run_settlements"), identity.get("run_notices"))
        for piece in pieces:
            instrument, episode = piece["instrument_id"], piece.get("episode")
            if not isinstance(instrument, str) or not instrument or instrument in allowed:
                raise ValueError(f"{symbol}: exported instrument is missing or repeats")
            if episode is not None:
                if (not (coverage["input_identity"].get("lifecycle_bundle") or instrument in derived)
                        or not isinstance(episode, dict) or episode["instrument_id"] != instrument
                        or type(episode["start_ns"]) is not int):
                    raise ValueError(f"{symbol}: episode is not the trusted exported instrument")
                for event in episode["events"]:
                    if str(_native_lifecycle(event).instrument_id) != instrument:
                        raise ValueError(f"{symbol}: lifecycle event changes instrument")
            clipped: list[tuple[int, int]] = []
            for low, high in sorted(episode_membership(tuple(map(tuple, intervals)), episode)):
                low, high = max(low, window.start_ns), min(high, window.end_ns)
                if low >= high:
                    continue
                if clipped and low <= clipped[-1][1]:
                    clipped[-1] = (clipped[-1][0], max(high, clipped[-1][1]))
                else:
                    clipped.append((low, high))
            allowed[instrument] = tuple(clipped)
    if not allowed:
        raise ValueError("input receipt names no exported instrument")
    return allowed



def read_market(market_root: Path, symbols: list[str], market_day: str, start_ns: int, end_ns: int) -> list[dict]:
    """engine.read_market: each contract's export receipt checked against the market day, the window and the
    one-minute timeframe, and one row per exported piece (the contract, or each lifecycle episode of a
    reused ticker) with its Catalog's one instrument."""
    rows = []
    for symbol in symbols:
        path = market_root / symbol
        receipt = json.loads((path / "export.json").read_text(encoding="utf-8"))
        if ((receipt.get("market_day"), receipt.get("start_ns"), receipt.get("end_ns"), receipt.get("timeframe"))
                != (market_day, start_ns, end_ns, TIMEFRAME)):
            raise Refusal("MARKET_RECEIPT_MISMATCH", f"{symbol}: the export is not market day {market_day} over the "
                                                     f"replay window in {TIMEFRAME} bars")
        if receipt.get("historical_terms") != "CURRENT_SNAPSHOT_APPROXIMATION":
            raise Refusal("TERMS_APPROXIMATION_MISSING", f"{symbol}: the receipt has no historical-terms mark")
        pieces = receipt.get("pieces")
        if not isinstance(pieces, list) or not pieces:
            raise Refusal("EPISODE_MAPPING_MISMATCH", f"{symbol}: the receipt lists no exported piece")
        for number, piece in enumerate(pieces, start=1):
            if not isinstance(piece, dict):
                raise Refusal("EPISODE_MAPPING_MISMATCH", f"{symbol}: piece {number} is not episode-{number}")
            index = piece.get("index")
            single = index is None and len(pieces) == 1
            if not single and (index != number or piece.get("catalog_dir") != f"episode-{number}"):
                raise Refusal("EPISODE_MAPPING_MISMATCH", f"{symbol}: piece {number} is not episode-{number}")
            if single and piece.get("catalog_dir") != "":
                raise Refusal("EPISODE_MAPPING_MISMATCH", f"{symbol}: its one piece is not the contract directory")
            catalog_path = path / piece["catalog_dir"] if piece["catalog_dir"] else path
            instrument_id = InstrumentId.from_str(piece["instrument_id"])
            instruments = ParquetDataCatalog(str(catalog_path)).instruments(instrument_ids=[str(instrument_id)])
            if len(instruments) != 1 or instruments[0].quote_currency.code != "USDT":
                raise Refusal("INSTRUMENT_NOT_UNIQUE", f"{symbol}: one Binance USDT instrument is required")
            counts = {key: piece["counts"][key] for key in ("last", "mark", "funding")}
            counts.update({key: piece["counts"][key] for key in LIFECYCLE_COUNTS if piece["counts"].get(key)})
            # Every receipt counts quotes, if only 0; the others only what was asked for, then even 0.
            counts.update({name: piece["counts"][name] for name in TRACKS
                           if piece["counts"].get(name) or name != "quote" and name in piece["counts"]})
            rows.append({"symbol": symbol, "coin": coin(symbol, index), "strategy_id": strategy_id(symbol, index),
                         "catalog_path": catalog_path, "receipt": receipt, "piece": piece,
                         "instrument": instruments[0], "instrument_id": instrument_id, "counts": counts,
                         "episode": piece.get("episode")})
    names = [row["coin"] for row in rows]
    if len(set(names)) != len(names) or len({row["strategy_id"] for row in rows}) != len(rows):
        raise Refusal("CONTRACT_NAME_COLLISION", "contracts must have distinct short names and strategy identifiers")
    return rows


def terms_approximations(rows: list[dict], end_ns: int) -> list[str]:
    """CURRENT_SNAPSHOT_APPROXIMATION limitations: each contract whose terms were observed after the
    window's end (a market imported after the fact), named with its observation time."""
    found = {}
    for row in rows:
        observed = row["receipt"].get("terms_observed_at")
        if isinstance(observed, int) and observed * 1_000_000 >= end_ns and row["symbol"] not in found:
            found[row["symbol"]] = (f"CURRENT_SNAPSHOT_APPROXIMATION: {row['symbol']} trades on terms observed at "
                                    f"{utc_text(observed * 1_000_000)} (observed_at {observed}), after the window end "
                                    f"{utc_text(end_ns)}")
    return list(found.values())


DAY_NS = 86_400_000_000_000


# Lifecycle (engine.lifecycle_events): the native InstrumentStatus and InstrumentClose events of a replay,
# rebuilt from the coverage receipt's export episodes and checked against the native summary's counts.

def _native_lifecycle(event: dict):
    from nautilus_trader.model import InstrumentClose, InstrumentStatus
    kind = event.get("type") if isinstance(event, dict) else None
    builders: dict[object, Callable[[dict], Any]] = {"InstrumentStatus": InstrumentStatus.from_dict,
                                                     "InstrumentClose": InstrumentClose.from_dict}
    native = builders.get(kind)
    if native is None:
        raise Refusal("LIFECYCLE_EVENT_INVALID", f"unknown lifecycle event type {kind!r}")
    try:
        built = native(dict(event))
    except Exception as exc:
        raise Refusal("LIFECYCLE_EVENT_INVALID", f"{kind} cannot be built natively: {exc}") from exc
    if built.ts_event != built.ts_init:
        raise Refusal("LIFECYCLE_EVENT_INVALID", f"{kind} of {built.instrument_id} has ts_event != ts_init")
    if kind == "InstrumentClose" and (built.close_type.name != "CONTRACT_EXPIRED"
                                      or built.close_price.as_decimal() <= 0):
        raise Refusal("LIFECYCLE_EVENT_INVALID", f"InstrumentClose of {built.instrument_id} is not a positive "
                                                 "CONTRACT_EXPIRED close")
    return built


def _native_counts(summary: dict) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}
    for coin_row in summary.get("per_coin") or ():
        instrument = coin_row.get("instrument") if isinstance(coin_row, dict) else None
        values = (coin_row.get("counts") or {}) if isinstance(coin_row, dict) else {}
        found = {key: values.get(key, 0) for key in LIFECYCLE_COUNTS}
        if (not isinstance(instrument, str) or instrument in counts
                or any(type(value) is not int or value < 0 for value in found.values())):
            raise Refusal("LIFECYCLE_NATIVE_COUNT_INVALID", f"the lifecycle counts of {instrument} are not "
                                                            "nonnegative integers of one instance")
        counts[instrument] = found
    return counts


def lifecycle_events(coverage: dict, summary: dict) -> tuple[dict, ...]:
    """engine.lifecycle_events: the window's terminations (InstrumentClose, InstrumentStatus CLOSE) by clock, each
    with its episode's `sources` (none for a derived one). Without a lifecycle bundle every native count must be zero
    except a derived piece's (engine.derived_instruments).
    With a bundle or a derived piece, the receipt's window and market day equal the summary's, each counted instance
    has exactly one exported episode whose counts equal the native counts, and every event in the window is a native
    event.
    """
    native = _native_counts(summary)
    identity = coverage.get("input_identity") if isinstance(coverage, dict) else None
    bundle = isinstance(identity, dict) and bool(identity.get("lifecycle_bundle"))
    receipts = coverage["export_receipts"] if isinstance(coverage, dict) and isinstance(
        coverage.get("export_receipts"), dict) else {}
    given = identity if isinstance(identity, dict) else {}
    derived = {instrument for receipt in receipts.values() if isinstance(receipt, dict)
               for instrument in derived_instruments(receipt.get("pieces"), given.get("run_settlements"),
                                                     given.get("run_notices"))}
    if not bundle:
        nonzero = sorted(instrument for instrument, values in native.items()
                         if any(values.values()) and instrument not in derived)
        if nonzero:
            raise Refusal("LIFECYCLE_BUNDLE_MISSING", f"lifecycle events without a lifecycle bundle: {nonzero}")
        if not derived:
            return ()
    config = coverage["effective_config"] if isinstance(coverage.get("effective_config"), dict) else {}
    try:  # unvalidated JSON: a value that is not a string fails parse_window, as the except below records
        window = parse_window(config.get("start"), None, config.get("end"))  # type: ignore[arg-type]
        stated = parse_window(summary.get("input_start_utc"), None,  # type: ignore[arg-type]
                              summary.get("period_end_utc"))  # type: ignore[arg-type]
    except (Refusal, TypeError, AttributeError) as exc:
        raise Refusal("LIFECYCLE_COVERAGE_MISMATCH", f"the receipt or summary window does not parse: {exc}") from exc
    if (coverage.get("format") != COVERAGE_FORMAT
            or (window.start_ns, window.end_ns) != (stated.start_ns, stated.end_ns)
            or not isinstance(identity, dict) or identity.get("market_day") != summary.get("market_day")):
        raise Refusal("LIFECYCLE_COVERAGE_MISMATCH", "the coverage receipt's format, window or market day differs "
                                                     "from the native summary")
    represented: dict[str, dict] = {}
    for symbol, receipt in receipts.items():
        if not isinstance(receipt, dict) or not isinstance(receipt.get("pieces"), list):
            raise Refusal("LIFECYCLE_COUNT_MISMATCH", f"{symbol} has no export receipt")
        for piece in receipt["pieces"]:
            episode = piece.get("episode") if isinstance(piece, dict) else None
            if episode is None:
                continue
            if not bundle and piece.get("instrument_id") not in derived:
                raise Refusal("LIFECYCLE_BUNDLE_MISSING", f"{symbol}: an episode without a lifecycle bundle")
            instrument = piece.get("instrument_id")
            if not isinstance(episode, dict) or episode.get("instrument_id") != instrument or instrument in represented:
                raise Refusal("LIFECYCLE_COUNT_MISMATCH", f"{symbol}: the episode is not the one instance {instrument}")
            counted = piece.get("counts") or {}
            if any(counted.get(key, 0) != native.get(instrument, {}).get(key, 0) for key in LIFECYCLE_COUNTS):
                raise Refusal("LIFECYCLE_COUNT_MISMATCH", f"{symbol}: receipt lifecycle counts differ from the native "
                                                          "counts")
            represented[instrument] = {"episode": episode, "counts": counted}
    for instrument, values in native.items():
        if any(values.values()) and instrument not in represented:
            raise Refusal("LIFECYCLE_COUNT_MISMATCH", f"{instrument} counts lifecycle events but has no episode")
    found, seen = [], set()
    for instrument, item in represented.items():
        inside, sources = {key: 0 for key in LIFECYCLE_COUNTS}, list(map(str, item["episode"].get("sources") or ()))
        for event in item["episode"].get("events") or ():
            built = _native_lifecycle(event)
            if str(built.instrument_id) != instrument:
                raise Refusal("LIFECYCLE_EVENT_INVALID",
                              f"an event of {built.instrument_id} is in {instrument}'s episode")
            if not window.start_ns <= built.ts_event < window.end_ns:
                continue
            kind = event["type"]
            inside["instrument_close" if kind == "InstrumentClose" else "instrument_status"] += 1
            terminal = kind == "InstrumentClose" or built.action.name == "CLOSE"
            if not terminal:
                continue
            key = (kind, instrument, built.ts_event)
            if key in seen:
                raise Refusal("LIFECYCLE_DUPLICATE_EVENT", f"{kind} of {instrument} at {built.ts_event} repeats")
            seen.add(key)
            found.append({"type": kind, "instrument_id": instrument, "ts_event": int(built.ts_event),
                          "action": "CLOSE" if kind == "InstrumentStatus" else None, "sources": sources,
                          "close_price": str(built.close_price) if kind == "InstrumentClose" else None})
        if any(inside[key] != item["counts"].get(key, 0) for key in LIFECYCLE_COUNTS):
            raise Refusal("LIFECYCLE_COUNT_MISMATCH", f"{instrument}: the episode's events in the window differ from "
                                                      "the receipt counts")
    return tuple(sorted(found, key=lambda value: (value["ts_event"], value["instrument_id"], value["type"])))


DATA_DIRECTORIES = {"Bar": "bars", "MarkPriceUpdate": "mark_prices",
                    **{track.type_name: track.directory for track in TRACKS.values()}}
FILED = {track.type_name: track.filed for track in TRACKS.values() if track.filed}


def catalog_files(row: dict, kind: str) -> list[str]:
    """The export's Catalog files of one stream of a contract piece, in order."""
    root = Path(row["catalog_path"]) / "data" / DATA_DIRECTORIES[kind]
    return [str(path) for path in sorted(root.glob("*/*.parquet"))]


def file_bounds(path: str) -> tuple[int, int] | None:
    """The first and last ts_init of one Catalog file (sorted by ts_init), from its row group statistics."""
    import pyarrow.parquet as parquet
    metadata = parquet.ParquetFile(path).metadata
    column = metadata.schema.names.index("ts_init")
    found = [(group.column(column).statistics.min_raw, group.column(column).statistics.max_raw)
             for group in (metadata.row_group(index) for index in range(metadata.num_row_groups)) if group.num_rows]
    return (int(found[0][0]), int(found[-1][1])) if found else None


def rows_absent(planned: list[tuple[dict, int]], end: int, kind: str, words: str) -> list[str]:
    """The limitation naming the contracts of `planned` (row, trade start) without a `kind` row (FILED; `words`) on a
    UTC day of their trading window up to `end`, if any: how many such days, from the first to the last."""
    import numpy as np
    import pyarrow.parquet as parquet
    day, step, found = 1440 * MINUTE_NS, 5 * MINUTE_NS, []
    before, delay = FILED[kind]
    for row, start in planned:
        due = np.arange(-(-start // step) * step, trading_end(row["episode"], end) - delay, step) // day
        held = [(parquet.read_table(path, columns=["ts_event"])["ts_event"].to_numpy() - before) // day
                for path in catalog_files(row, kind)]
        absent = np.setdiff1d(due, np.concatenate(held) if held else [])
        if len(absent):
            first, last = (utc_text(int(at) * day)[:10] for at in (absent[0], absent[-1]))
            found.append(f"{row['symbol']} {len(absent)} ({first if first == last else f'{first} to {last}'})")
    return [f"The market holds no usable {words} of these contracts on this many UTC days, and the "
            f"source got none: {'; '.join(found)}"] if found else []


def months_missing(row: dict, kind: str, start: int, end: int) -> list[str]:
    """The UTC months ("YYYY-MM") that intersect [start, end) and hold no exported `kind` event (QuoteTick,
    TradeTick or one of FILED) of the contract. Each is imported a month at a time, so a month without any is a month
    the market does not hold. A month of a FILED kind counts as the export's file names it, rows or none
    (market.writers.write_rows), and is required only for the rows delivered before `end`."""
    import pyarrow as pa
    import pyarrow.compute as compute
    import pyarrow.parquet as parquet
    delay = FILED[kind][1] if kind in FILED else 0
    if end - delay <= start:
        return []
    held: set[int] = set()
    for path in catalog_files(row, kind):
        if kind in FILED:
            months = parquet.read_schema(path).metadata[b"months"].decode()
            held.update(int(month.replace("-", "")) for month in months.split(",") if month)
            continue
        bounds = file_bounds(path)
        if bounds is None or bounds[1] < start or bounds[0] >= end:
            continue
        first, last = (datetime.fromtimestamp(at // 10**9, UTC)
                       for at in (max(bounds[0], start), min(bounds[1], end - 1)))
        if (first.year, first.month) == (last.year, last.month):
            held.add(first.year * 100 + first.month)  # one month: the statistics suffice
            continue
        column = parquet.read_table(path, columns=["ts_init"])["ts_init"].cast(pa.int64())
        inside = column.filter(compute.and_(compute.greater_equal(column, start), compute.less(column, end)))
        stamps = inside.cast(pa.timestamp("ns", tz="UTC"))
        held.update(compute.add(compute.multiply(compute.year(stamps), 100), compute.month(stamps)
                                ).unique().to_pylist())
    first = datetime.fromtimestamp(start // 10**9, UTC)
    last = datetime.fromtimestamp((end - delay - 1) // 10**9, UTC)
    year, month, missing = first.year, first.month, []
    while (year, month) <= (last.year, last.month):
        if year * 100 + month not in held:
            missing.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return missing


def listed(items: list[str], most: int, unit: str = "") -> str:
    return "; ".join(items[:most]) + (f"; and {len(items) - most} more{unit}" if len(items) > most else "")


def require_flow(planned: list[tuple[dict, int]], declared, end_ns: int) -> list[str]:
    """The limitation naming the klines of the declared periods that the planned instances (row and trading start) read,
    their histories' too, without trades and taker buys; KLINE_FLOW_MISSING when a contract's period is not
    imported to the end of a month they read."""
    found = [flow_lacking(row, declared, trade_start, trading_end(row["episode"], end_ns))
             for row, trade_start in planned]
    months, klines = ([text for pair in found for text in pair[at]] for at in (0, 1))
    if months:
        raise Refusal("KLINE_FLOW_MISSING", "--kline-flow is given but the trades and taker buys of these periods are "
                      "not imported to the last kline read of these UTC months: " + listed(months, 20))
    return [f"{len(klines)} klines reached the source without their trades and taker buys, which the market does not "
            f"hold (by open): {listed(klines, 200)}"] if klines else []


def volume_short(planned: list[tuple[dict, int]], declared, window: Window) -> list[str]:
    """The limitations naming the klines of the declared periods that the planned instances (row and trading start) read
    and that hold less volume than their minutes, and counting those not compared (engine.warmup.short_klines), if
    any."""
    read = [short_klines(row, declared, window.start_ns, start, trading_end(row["episode"], window.end_ns))
            for row, start in planned]
    found, unknown = [item for short, _ in read for item in short], sum(count for _, count in read)
    return ([f"{len(found)} klines hold over {KLINE_VOLUME_SHORT:.0%} less volume than their own minutes, as Binance "
             "gave them (their taker buys may be whole, so a buy share is then too high); by open, with the share of "
             "the volume held: " + listed([f"{name} {share:.1%}" for name, share in found], 200)] if found else []) + (
        [f"The volume of {unknown} klines from before --start was not compared with their minutes, which the export "
         "does not hold: a source that reads it needs market coverage --klines over those days (volume_short)"]
        if unknown else [])


def klines_absent(rows: list[dict], declared, window: Window) -> list[str]:
    """The limitation naming the contracts of `rows` that lack klines of a declared period whose minutes the export holds
    (engine.warmup.absent_klines) while they trade in the window, if any. Why they are missing is stored nowhere."""
    if all(period == "1-MINUTE" for period, _ in declared):
        return []
    found, lacking, traded = [], set(), set()
    for row in rows:
        start, end = max(window.trade_start_ns, (row["episode"] or {}).get("start_ns") or 0), trading_end(row["episode"], window.end_ns)
        if start >= end:
            continue
        traded.add(row["symbol"])
        for period, days in absent_klines(row, declared, start, end):
            first, last = (utc_text(day * 1440 * MINUTE_NS)[:10] for day in (days[0], days[-1]))
            found.append(f"{row['symbol']} {period} {len(days)} ({first if first == last else f'{first} to {last}'})")
            lacking |= {(row["symbol"], day) for day in days}
    return [f"{len({symbol for symbol, _ in lacking})} of {len(traded)} contracts lack klines of a declared "
            f"period though the export holds all their minutes ({len(lacking)} contract days), and the source got none of them; from "
            f"--start on, by period, the UTC days they open on: {listed(found, 200)}"] if found else []


def fee_model(rows: list[dict]) -> MakerTakerFeeModel:
    """engine.fee_model: the venue's maker and taker rates, each contract's from its export receipt's assumption."""
    rates = {row["instrument_id"]: (Decimal(row["receipt"]["assumed"]["maker_fee"]),
                                    Decimal(row["receipt"]["assumed"]["taker_fee"])) for row in rows}
    return MakerTakerFeeModel(*next(iter(rates.values())), overrides=rates)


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


def priced_at[Made](made: Made, price: Decimal) -> tuple[Made, str]:
    """(the instrument to publish just before a settlement at `price`, the price at its precision): `made` itself when
    the price lies on its increment, else `made` with the price's own decimals as its increment, on which alone
    Nautilus closes a position at exactly that price; every other term stays."""
    terms = made.to_dict()  # type: ignore[attr-defined]
    increment, places = Decimal(terms["price_increment"]), int(terms["price_precision"])
    needed = max(places, -int(price.normalize().as_tuple().exponent))
    if needed == places and not price % increment:
        return made, f"{price:.{places}f}"
    finer = {"price_precision": needed, "price_increment": f"{Decimal(1).scaleb(-needed):f}"}
    return type(made).from_dict(terms | finer), f"{price:.{needed}f}"  # type: ignore[attr-defined]
