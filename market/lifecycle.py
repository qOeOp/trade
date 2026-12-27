"""Lifecycle facts (`market.validate_lifecycle`, `market.derived_episode`, `market.write_lifecycle_events`,
`market.require_native_price`).

A lifecycle manifest (lifecycle.json in the evidence bundle lifecycle-<market day>) lists each
contract's episodes: its native instrument ID, the listing time and the native InstrumentStatus and
InstrumentClose events taken from the exchange's announcements, with the source files the bundle
holds. The exporter writes the events of the replay window into the contract's Catalog with the
Catalog's own writers, and the replay delivers them natively: a PRE_CLOSE status (no new
positions), a CLOSE status (the market closes) and, only when the exchange published a settlement
price, an InstrumentClose of type CONTRACT_EXPIRED that the engine settles at. No price is made up.
The one price that is not published is the one a Paper run inferred and settled at (engine.settlement): the replay
its comparison makes, and no other, settles at it (`derived_episode` with a price).
A contract no bundle lists whose stored trades stopped gets a derived episode: only a CLOSE status at its last traded
minute's close; one that stopped and traded again inside the window gets one per span of trading. One that listed after
the window gets one from its recorded listing, with no event.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath

from engine.config import SYMBOL, instrument_id
from market.sources import DAY, MINUTE
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


FORMAT = "native-lifecycle-v1"
EVENT_TYPES = ("InstrumentStatus", "InstrumentClose")
EPISODE_FIELDS = ("symbol", "instrument_id", "start_ns", "events", "sources")


def _invalid(message: str) -> Refusal:
    """LIFECYCLE_INPUT: the lifecycle evidence does not hold."""
    return refuse("LIFECYCLE_INPUT", message)


def _native(event):
    from nautilus_trader.model import InstrumentClose, InstrumentStatus
    if not isinstance(event, Mapping) or event.get("type") not in EVENT_TYPES:
        raise _invalid(f"event {event!r} is not an InstrumentStatus or InstrumentClose dictionary")
    try:
        built = (InstrumentStatus if event["type"] == "InstrumentStatus" else InstrumentClose).from_dict(dict(event))
    except Exception as exc:
        raise _invalid(f"{event['type']} cannot be built natively: {exc}") from exc
    if built.ts_event != built.ts_init or built.ts_event != event.get("ts_event"):
        raise _invalid(f"{event['type']} of {built.instrument_id} has inconsistent clocks")
    if event["type"] == "InstrumentClose":
        try:
            price = Decimal(str(event["close_price"]))
        except (InvalidOperation, KeyError) as exc:
            raise _invalid(f"InstrumentClose of {built.instrument_id} has no exact price") from exc
        if built.close_type.name != "CONTRACT_EXPIRED" or not price.is_finite() or price <= 0:
            raise _invalid(f"InstrumentClose of {built.instrument_id} is not a positive CONTRACT_EXPIRED close")
    return built


DERIVED_REASON = "data-end"


def derived_episode(symbol: str, instrument_id: str, stop_ns: int | None, start_ns: int = 0,
                    price: str | None = None) -> dict:
    """market.derived_episode: a contract's termination without evidence, at the close of its last traded minute
    (market.trade_halts): one InstrumentStatus CLOSE, no settlement price, no listing clock and
    no source. Every episode of an evidence bundle cites a source, so an empty `sources` marks a derived one. After a
    halt `start_ns` is the first trade's minute, and of a contract listed after the window its listing; without `stop_ns` it trades on and has no event. `price`: a Paper run
    settled the contract at it at `stop_ns` (engine.settlement), and the comparison's replay does."""
    settled = [] if price is None else [{"type": "InstrumentClose", "instrument_id": instrument_id, "close_price": price,
                                         "close_type": "CONTRACT_EXPIRED", "ts_event": stop_ns, "ts_init": stop_ns}]
    return {"symbol": symbol, "instrument_id": instrument_id, "start_ns": start_ns, "sources": [],
            "events": [] if stop_ns is None else [
        {"type": "InstrumentStatus", "instrument_id": instrument_id, "action": "CLOSE", "ts_event": stop_ns,
         "ts_init": stop_ns, "reason": DERIVED_REASON, "trading_event": None, "is_trading": None, "is_quoting": None,
         "is_short_sell_restricted": None}, *settled]}


def noticed_episode(episode: Mapping, at_ns: int) -> dict:
    """A derived episode (market.derived_episode) with the PRE_CLOSE a Paper or Live run gave its source at `at_ns`
    (engine.delisting), for the comparison's replay; none from its termination on."""
    stop = termination(episode)
    if stop is not None and at_ns >= stop:
        return dict(episode)
    notice = {"type": "InstrumentStatus", "instrument_id": episode["instrument_id"], "action": "PRE_CLOSE", "ts_event": at_ns,
              "ts_init": at_ns, "reason": "run-notice", "trading_event": None, "is_trading": None, "is_quoting": None,
              "is_short_sell_restricted": None}
    return {**episode, "events": [notice, *episode["events"]]}


def termination(episode: Mapping) -> int | None:
    """The clock of the episode's first InstrumentClose or InstrumentStatus CLOSE; None while it trades."""
    for event in episode["events"]:
        if event["type"] == "InstrumentClose" or event.get("action") == "CLOSE":
            return int(event["ts_event"])
    return None


def validate_lifecycle(body: Mapping, market_day: str, files: Mapping[str, bytes]) -> dict[str, list[dict]]:
    """market.validate_lifecycle: {symbol: [episode]} of a manifest bound to the pinned market day."""
    if not isinstance(body, Mapping) or body.get("format") != FORMAT or body.get("market_day") != market_day:
        raise _invalid(f"the manifest is not {FORMAT} of market day {market_day}")
    episodes = body.get("episodes")
    if not isinstance(episodes, list) or not episodes:
        raise _invalid("the manifest lists no episodes")
    grouped: dict[str, list[dict]] = {}
    claimed: set[str] = set()  # an instrument ID names one episode of one symbol
    for episode in episodes:
        if not isinstance(episode, Mapping) or set(episode) != set(EPISODE_FIELDS):
            raise _invalid(f"an episode does not hold exactly {', '.join(EPISODE_FIELDS)}")
        symbol, instrument_id, start = episode["symbol"], episode["instrument_id"], episode["start_ns"]
        if (not isinstance(symbol, str) or not isinstance(instrument_id, str) or type(start) is not int or start < 0
                or not isinstance(episode["events"], list) or not isinstance(episode["sources"], list)
                or not episode["sources"]):
            raise _invalid(f"the episode of {symbol!r} is malformed or cites no source")
    for episode in sorted(episodes, key=lambda item: (item["symbol"], item["start_ns"])):
        symbol, instrument_id, start = episode["symbol"], episode["instrument_id"], episode["start_ns"]
        for source in episode["sources"]:
            if (not isinstance(source, str) or PurePosixPath(source).is_absolute()
                    or ".." in PurePosixPath(source).parts or source not in files):
                raise _invalid(f"{symbol}: source {source!r} is not a relative path held by the bundle")
        if instrument_id in claimed:
            raise _invalid(f"{instrument_id} is claimed by another episode")
        claimed.add(instrument_id)
        previous = grouped.get(symbol, [])
        if previous and (previous[-1]["instrument_id"] == instrument_id or start == previous[-1]["start_ns"]
                         or (ended_at := termination(previous[-1])) is None or start < ended_at):
            raise _invalid(f"{symbol}: a relisting needs a new instrument ID after the earlier episode ended")
        clock, terminated = start, None
        for event in episode["events"]:
            built = _native(event)
            if str(built.instrument_id) != instrument_id:
                raise _invalid(f"{symbol}: an event names {built.instrument_id}, not {instrument_id}")
            if built.ts_event < clock:
                raise _invalid(f"{symbol}: event clocks decrease or precede the listing")
            if terminated is not None and built.ts_event > terminated:
                raise _invalid(f"{symbol}: an event follows the termination of {instrument_id}")
            clock = built.ts_event
            if terminated is None and (event["type"] == "InstrumentClose" or built.action.name == "CLOSE"):
                terminated = built.ts_event
        _require_close_status(episode, symbol)
        grouped.setdefault(symbol, []).append({key: episode[key] for key in EPISODE_FIELDS})
    return grouped


def _require_close_status(episode: Mapping, symbol: str) -> None:
    """A settlement closes the market first: a CLOSE status at or before every InstrumentClose, so the
    engine rejects any order after the settlement."""
    closes = [event["ts_event"] for event in episode["events"]
              if event["type"] == "InstrumentStatus" and event.get("action") == "CLOSE"]
    for event in episode["events"]:
        if event["type"] == "InstrumentClose" and not any(at <= event["ts_event"] for at in closes):
            raise _invalid(f"{symbol}: the InstrumentClose at {event['ts_event']} has no CLOSE status at or "
                                 "before it")


def _window(episode: Mapping, start: int, end: int, kind: str) -> list[dict]:
    """The episode's events of one type in the half-open window [start, end)."""
    return [event for event in episode["events"] if event["type"] == kind and start <= event["ts_event"] < end]


def require_native_price(episode: Mapping, instrument, start: int = 0, end: int | None = None) -> None:
    """market.require_native_price: each window settlement price lies on the contract's price grid."""
    increment = instrument.price_increment.as_decimal()
    for event in _window(episode, start, end if end is not None else 2**63, "InstrumentClose"):
        price = Decimal(str(event["close_price"]))
        exponent = price.as_tuple().exponent
        if (price / increment) % 1 or (-exponent if isinstance(exponent, int) else 99) > instrument.price_precision:
            raise _invalid(f"the settlement price {price} of {instrument.id} is not on its price grid "
                                 f"{increment}; neither the price nor the increment may be changed to fit")


def file_name(first: int, last: int) -> str:
    """The engine Catalog's file name for data with ts_init in [first, last]."""
    def stamp(value: int) -> str:
        return datetime.fromtimestamp(value // 1_000_000_000, UTC).strftime("%Y-%m-%dT%H-%M-%S") + \
            f"-{value % 1_000_000_000:09d}Z"
    return f"{stamp(first)}_{stamp(last)}.parquet"


def write_lifecycle_events(catalog, episode: Mapping, start: int, end: int) -> dict:
    """market.write_lifecycle_events: the window's status and close events, written into `catalog` (a
    ParquetDataCatalog) by its own writers.

    Returns {"instrument_close": n, "instrument_status": m}; a type without events writes no file.
    """
    _require_close_status(episode, episode["symbol"])
    status = [_native(event) for event in _window(episode, start, end, "InstrumentStatus")]
    closes = [_native(event) for event in _window(episode, start, end, "InstrumentClose")]
    if status:
        catalog.write_instrument_statuses(status)
    if closes:
        catalog.write_instrument_closes(closes)
    return {"instrument_close": len(closes), "instrument_status": len(status)}


# Native contracts (market.native_symbol, market.split_episodes)


def native_symbol(symbol: str, episode: int | None = None) -> str:
    """market.native_symbol: the engine instrument id of a public contract name and an optional episode number:
    without one, the ID Paper and Live give the contract (engine.config.instrument_id)."""
    if not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol) or not symbol.endswith("USDT") or symbol == "USDT":
        raise refuse("SYMBOL_SHAPE", f"{symbol!r} is no USDT perpetual name the engine can identify",
                     missing=(str(symbol),))
    if episode is not None and (type(episode) is not int or episode < 1):
        raise refuse("EPISODE_INDEX", f"episode {episode!r} is not a positive integer", missing=(str(episode),))
    return instrument_id(symbol if episode is None else f"{symbol}-E{episode}")


def _inside(bars: dict, low: int, high: int | None) -> dict:
    """The bars whose whole minute lies in [low, high) (milliseconds; no upper bound without `high`)."""
    opens = bars["ts_open"]
    keep = opens >= low
    if high is not None:
        keep &= opens + MINUTE - 1 < high
    return _keep(bars, keep)


def _keep(bars: dict, keep) -> dict:
    """The rows of each column of `bars` (NumPy arrays) that `keep` (a boolean array) selects."""
    return {name: values[keep] for name, values in bars.items()}


def split_episodes(symbol: str, episodes: list[dict] | None, series_: dict, start_ns: int, end_ns: int) -> list[dict]:
    """market.split_episodes: the pieces of one contract; with lifecycle episodes (market.validate_lifecycle's, in
    time order), one native contract per episode holding only its complete minutes and the funding settled inside it;
    with one derived episode (market.derived_episode), the contract itself from its resumption and up to its stop."""
    if not episodes:
        return [{"index": None, "instrument_id": native_symbol(symbol), "episode": None, "low_ns": start_ns, "high_ns": end_ns, "catalog_dir": "", **series_}]
    if len(episodes) == 1 and episodes[0].get("sources") == []:  # derived (market.derived_episode): the contract itself
        episode, stop = episodes[0], termination(episodes[0])
        low = episode["start_ns"] // 1_000_000
        if not (episode["events"] or low) or episode["instrument_id"] != native_symbol(symbol):
            raise refuse("EPISODE_SHAPE", f"the derived episode of {symbol} is {episode['instrument_id']} without an "
                                          "event or a resumption", missing=(symbol,))
        cut = None if stop is None else stop // 1_000_000
        return [{"index": None, "instrument_id": episode["instrument_id"], "episode": episode,
                 "low_ns": max(start_ns, episode["start_ns"]), "high_ns": end_ns if stop is None else stop,
                 "catalog_dir": "", "last": _inside(series_["last"], low, cut),
                 "mark": _inside(series_["mark"], low, cut),
                 "funding": [(at, rate) for at, rate in series_["funding"] if at >= low and (cut is None or at < cut)]}]
    pieces: list[dict] = []
    for index, episode in enumerate(episodes, start=1):
        native = native_symbol(symbol, index)
        if episode.get("instrument_id") != native:
            raise refuse("EPISODE_SHAPE",
                         f"episode {index} of {symbol} is {episode.get('instrument_id')}, not {native}",
                         missing=(symbol,))
        low = episode["start_ns"] // 1_000_000
        ended = termination(episode)
        high = ended // 1_000_000 if ended is not None else None
        pieces.append({"index": index, "instrument_id": native, "episode": episode, "low_ns": episode["start_ns"], "high_ns": ended,
                       "catalog_dir": f"episode-{index}", "last": _inside(series_["last"], low, high),
                       "mark": _inside(series_["mark"], low, high),
                       "funding": [(at, rate) for at, rate in series_["funding"]
                                   if at >= low and (high is None or at < high)]})
    return pieces


def trading_spans(symbol: str, halts: list[tuple[int, int]], stop: int | None, start_ns: int, end_ns: int
                  ) -> tuple[list[dict], list[tuple[int, int | None]]]:
    """market.trading_spans: (derived episodes, the kline cut of each piece) of a contract no bundle lists, from
    where its stored trades halted and resumed before the window's end and where they are halted at it
    (market.trade_halts). Only the spans of trading that meet the window [start_ns, end_ns) become pieces: one
    stays the contract itself, several are numbered in time order. A span's klines start with the span."""
    edges = [0, *(resumed for _, resumed in halts)]
    # A resumption in the window's last minute ends the span `stop` names: the newest span has traded since.
    ends: list[int | None] = [*(stopped for stopped, _ in halts), stop if stop is not None and stop > edges[-1] else None]
    start, end = start_ns // 1_000_000, end_ns // 1_000_000
    spans = list(zip(edges, ends, strict=True))
    inside = [(low, high) for low, high in spans if low < end and (high is None or high > start)] or spans[-1:]
    # A resumption in the window's first month is stated too: that month's members were fixed before it.
    month = clock.day_ms(clock.ms_day(start).replace(day=1))
    if len(inside) == 1 and inside[0][0] < month and inside[0][1] is None:
        return [], inside
    return [derived_episode(symbol, native_symbol(symbol, index if len(inside) > 1 else None),
                                      None if high is None else high * 1_000_000,
                                      low * 1_000_000 if low >= month else 0)
            for index, (low, high) in enumerate(inside, start=1)], inside


def listed_later(firsts: Mapping[str, int | None], listings: Mapping[str, int], end_ms: int) -> dict[str, int]:
    """market.listed_later: {symbol: listing (ms)} of the contracts that listed at or after a window's end, which holds
    no bar of them: `listings` are the recorded ones (instrument.listings) and `firsts` each contract's first stored
    LAST minute. MARK does not count, since Binance publishes it before a listing. A contract with a stored trade
    minute before the end, or one more than a day before its listing (a relisted contract's onboardDate is its latest),
    is not one of them: its missing bars are a hole."""
    return {symbol: at for symbol, at in listings.items() if symbol in firsts and at >= end_ms
            and ((first := firsts[symbol]) is None or first >= max(end_ms, at - DAY))}


def listed_spans(symbol: str, listed: list[dict], halts: list[tuple[int, int | None]]) -> list[dict]:
    """The episodes of a contract a lifecycle bundle lists (`listed`, market.validate_lifecycle's) over every span of
    trading of its stored trades (market.trade_halts at the bundle's market day, which numbered them): a span the
    bundle leaves out (its notices did not give its start or end, market.notice_episodes) gets a derived episode
    (market.derived_episode) from its first traded minute up to its stop, under the number it has."""
    given = {episode["instrument_id"]: episode for episode in listed}
    spans = len(halts) + (not halts or halts[-1][1] is not None)
    found = []
    for number in range(1, spans + 1):
        instrument_id = native_symbol(symbol, number)
        if instrument_id in given:
            found.append(given.pop(instrument_id))
            continue
        stop = halts[number - 1][0] if number <= len(halts) else None
        resumed = 0 if number == 1 else halts[number - 2][1] or 0
        found.append(derived_episode(symbol, instrument_id, None if stop is None else stop * 1_000_000,
                                               resumed * 1_000_000))
    if given:
        raise refuse("EPISODE_SHAPE", f"{symbol}: the lifecycle bundle lists {', '.join(sorted(given))}, which the "
                                      "stored trades of its market day do not number", missing=(symbol,))
    return found
