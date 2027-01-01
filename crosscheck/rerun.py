"""The archive side of a run's comparison (crosscheck.comparison): the archive's minutes, warm-up, funding and metrics
for the run's window, and the replay of the run's source on its image, compared with the run."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from decimal import Decimal, ROUND_HALF_EVEN
import functools
import gzip
import hashlib
import json
from pathlib import Path
import sys

from engine.config import METRICS_RHYTHMS, instrument_id, symbol_of, utc_text
from engine.tracks import FLAGS, TRACKS
from crosscheck import causes, fed
from crosscheck.comparison import FUNDING_INTERVAL_NS, MILLISECOND_NS, MINUTE_NS, SPAN, compare
from shared import locks, paths
from shared.errors import Refusal
from shared.refusals import refuse


def market_place(output: Path) -> Path:
    """Where the preliminary comparison writing `output` has its market (crosscheck.preliminary.working): in
    `output`, or where TRADE_LOCKS sets the process's locks. A pool's once held about 87,000 links; on Docker Desktop's shared directory, where no lock may lie either, the VM kept
    a host file open for each until the open-file limit ended other Paper runs (#6550)."""
    return locks.place(output / "market", "compared")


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

    def __init__(self, market: dict, market_day: str, symbols: list[str], start: int, end: int,
                 ends: Mapping[str, int] | None = None):
        self.market, self.market_day, self.symbols, self.start, self.end = market, market_day, symbols, start, end
        self.ends = ends or {}  # of the contracts delisted before the end

    def __getitem__(self, symbol: str) -> list:
        if symbol not in self.symbols:
            raise KeyError(symbol)
        from market import read
        return read.stored_bars(self.market, self.market_day, symbol, "LAST", "1m", utc_text(self.start),
                                utc_text(self.ends.get(symbol, self.end)), None, funding=False)["bars"]["rows"]

    def __iter__(self) -> Iterator[str]:
        return iter(self.symbols)

    def __len__(self) -> int:
        return len(self.symbols)


def archive(market: dict, at: str | None, symbols: list[str], start: int, end: int,
            delisted: Mapping[str, list] | None = None) -> tuple[str, Archive]:
    """(market day, each contract's archived one-minute bars in [start, end) as an Archive); COMPARE_UNCOVERED when the market does
    not hold them all yet. A contract of `delisted` ({symbol: [when, price]}) ends there. A contract's last minute shows
    it holds them: the Archive reads the rest when asked (#4966)."""
    from market import read
    market_day, window_end = None, end
    ends = {symbol: min(window_end, max(start + MINUTE_NS, when - when % MINUTE_NS)) for symbol, (when, _) in (delisted or {}).items()}
    for symbol in symbols:
        end = ends.get(symbol, window_end)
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
    return market_day, Archive(market, market_day, symbols, start, window_end, ends)  # type: ignore[arg-type,return-value]


def archive_marks(market: dict, market_day: str, symbol: str, start: int, end: int) -> dict[int, Decimal]:
    """{minute: the close of its archived MARK bar, as a replay values it} in [start, end)."""
    return {row[0] * MILLISECOND_NS: Decimal(row[5]) for row in _marks(market, market_day, symbol, start, end)}


def archive_ranges(market: dict, market_day: str, symbol: str, minutes: Collection[int]) -> dict[int, tuple[Decimal, Decimal]]:
    """{minute: the low and high of its archived MARK bar} at these minutes."""
    return {row[0] * MILLISECOND_NS: (Decimal(row[4]), Decimal(row[3])) for row in _marks(
        market, market_day, symbol, min(minutes), max(minutes) + MINUTE_NS) if row[0] * MILLISECOND_NS in minutes}


def _marks(market: dict, market_day: str, symbol: str, start: int, end: int) -> list[list]:
    from market import read
    return read.stored_bars(market, market_day, symbol, "MARK", "1m", utc_text(start), utc_text(end), None,
                            funding=False)["bars"]["rows"]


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


def kline_periods(declared: Mapping[str, int]) -> int:
    """How many kline periods over a minute a WARMUP declares, those with no history included (`kline_intervals`)."""
    return len(declared.keys() - {"1-MINUTE", "FUNDING"})


def stage_memory(contracts: int, fills: int, periods: int = 0) -> int:
    """The memory limit of the stages of a replay of `contracts` contracts with about `fills` fills on `periods` kline
    periods over a minute (`kline_periods`): a research replay's of that size (replay.room.reservation), not the
    workstation's whole stage limit (#4929)."""
    from replay import room
    return room.reservation(contracts, fills, periods)


# What Paper and Live serve every source, and a replay streams only when asked: the refusal of a source that reads it in a
# replay without it, and the runner argument that asks.
UNSERVED = {f"{TRACKS[name].code}_NOT_SERVED": flag for name, flag in FLAGS.items()}


def unserved(refusals: Collection[str], argv: list[str]) -> str | None:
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
           held: Path | None = None, settlements: Mapping[str, tuple[int, str]] | None = None,
           notices: Mapping[str, int] | None = None,
           bars: Mapping[str, Mapping[int, Mapping | None]] | None = None,
           flags: list[str] | None = None) -> tuple[dict, list[dict] | None, Path | None]:
    """(the replay's status, its order events or None when it wrote none, its reports directory or None without an
    account report): the run's source on its image trading [start, end), warmed at `start` on the bars before it that
    the run `received` (history_start), in the bars environment at the run's leverage and starting balance, streaming
    metrics, klines' taker buys and index klines when the source reads them (UNSERVED). Its membership runs to the end of the month of the window's last
    minute, as the run's did (engine.membership.month_end_ns). Its stages are limited to `memory` bytes (default
    runtime.container.STAGE_MEMORY); its instruments take the terms of `terms_day` (default the market day's). With
    `held` (a directory of Live's daily comparison) it continues the replay held there (replay.held). `settlements`: the
    contracts a Paper run settled at a delisting, at this time and price (engine.settlement), which the replay closes them at. `notices`:
    when the run gave its source each contract's PRE_CLOSE (engine.delisting) or, never given, ended its membership, which the replay gives it too, its
    membership ending there from then on (engine.load.KnownMembership). `bars`: each contract's one-minute
    bars that were not the archive's to the run, by close (causes.received): the replay goes without those it never got (None) and
    reads the others with its values (market.export_catalogs). `flags`: the UNSERVED arguments an earlier replay of the
    source needed, to which this one adds its own."""
    from engine.membership import month_end_ns
    from replay import entry, held as holding, unrecorded

    def replayed(argv: list[str], path: Path, kept: Path | None) -> dict:
        given = unrecorded.Unrecorded(market=market, at=market_day, source=source, entry_class=entry_class,
                                 runtime=image_ref, argv=argv, name=name, timeout=timeout,
                                 membership_end=month_end_ns(end - 1), memory=memory, terms_day=terms_day,
                                 settlements=settlements, notices=notices, bars=bars)
        return unrecorded.replay_unrecorded(given, path) if kept is None else holding.replay(given, path, kept)
    argv = ["--symbols", *symbols, "--start", utc_text(history_start(start, received)), "--trade-start", utc_text(start),
            "--end", utc_text(end),
            "--execution", "bars", "--leverage", str(leverage), "--starting-balance", str(starting_balance)]
    flags = [] if flags is None else flags
    argv += flags
    found = replayed(argv, output, held)
    while flag := unserved(_refusals(Path(found["path"])), argv):
        # Neither run records whether its source reads what the flag streams, so the refused replay says so.
        argv = [*argv, flag]
        flags.append(flag)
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
                       held: Path | None = None, periods: int = 0) -> tuple[Path, dict, dict]:
    """(the new temporary directory, the replay's status, the comparison): the run's source replayed into
    `output`/replay on the warm-up the run received, its stages limited as a replay of its contracts, the run's fills
    and the kline `periods` over a minute its source declares, when the caller read them (stage_memory), and `run` compared with it against the `archived` minutes, the contract terms at
    `terms_day` (the run's own, which the replay trades on), the warm-up
    and the custom data (crosscheck.fed) the archive gives and the fees the market assumes. `held`: as `replay`'s. A difference that
    bars the run missed or received with other values may explain is judged by one more replay on its own bars, into
    `output`/received, from the window's start (crosscheck.causes.judged), and what follows a late bar in a Paper run by one with
    each bar when it came, into `output`/late (causes.followed); one that is refused or fails its audit explains nothing."""
    from market import files, instrument
    opened = files.open_market(market, "reader")
    replay_terms = {symbol: instrument.terms(opened, terms_day, symbol) for symbol in symbols}
    received = run.get("warmup") or {}
    archived_warmup = {symbol: archive_warmup(market, market_day, symbol, start,
                                              received.get(instrument_id(symbol), {}), replay_terms[symbol])
                       for symbol in symbols}

    def rhythm():  # the source's METRICS, read on its image as its replay reads it
        from registration import seams as s
        return METRICS_RHYTHMS[s.current.declared_metrics(s.current.resolve_runtime(image_ref), source, entry_class)]
    archived_rows = fed.archived(run, opened, market_day, end, rhythm)
    if not existing:  # a preliminary comparison made its directory for its market (crosscheck.preliminary)
        output = paths.temporary_path(output)
        output.mkdir(mode=0o700, parents=True)
    memory = stage_memory(len(symbols), sum(event.get("type") == "OrderFilled" for event in run.get("events") or []),
                          periods)
    settlements = {symbol: (at, price) for symbol, (at, price) in (run.get("ended") or {}).items()
                   if price is not None} or None
    flags: list[str] = []
    replayed, events, reports = replay(market, market_day, source, entry_class, image_ref, symbols, start, end,
                                       leverage, starting_balance, output / "replay", name, timeout, received, memory,
                                       terms_day, held=held, settlements=settlements, notices=run.get("noticed") or None,
                                       flags=flags)

    def on(bars: dict[str, dict[int, dict | None]], stage: str = "received") -> tuple[list[dict] | None, Path | None]:
        try:
            status, made, theirs = replay(market, market_day, source, entry_class, image_ref, symbols, start, end,
                                          leverage, starting_balance, output / stage, f"{name}-{stage}", timeout,
                                          received, memory, terms_day, settlements=settlements,
                                          notices=run.get("noticed") or None, bars=bars, flags=flags)
        except Refusal as exc:  # the comparison stands without it
            print(f"the replay on the bars the run received gave no verdict: {exc.code}: {exc.message}",
                  file=sys.stderr, flush=True)
            return None, None
        return (made, theirs) if status["status"] == "passed" else (None, None)
    marks = functools.cache(lambda symbol: archive_marks(market, market_day, symbol, start, end))
    return output, replayed, compare(run, events, archived, reports, start, end, archived_warmup=archived_warmup,
                                     archived_rows=archived_rows, archived_marks=marks, on=on,
                                     archived_ranges=functools.partial(archive_ranges, market, market_day),
                                     replay_terms=replay_terms, replay_fees={"maker": instrument.ASSUMED["maker_fee"],
                                                                            "taker": instrument.ASSUMED["taker_fee"]})


def after_another(groups: Sequence[Mapping], group: Mapping) -> Mapping | None:
    """Of the other contracts' differences with a known cause of their own, the latest order one seen before `group` was decided,
    when what `group` first differs in is an entry's quantity alone: contracts share one account, so an entry sized from equity can
    differ for what that difference left in it (#6587). Named, never a cause: nothing here shows that it is."""
    def seen(other: Mapping) -> int:
        """When the sides first showed it: a differing order's sending, or its fill."""
        return min((side["init_ns"] or 0) if row["stage"] == "decision" else side["fill"]["ts_ns"]
                   for row in other["orders"] if row["stage"] for side in (row["run"], row["replay"])
                   if side and (row["stage"] == "decision" or side["fill"]))

    if not causes.size_alone(group):
        return None
    earlier = [other for other in groups if other["instrument"] != group["instrument"] and other.get("first") is not None
               and other.get("cause") not in (None, "unexplained", "consequence") and seen(other) < group["at_ns"]
               and ((other.get("evidence") or {}).get("first") or "") < group["at"]]  # and so did the input its cause names
    return max(earlier, key=seen, default=None)


def lost_before(result: Mapping, group: Mapping) -> str | None:
    """The first minute `group`'s contract lost before `group`, which differs in a decision, was decided. For an
    unexplained group it is no cause: the replay on the bars the run received did not decide as the run (causes.judged). Named beside the refusal, which stands."""
    bars = ((result.get("inputs") or {}).get(symbol_of(group.get("instrument") or "")) or {}).get("bars") or {}
    return next((at for at in bars.get("missing", ())[:1] if at < group["at"] and group["stage"] == "decision"), None)


def kline_before(result: Mapping, group: Mapping) -> dict | None:
    """The last longer kline of those the inputs list (the first LISTED of each contract) that had not come in time when
    `group` was decided, which a replay does at the kline's own stamp, 1 ms before its close: another contract's too, as
    one instance may rank every contract by it (#6704). As `lost_before`, named beside the refusal, which stands."""
    found = [item for contract in (result.get("inputs") or {}).values()
             for item in (contract.get("bars") or {}).get("late_aggregate") or ()
             if item["bucket_end"] <= utc_text(group["at_ns"] + MILLISECOND_NS)]
    return max(found, key=lambda item: (item["bucket_end"], item["bar_type"]), default=None)


def divergence(result: Mapping) -> str | None:
    """Why a comparison (comparison.json) shows the run deciding unlike its replay, or None: an order group that differs
    for no known cause, an order refused on one side alone, a look-ahead suspect or an equity minute that differs for no
    known cause. A difference with a known cause (data, terms, a hold, unbooked funding, a consequence) is no divergence, but
    such an order in its group is. Paper's in-run comparison
    (paper.parity) and Live's Paper reconciliation (live.reconcile) judge by it."""
    summary = result.get("summary") or {}
    groups = [group for group in result.get("groups") or [] if group]
    unexplained = [group for group in groups if group.get("cause") == "unexplained"]
    if unexplained:
        lost = sorted(at for group in unexplained if (at := lost_before(result, group)))
        klines = [item for group in unexplained if (item := kline_before(result, group))]
        follow = [other for group in unexplained if (other := after_another(groups, group))]
        return f"{len(unexplained)} order group(s) differ for no known cause" + (
            f"; {len(lost)} of them after minutes lost on the contract (the first at {lost[0]})" if lost else "") + (
            f"; {len(klines)} of them after a longer kline that had not come in time (before the first of them "
            f"{klines[0]['bar_type']} closing at {klines[0]['bucket_end']})" if klines else "") + (
            f"; {len(follow)} of them in the quantity of an entry alone, after an explained difference of another contract "
            f"({follow[0]['cause']}, its group of {follow[0]['at']})" if follow else "")
    refused = [group["at"] for group in groups if any(row.get("refused_alone") for row in group.get("orders", ()))]
    if refused:
        return f"{len(refused)} order group(s) with an order that one side alone had refused and neither filled (the first of {refused[0]})"
    if summary.get("look_ahead_suspects"):
        return f"{summary['look_ahead_suspects']} look-ahead suspect(s)"
    if summary.get("equity_unexplained_minutes"):
        return f"{summary['equity_unexplained_minutes']} equity minute(s) differ for no known cause"
    return None
