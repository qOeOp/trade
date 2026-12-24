"""The archive side of a run's comparison (crosscheck.comparison): the archive's minutes, warm-up, funding and metrics
for the run's window, and the replay of the run's source on its image, compared with the run."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from decimal import Decimal, ROUND_HALF_DOWN, ROUND_HALF_EVEN
import functools
import gzip
import hashlib
from itertools import chain
import json
from pathlib import Path

from engine.config import METRICS_RHYTHMS, MetricsRhythm, instrument_id, symbol_of, utc_text
from crosscheck.comparison import FUNDING_INTERVAL_NS, METRICS_VALUES, MILLISECOND_NS, MINUTE_NS, SPAN, compare, text
from shared import paths
from shared.refusals import refuse


def archive_metrics(opened, market_day: str, symbol: str, low: int, end: int,
                    rhythm: MetricsRhythm = METRICS_RHYTHMS["5-MINUTE"]) -> list[list]:
    """The metrics rows of `rhythm` a replay streams of `symbol` from ts_event `low` that reach it before `end`
    (market.export.metrics_rows, the ratios as shown_ratio gives them): [[ts_event, *METRICS_VALUES, ties], ...], the
    values as text or None; `ties` holds {field: text} for a position ratio stored exactly at the midpoint of the 4th
    decimal, rounded half-down, the other value REST may show (compare_metrics)."""
    from market import export, schema, writers
    rows = export.metrics_rows(opened, market_day, symbol, low // MILLISECOND_NS, None, end // MILLISECOND_NS)
    found = []
    for row in rows:
        stamp = (row[0] + writers.METRICS_DESCRIBES_MS) * MILLISECOND_NS
        if not rhythm.takes(stamp) or stamp + rhythm.visible_ns >= end:
            continue
        stored = dict(zip(schema.METRICS_VALUES, row[1:], strict=True))
        ties: dict[str, str | None] = {}
        for name in METRICS_VALUES[1:]:
            if name not in writers.ACCOUNT_RATIOS and stored[name] is not None:
                down = stored[name].quantize(writers.RATIO_PLACES, ROUND_HALF_DOWN)
                if down != writers.shown_ratio(name, stored[name]):  # half-up and half-down part only at the midpoint
                    ties[name] = text(down)
        found.append([stamp, text(stored[METRICS_VALUES[0]]),
                      *(text(writers.shown_ratio(name, stored[name])) for name in METRICS_VALUES[1:]), ties])
    return found


def digest(rows: Iterable[tuple]) -> dict:
    """A history as engine.realtime.warmup_digest records it: rows (ts_event, open, high, low, close, volume) as text."""
    found = list(rows)
    text = "\n".join(",".join(str(value) for value in row) for row in found)
    return {"bars": len(found), "first_ts_event": found[0][0] if found else None,
            "last_ts_event": found[-1][0] if found else None, "sha256": hashlib.sha256(text.encode()).hexdigest()}


def _places(increment: str) -> list[int]:
    """The precisions a contract's bars may be written at: its increment's decimals as the market stores it, and
    without trailing zeros (a venue may give either)."""
    from market.instrument import decimals
    return sorted({decimals(increment), decimals(format(Decimal(increment).normalize(), "f"))})


def _at(value, places: int) -> str:
    return format(Decimal(value).quantize(Decimal(1).scaleb(-places), ROUND_HALF_EVEN), "f")


def archive_warmup(market: dict, market_day: str, symbol: str, at: int, received: Mapping[str, Mapping],
                   terms: Mapping) -> dict[str, dict]:
    """Per period the run received, the same bars from the market: `received`'s count of bars of the period ending
    1 ms before floor(at, P) (engine.warmup.history_range), the stored minutes or Binance's own klines, as
    digests {bars, first_ts_event, last_ts_event, sha256s}: one per precision the contract's bars may be written at
    (_places), so the text compares as Nautilus wrote it."""
    from engine.warmup import FUNDING, INTERVALS, PERIODS
    from market import read
    found = {}
    for period, got in received.items():
        if period == FUNDING:
            found[period] = archive_funding(market, market_day, symbol, at, got.get("bars") or 0)
            continue
        step = PERIODS[period] * MINUTE_NS
        count = got.get("bars") or 0
        end = at // step * step
        first_open = end - count * step
        rows = []
        if count:
            stored = read.stored_bars(market, market_day, symbol, "LAST", INTERVALS[period], utc_text(first_open),
                                      utc_text(end), None, funding=False)["bars"]["rows"]
            rows = [(row[0] * MILLISECOND_NS + step - MILLISECOND_NS, *(Decimal(value) for value in row[2:7]))
                    for row in stored]
        written = [digest([(row[0], *(_at(value, price) for value in row[1:5]), _at(row[5], size)) for row in rows])
                   for price in _places(terms["price_increment"]) for size in _places(terms["size_increment"])]
        found[period] = {key: written[0][key] for key in SPAN} | {
            "sha256s": sorted({item["sha256"] for item in written})}
    return found


def archive_funding(market: dict, market_day: str, symbol: str, at: int, count: int) -> dict:
    """The last `count` settlements the market stores at or before `at`, each as engine.warmup.funding_update gives it, as
    a digest {bars, first_ts_event, last_ts_event, sha256s}."""
    from engine.warmup import funding_update
    from market import coverage, files
    stored: list = []
    if count:
        opened = files.open_market(market, "reader")
        start_ms = max(at - (count + 1) * FUNDING_INTERVAL_NS, 0) // MILLISECOND_NS
        stored = [row for row in coverage.read_funding(opened, market_day, symbol, start_ms, at // MILLISECOND_NS + 1)
                  if row[0] * MILLISECOND_NS <= at][-count:]
    written = digest((update.ts_event, update.rate) for update in
                     (funding_update(instrument_id(symbol), at_ms * MILLISECOND_NS, rate) for at_ms, rate in stored))
    return {key: written[key] for key in SPAN} | {"sha256s": [written["sha256"]]}


class Archive(Mapping[str, list]):
    """Each contract's archived one-minute bars in [start, end) at `market_day`, read when asked for: a comparison holds
    one contract's at a time (#4783)."""

    def __init__(self, market: dict, market_day: str, symbols: list[str], start: int, end: int):
        self.market, self.market_day, self.symbols, self.start, self.end = market, market_day, symbols, start, end

    def __getitem__(self, symbol: str) -> list:
        if symbol not in self.symbols:
            raise KeyError(symbol)
        from market import read
        return read.stored_bars(self.market, self.market_day, symbol, "LAST", "1m", utc_text(self.start),
                                utc_text(self.end), None, funding=False)["bars"]["rows"]

    def __iter__(self) -> Iterator[str]:
        return iter(self.symbols)

    def __len__(self) -> int:
        return len(self.symbols)


def archive(market: dict, at: str | None, symbols: list[str], start: int, end: int) -> tuple[str, Archive]:
    """(market day, each contract's archived one-minute bars in [start, end) as an Archive); COMPARE_UNCOVERED when the market does
    not hold them all yet. A contract's last minute shows it holds them: the Archive reads the rest when asked (#4966)."""
    from market import read
    market_day = None
    for symbol in symbols:
        stored = read.stored_bars(market, market_day or at, symbol, "LAST", "1m", utc_text(max(start, end - MINUTE_NS)),
                                  utc_text(end), None, funding=False)
        market_day = stored["market_day"]
        rows = stored["bars"]["rows"]
        if not rows or rows[-1][1] * MILLISECOND_NS < end - MILLISECOND_NS:
            rows = read.stored_bars(market, market_day, symbol, "LAST", "1m", utc_text(start), utc_text(end), None,
                                    funding=False)["bars"]["rows"]  # where they stop, for the refusal
            month = utc_text(end - 1)[:7]
            raise refuse("COMPARE_UNCOVERED",
                         f"market day {market_day} holds {symbol}'s minutes only to "
                         f"{utc_text(rows[-1][1] * MILLISECOND_NS) if rows else 'nothing'} of "
                         f"the run's [{utc_text(start)}, {utc_text(end)})", missing=(f"market import --month {month}",))
    return market_day, Archive(market, market_day, symbols, start, end)  # type: ignore[arg-type,return-value]


def archive_marks(market: dict, market_day: str, symbol: str, start: int, end: int) -> dict[int, Decimal]:
    """{minute: the close of its archived MARK bar, as a replay values it} in [start, end)."""
    from market import read
    rows = read.stored_bars(market, market_day, symbol, "MARK", "1m", utc_text(start), utc_text(end), None,
                            funding=False)["bars"]["rows"]
    return {row[0] * MILLISECOND_NS: Decimal(row[5]) for row in rows}


def history_start(start: int, received: Mapping[str, Mapping[str, Mapping]]) -> int:
    """The first minute a replay warmed at `start` must export so the histories the run `received` ({instrument:
    {period: digest}}) lie in it: the opening of the first one-minute bar of a 1-MINUTE history, as the replay reads it
    from the window's minutes (engine.run.plan_instances), and the minute of the first funding settlement, as the
    replay reads settlements from its window (engine.run.funding_settlements); every longer period's history is
    Binance's own klines, which the export holds from the contract's start, and so is the kline of a bucket holding
    `start` (docs/plans/venue-klines-20261208.zh.md)."""
    from engine.warmup import FUNDING, PERIODS
    first = start
    for periods in received.values():
        for period, got in periods.items():
            count = int((got or {}).get("bars") or 0)
            if count and period == FUNDING and isinstance((got or {}).get("first_ts_event"), int):
                first = min(first, got["first_ts_event"] // MINUTE_NS * MINUTE_NS)
            elif count and period == "1-MINUTE":
                step = PERIODS[period] * MINUTE_NS
                first = min(first, start // step * step - count * step)
    return first


def kline_intervals(source: bytes, entry_class: str, image_ref: str) -> tuple[str, ...]:
    """The intervals of the source's WARMUP periods over a minute, read on its image: the klines its replay streams."""
    from engine.warmup import INTERVALS
    from registration import seams as s
    return tuple(sorted(INTERVALS[period] for period in s.current.declared_warmup(
        s.current.resolve_runtime(image_ref), source, entry_class) if period in INTERVALS and period != "1-MINUTE"))


def kline_periods(warmed: Iterable[str]) -> int:
    """How many of the periods a source declares or a run warmed up on are kline periods over a minute."""
    from engine.warmup import INTERVALS
    return len(set(warmed) & (INTERVALS.keys() - {"1-MINUTE"}))


def stage_memory(contracts: int, fills: int, periods: int = 0) -> int:
    """The memory limit of the stages of a replay of `contracts` contracts with about `fills` fills on `periods` kline
    periods over a minute (`kline_periods`): a research replay's of that size (replay.room.reservation), not the
    workstation's whole stage limit (#4929)."""
    from replay import room
    return room.reservation(contracts, fills, periods)


# What Paper and Live serve every source, and a replay streams only when asked: the refusal of a source that reads it in a
# replay without it, and the runner argument that asks.
UNSERVED = {"METRICS_NOT_SERVED": "--metrics", "KLINE_FLOW_NOT_SERVED": "--kline-flow"}


def unserved(refusals, argv: list[str]) -> str | None:
    """The runner argument a replay refused with `refusals` (texts) needs besides `argv`."""
    return next((flag for code, flag in UNSERVED.items() if flag not in argv and any(code in text for text in refusals)), None)


def _refusals(output: Path) -> set[str]:
    """The codes of the runtime failures a replay directory recorded (engine.execution_failure)."""
    from ledger import problems
    found = set()
    path = output / problems.RUNTIME_ERRORS
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        try:
            item = json.loads(line)
        except ValueError:  # the replay's audit reports a malformed line
            continue
        if isinstance(item, dict) and isinstance(item.get("code"), str):
            found.add(item["code"])
    return found


def replay(market: dict, market_day: str, source: bytes, entry_class: str, image_ref: str, symbols: list[str],
           start: int, end: int, leverage: str, starting_balance: str, output: Path, name: str,
           timeout: float | None, received: Mapping[str, Mapping[str, Mapping]],
           memory: int | None = None, terms_day: str | None = None,
           held: Path | None = None) -> tuple[dict, list[dict] | None, Path | None]:
    """(the replay's status, its order events or None when it wrote none, its reports directory or None without an
    account report): the run's source on its image trading [start, end), warmed at `start` on the bars before it that
    the run `received` (history_start), in the bars environment at the run's leverage and starting balance, streaming
    metrics and klines' taker buys when the source reads them (UNSERVED). Its membership runs to the end of the month of the window's last
    minute, as the run's did (engine.membership.month_end_ns). Its stages are limited to `memory` bytes (default
    runtime.container.STAGE_MEMORY); its instruments take the terms of `terms_day` (default the market day's). With
    `held` (a directory of Live's daily comparison) it continues the replay held there (replay.held)."""
    from engine.membership import month_end_ns
    from replay import entry, held as holding

    def replayed(given: list[str], path: Path, kept: Path | None) -> dict:
        if kept is None:
            return entry.replay_unrecorded(market, market_day, source, entry_class, image_ref, given, path, name,
                                           timeout, membership_end, memory=memory, terms_day=terms_day)
        return holding.replay(market, market_day, source, entry_class, image_ref, given, path, name, timeout,
                              membership_end, memory, terms_day, kept)
    argv = ["--symbols", *symbols, "--start", utc_text(history_start(start, received)), "--trade-start", utc_text(start),
            "--end", utc_text(end),
            "--execution", "bars", "--leverage", str(leverage), "--starting-balance", str(starting_balance)]
    membership_end = month_end_ns(end - 1)
    found = replayed(argv, output, held)
    while flag := unserved(_refusals(Path(found["path"])), argv):
        # Neither run records whether its source reads what the flag streams, so the refused replay says so.
        argv = [*argv, flag]
        output, held = output.with_name(output.name + flag[1:]), None if held is None else held.with_name(held.name + flag[1:])
        found = replayed(argv, output, held)
    reports = Path(found["path"]) / entry.REPORTS
    events_file = reports / "order_events.jsonl.gz"
    events = ([json.loads(raw) for raw in gzip.decompress(events_file.read_bytes()).splitlines()]
              if events_file.is_file() else None)
    return found, events, reports if (reports / "account.csv").is_file() else None


def replay_and_compare(run: Mapping, market: dict, market_day: str, archived: Mapping[str, list[list]], source: bytes,
                       entry_class: str, image_ref: str, symbols: list[str], start: int, end: int, leverage: str,
                       starting_balance: str, output: Path, name: str,
                       timeout: float | None, terms_day: str, existing: bool = False,
                       held: Path | None = None) -> tuple[Path, dict, dict]:
    """(the new temporary directory, the replay's status, the comparison): the run's source replayed into
    `output`/replay on the warm-up the run received, its stages limited as a replay of its contracts, its kline
    periods and the run's fills (stage_memory), and `run` compared with it against the `archived` minutes, the contract terms at
    `terms_day` (the run's own, which the replay trades on), the warm-up
    and metrics the archive gives and the fees the market assumes. `held`: as `replay`'s."""
    from market import files, instrument
    opened = files.open_market(market, "reader")
    replay_terms = {symbol: instrument.terms(opened, terms_day, symbol) for symbol in symbols}
    received = run.get("warmup") or {}
    archived_warmup = {symbol: archive_warmup(market, market_day, symbol, start,
                                              received.get(instrument_id(symbol), {}), replay_terms[symbol])
                       for symbol in symbols}
    firsts: dict[str, int] = {}
    for row in run.get("metrics") or []:
        if row.get("kind") != "metrics_unsubscribed":
            firsts[symbol_of(row["instrument_id"])] = min(row["ts_event"],
                                                          firsts.get(symbol_of(row["instrument_id"]), end))
    rhythm = METRICS_RHYTHMS["5-MINUTE"]
    if firsts:  # the source's METRICS, read on its image as its replay reads it
        from registration import seams as s
        rhythm = METRICS_RHYTHMS[s.current.declared_metrics(s.current.resolve_runtime(image_ref), source, entry_class)]
    archived_metrics = {symbol: archive_metrics(opened, market_day, symbol, first, end, rhythm)
                        for symbol, first in firsts.items()}
    if not existing:  # a preliminary comparison made its directory for its market (crosscheck.preliminary)
        output = paths.temporary_path(output)
        output.mkdir(mode=0o700, parents=True)
    memory = stage_memory(len(symbols), sum(event.get("type") == "OrderFilled" for event in run.get("events") or []),
                          kline_periods(chain.from_iterable(received.values())))
    replayed, events, reports = replay(market, market_day, source, entry_class, image_ref, symbols, start, end,
                                       leverage, starting_balance, output / "replay", name, timeout, received, memory,
                                       terms_day, held=held)
    marks = functools.cache(lambda symbol: archive_marks(market, market_day, symbol, start, end))
    return output, replayed, compare(run, events, archived, reports, start, end, archived_warmup=archived_warmup,
                                     archived_metrics=archived_metrics, metrics_visible_ns=rhythm.visible_ns, archived_marks=marks,
                                     replay_terms=replay_terms, replay_fees={"maker": instrument.ASSUMED["maker_fee"],
                                                                            "taker": instrument.ASSUMED["taker_fee"]})


def divergence(result: Mapping) -> str | None:
    """Why a comparison (comparison.json) shows the run deciding unlike its replay, or None: an order group that differs
    for no known cause, a look-ahead suspect or an equity minute that differs for no known cause. A difference with a
    known cause (data, terms, a hold, unbooked funding, a consequence) is no divergence. Paper's in-run comparison
    (paper.parity) and Live's Paper reconciliation (live.reconcile) judge by it."""
    summary = result.get("summary") or {}
    unexplained = sum((group or {}).get("cause") == "unexplained" for group in result.get("groups") or [])
    if unexplained:
        return f"{unexplained} order group(s) differ for no known cause"
    if summary.get("look_ahead_suspects"):
        return f"{summary['look_ahead_suspects']} look-ahead suspect(s)"
    if summary.get("equity_unexplained_minutes"):
        return f"{summary['equity_unexplained_minutes']} equity minute(s) differ for no known cause"
    return None
