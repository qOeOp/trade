"""A run's equity path against its replay's (crosscheck.comparison): each position's funding on either side, the replay's
value at each minute, and the cause of each minute that differs."""

from __future__ import annotations

import ast
from bisect import bisect_right
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
import csv
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
from functools import cache
import gzip
from itertools import pairwise
from pathlib import Path
from types import MappingProxyType

from engine.config import ACCOUNT_CONTRACT, MINUTE_NS, symbol_of, utc_text
from ledger import native_reports


MILLISECOND_NS = 10**6
MARKED_NS = 2 * 10**9  # Binance sends every contract's mark each second
LISTED = 50  # bars listed per contract and kind; the counts are complete


def text(value: Decimal | None) -> str | None:
    return None if value is None else format(value.normalize(), "f")


def amount(value) -> Decimal | None:
    """A Nautilus amount ("0.25 USDT", "0.25") as a Decimal."""
    if value is None or value == "":
        return None
    return Decimal(str(value).split()[0])


def run_funding(settled: Iterable[Mapping]) -> dict[str, Decimal]:
    """Each position's funding from a run's settlements ({positions: {position ID: signed quantity}, rate, mark}), as
    the replay settles each position (crosscheck.run_journal.settle)."""
    from crosscheck.run_journal import settle
    found: dict[str, Decimal] = {}
    for item in settled:
        if item.get("rate") is None or item.get("mark") is None:
            continue
        for position, quantity in (item.get("positions") or {}).items():
            found[position] = found.get(position, Decimal(0)) + settle({position: quantity}, item["rate"], item["mark"])
    return found


def replay_funding(reports: Path | None) -> dict[str, Decimal]:
    """Each replay position's funding: the FUNDING adjustments its positions.csv row lists."""
    found: dict[str, Decimal] = {}
    path = reports / "positions.csv" if reports else None
    if path is None or not path.is_file():
        return found
    from engine.native_csv import dict_reader
    with path.open(newline="", encoding="utf-8") as handle:
        for row in dict_reader(handle):
            for adjustment in ast.literal_eval(row.get("adjustments") or "[]"):
                if adjustment.get("adjustment_type") == "FUNDING":
                    found[row["position_id"]] = (found.get(row["position_id"], Decimal(0))
                                                 + (amount(adjustment.get("pnl_change")) or Decimal(0)))
    return found


def replay_equity(reports: Path, minutes: list[int]) -> list[list]:
    """The replay's equity at each run snapshot minute: its account balance after the minute's bar plus the open
    profit of its positions at that bar's close."""
    with (reports / "account.csv").open(newline="", encoding="utf-8") as handle:
        # By time alone: rows of one instant keep the order Nautilus wrote them in, the last being the latest.
        balances = sorted(((round(datetime.fromisoformat(row["ts_event"]).timestamp() * 1000) * MILLISECOND_NS,
                            Decimal(row["total"])) for row in csv.DictReader(handle)), key=lambda item: item[0])
    open_profit: dict[int, Decimal] = {}
    exposures = reports / "exposures.csv.gz"
    if exposures.is_file():
        with gzip.open(exposures, "rt", newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                at = int(row["ts_event_ns"])
                open_profit[at] = open_profit.get(at, Decimal(0)) + (amount(row["unrealized_pnl"]) or Decimal(0))
    path, i, balance = [], 0, None
    for minute in sorted(minutes):
        close = minute + MINUTE_NS - MILLISECOND_NS
        while i < len(balances) and balances[i][0] <= close:
            balance = balances[i][1]
            i += 1
        if balance is not None:
            path.append([minute, str(balance + open_profit.get(close, Decimal(0)))])
    return path


type Ranges = Callable[[str, Collection[int]], Mapping[int, tuple[Decimal, Decimal]]]
"""Of a contract's archived MARK bars at these minutes, {minute: (low, high)}."""


def _open(compared: Iterable[Mapping], cut: int) -> Iterator[tuple[str, Decimal, float | None]]:
    """The positions the run held at `cut`: contract, signed quantity and entry price."""
    for group in compared:
        sign = 1 if group["side"] == "BUY" else -1
        quantity, opened = Decimal(0), None
        for row in group["orders"]:
            fill = (row["run"] or {}).get("fill")
            if not fill or fill["ts_ns"] > cut:
                continue
            opening = row["side"] == group["side"]
            quantity += sign * Decimal(fill["qty"]) * (1 if opening else -1)
            if opening:
                opened = float(fill["px"])
        if quantity:
            yield symbol_of(group["instrument"]), quantity, opened


def _rounded(mark: Decimal, places: int) -> Decimal:
    """A live mark as Nautilus writes it: at its instrument's precision, half to even (rc7 parse_mark_price, Price.from_decimal_dp)."""
    return mark.quantize(Decimal(1).scaleb(-places), ROUND_HALF_EVEN)


type Places = Mapping[str, Sequence[tuple[int, int]]]
"""By contract, its price precision in the run: [(from this close on, decimals)], as comparison._places gives it."""


def _places_at(places: Places, symbol: str, minute: int) -> int | None:
    """The contract's precision when the run valued `minute`; before its first bar that bar's, None when unknown."""
    known = places.get(symbol) or ()
    return known[max(bisect_right(known, minute + MINUTE_NS, key=lambda item: item[0]) - 1, 0)][1] if known else None


def mark_rounding(compared: Iterable[Mapping], minute: int, cut: int, marks: Callable[[str], Mapping[int, Decimal] | None],
                  places: Places) -> Decimal | None:
    """The equity the run has over the replay at `minute` only because its marks are rounded (_rounded), while a
    replay's MARK is the archive's close: over the positions open at `cut`, each one's profit at the rounded close less
    that at the close, in binary floating point and rounded to money as Nautilus does it (rc7
    Position.try_unrealized_pnl). None when an open position's entry, the archive's close of that minute (`marks`) or
    the contract's precision (`places`) is unknown. For groups that agree, whose fills are the replay's."""
    from nautilus_trader.model import Currency, Money
    usdt = Currency.from_str(ACCOUNT_CONTRACT["base_currency"])
    total = Decimal(0)
    for symbol, quantity, opened in _open(compared, cut):
        close = (marks(symbol) or {}).get(minute)
        if opened is None or close is None or (precision := _places_at(places, symbol, minute)) is None:
            return None
        at_rounded, at_close = (Money(float(quantity) * (float(mark) - opened), usdt).as_decimal()
                                for mark in (_rounded(close, precision), close))
        total += at_rounded - at_close
    return total


def stale_marks(compared: Iterable[Mapping], minute: int, since: int, cut: int, marks: Callable[[str], Mapping[int, Decimal] | None],
                ranges: Callable[[str], Mapping[int, tuple[Decimal, Decimal]]], places: Places) -> tuple[Decimal, Decimal] | None:
    """The least and the most the run's equity can have over the replay's at `minute` when each contract held at `cut`
    was valued at some mark of that minute, or of `since`, in place of the minute's close: the archive's lowest and
    highest there (`ranges`). What is held both ways of one contract moves with no mark. None when a bar or a contract's
    precision is unknown."""
    held: dict[str, Decimal] = {}
    for symbol, quantity, _ in _open(compared, cut):
        held[symbol] = held.get(symbol, Decimal(0)) + quantity
    least = most = Decimal(0)
    for symbol, quantity in held.items():
        close, seen = (marks(symbol) or {}).get(minute), ranges(symbol)
        if close is None or (precision := _places_at(places, symbol, minute)) is None or not {since, minute} <= seen.keys():
            return None
        ends = [quantity * (_rounded(mark, precision) - close) for mark in (
            min(seen[since][0], seen[minute][0]), max(seen[since][1], seen[minute][1]))]
        least, most = least + min(ends), most + max(ends)
    return least, most


def _silences(taken: Iterable[int], outages: Iterable[tuple[int, int]]) -> dict[int, int]:
    """The minutes whose last marks a Paper run did not have, each with the first minute whose marks it can be valued at.
    Those beside one in which it received no mark of any contract (it takes a minute's value at the next minute's first
    mark): itself, or, after such minutes, the last one before them, for a contract that has had no mark since. And one
    at whose end its market connection was down (`outages`: [down, up]): the one it went down in, or the one before when
    that was within MARKED_NS of its start, for a contract without a mark in it yet."""
    minutes = sorted(taken)
    found: dict[int, int] = {}
    for before, after in pairwise(minutes):
        if after - before > MINUTE_NS:
            found.setdefault(before, before)
            found[after] = before
    for down, up in outages:
        last = bisect_right(minutes, down) - 1
        if last >= 0 and down < minutes[last] + MINUTE_NS < up:
            minute = minutes[last]
            since = minutes[last - 1] if last and down < minute + MARKED_NS else minute
            found[minute] = min(since, found.get(minute, minute))
    return found


def _firsts(items: list[tuple[int, int]]) -> tuple[list[int], list[tuple[int, ...]]]:
    """Rows by fill time ([(fill ns, position)]) and, for each prefix, its first LISTED positions: the rows filled by
    a cut, found by one bisection, so that a differing minute reads no other row (#5082)."""
    items.sort()
    first: tuple[int, ...] = ()
    firsts = [first]
    for _, position in items:
        if len(first) < LISTED or position < first[-1]:
            first = tuple(sorted((*first, position)))[:LISTED]
        firsts.append(first)
    return [fill for fill, _ in items], firsts


def equity_differences(run_equity: list[tuple[int, Decimal]], replayed: Mapping[int, Decimal],
                       compared: list[dict] | None, taken: Mapping[int, int],
                       paused: Iterable[tuple[int, int]] = (),
                       marks: Callable[[str], Mapping[int, Decimal] | None] = lambda symbol: None,
                       places: Places = MappingProxyType({}), ranges: Ranges = lambda symbol, minutes: {},
                       outages: Iterable[tuple[int, int]] = ()) -> list[dict]:
    """Each minute whose equities differ by more than native_reports.MONEY, with what the comparison knows of it (`cause`):
    `orders_differ` when a group that differs has a fill on either side by then (the equity follows the order
    differences already attributed), else `fill_timing` when an order filled on both sides is counted in the minute on
    one side only, else `paused` when a Paper run was down in the minute (`paused`: the [pause, resume] of each
    interruption, paper.compare), else `mark_rounding` when
    the difference is exactly the one its price-precision marks make on the open positions (mark_rounding, to
    native_reports.MONEY; user 2026-11-24, 「授权全部按建议修」), else `stale_marks` beside a minute in which a Paper run received
    no mark at all or at whose end its market connection was down (`outages`, paper.compare), when the marks it can hold make the difference (stale_marks, #6865) and a minute away from any such silence
    comes later whose own cause would not hide a difference that lasts, else `unexplained`; `orders` names the run's orders of that cause. A
    run values a minute at the last mark it received in it, and from its pause until its recovery went live after the
    resume it received none, so it values the minute it paused in at a mark from before then, not at the minute's last
    mark (Paper runs 3 and 4, 2026-11-18, held; a recovered run alike, #5886).

    A replay values a minute after its bar's close, the fills that bar caused included, at the MARK bar's close. A run
    values it when it took the minute's value (`taken`: {minute: the run clock then}: Paper's snapshot, at the next
    minute's first mark; without one the minute's end: Live's, whose host clock is not its fills' venue clock, #3660), before the minute's bar reached its source: the fills that bar caused fall in the next minute (audit
    runs 52 to 54, 2026-11-15: a BTC entry's commission and its open profit to the minute's MARK close, 0.10 to 0.12
    USDT)."""
    names: list[str] = []
    sides: tuple[list[tuple[int, int]], ...] = ([], [])  # rows of differing groups by each side's fill
    same: list[tuple[int, int, int]] = []  # rows of agreeing groups filled on both sides: (run, replay, position)
    for group in compared or []:
        for row in group["orders"]:
            fills = [((row[side] or {}).get("fill") or {}).get("ts_ns") for side in ("run", "replay")]
            names.append((row["run"] or row["replay"])["order"])
            if group["class"] != "same":
                for fill, rows in zip(fills, sides, strict=True):
                    if fill is not None:
                        rows.append((fill, len(names) - 1))
            elif fills[0] is not None and fills[1] is not None:
                same.append((fills[0], fills[1], len(names) - 1))
    (run_fills, run_firsts), (replay_fills, replay_firsts) = map(_firsts, sides)
    same.sort()
    reach = max((abs(a - b) for a, b, _ in same), default=0)  # an agreeing row's fills lie this close at most
    silences = _silences(taken, outages)
    interruptions = list(paused)

    def down(minute: int) -> bool:
        return any(minute <= resume and minute + MINUTE_NS > pause for pause, resume in interruptions)
    plain = 0  # the last minute in which a difference that lasts would have shown
    ranged = cache(lambda symbol: ranges(symbol, {*silences, *silences.values()}))
    found: list[dict] = []
    for minute, value in run_equity:
        if minute not in replayed:
            continue
        shows = minute not in silences and not down(minute)
        if abs(value - replayed[minute]) <= native_reports.MONEY:
            plain = max(plain, minute) if shows else plain
            continue
        run_cut, replay_cut = taken.get(minute, minute + MINUTE_NS), minute + MINUTE_NS - MILLISECOND_NS
        differ = [names[i] for i in sorted({*run_firsts[bisect_right(run_fills, run_cut)],
                                            *replay_firsts[bisect_right(replay_fills, replay_cut)]})[:LISTED]]
        low, high = (bisect_right(same, cut, key=lambda item: item[0]) for cut in
                     (min(run_cut, replay_cut - reach), max(run_cut, replay_cut + reach)))
        timing = [names[i] for i in sorted(i for a, b, i in same[low:high]
                                           if (a <= run_cut) != (b <= replay_cut))[:LISTED]]
        cause, orders = (("orders_differ", differ) if differ else ("fill_timing", timing) if timing
                         else ("paused", []) if down(minute) else ("unexplained", []))
        if cause == "unexplained" and compared is not None:
            rounding = mark_rounding(compared, minute, run_cut, marks, places)
            if rounding is not None and abs(value - replayed[minute] - rounding) <= native_reports.MONEY:
                cause = "mark_rounding"
            elif minute in silences:
                held = stale_marks(compared, minute, silences[minute], run_cut, marks, ranged, places)
                if held and held[0] - native_reports.MONEY <= value - replayed[minute] <= held[1] + native_reports.MONEY:
                    cause = "stale_marks"
        if shows and cause in ("mark_rounding", "unexplained"):  # any other cause here takes a difference of any size
            plain = max(plain, minute)
        found.append({"minute": utc_text(minute), "minute_ns": minute, "run": str(value),
                      "replay": str(replayed[minute]), "difference": str(value - replayed[minute]), "cause": cause,
                      "orders": orders[:LISTED]})
    return [{**item, "cause": "unexplained"} if item["cause"] == "stale_marks" and item["minute_ns"] > plain else item for item in found]
