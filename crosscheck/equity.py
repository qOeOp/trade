"""A run's equity path against its replay's (crosscheck.comparison): each position's funding on either side, the replay's
value at each minute, the cause of each minute that differs, and the orders whose size follows it."""

from __future__ import annotations

import ast
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping
import csv
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
import gzip
from pathlib import Path
from types import MappingProxyType

from engine.config import ACCOUNT_CONTRACT, MINUTE_NS, symbol_of, utc_text
from ledger import native_reports


MILLISECOND_NS = 10**6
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


def mark_rounding(compared: Iterable[Mapping], minute: int, cut: int, marks: Callable[[str], Mapping[int, Decimal] | None],
                  places: Mapping[str, int]) -> Decimal | None:
    """The equity the run has over the replay at `minute` only because Nautilus writes a live mark at its instrument's
    precision, half to even (rc7 parse_mark_price, Price.from_decimal_dp), while a replay's MARK is the archive's
    close: over the positions open at `cut`, each one's profit at the rounded close less that at the close, in binary
    floating point and rounded to money as Nautilus does it (rc7 Position.try_unrealized_pnl). None when an open
    position's entry, the archive's close of that minute (`marks`: a contract's {minute: close}) or the contract's
    precision (`places`) is unknown. For groups that agree, whose fills are the replay's."""
    from nautilus_trader.model import Currency, Money
    usdt = Currency.from_str(ACCOUNT_CONTRACT["base_currency"])
    total = Decimal(0)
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
        if not quantity:
            continue
        symbol = symbol_of(group["instrument"])
        close = (marks(symbol) or {}).get(minute)
        if opened is None or close is None or symbol not in places:
            return None
        rounded = close.quantize(Decimal(1).scaleb(-places[symbol]), ROUND_HALF_EVEN)
        at_rounded, at_close = (Money(float(abs(quantity)) * sign * (float(mark) - opened), usdt).as_decimal()
                                for mark in (rounded, close))
        total += at_rounded - at_close
    return total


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


def _shown(group: Mapping) -> int:
    """When a group's two sides first showed a difference, whichever order it is in: a differing order's sending, or its fill."""
    return min((side["init_ns"] or 0) if row["stage"] == "decision" else side["fill"]["ts_ns"]
               for row in group["orders"] if row["stage"] for side in (row["run"], row["replay"])
               if side and (row["stage"] == "decision" or side["fill"]))


def _sized_alike(row: Mapping, equity: tuple[Decimal, Decimal], step: Decimal) -> bool:
    """An order pair that differs in size alone, both sizes one share of their own side's equity rounded down to `step`
    (a source's order_quantity): decided and filled within a minute at the same terms, price and fee rate, filled whole or not at all."""
    run, replay = row["run"], row["replay"]
    if not run or not replay or row.get("trail_unknown") or abs(run["init_ns"] - replay["init_ns"]) > MINUTE_NS or any(
            run.get(term) != replay.get(term)
            for term in ("type", "price", "trigger", "activation", "trailing_offset", "trailing_offset_type")):
        return False
    fills = run["fill"], replay["fill"]
    if any(fills) and (not all(fills) or fills[0]["px"] != fills[1]["px"] or run["qty"] != fills[0]["qty"]
                       or replay["qty"] != fills[1]["qty"] or abs(fills[0]["ts_ns"] - fills[1]["ts_ns"]) > MINUTE_NS):
        return False
    sizes = Decimal(run["qty"]), Decimal(replay["qty"])
    if all(fills) and abs(Decimal(fills[0]["commission"]) * sizes[1] - Decimal(fills[1]["commission"]) * sizes[0]) > \
            sum(sizes) * Decimal("1e-8"):  # each commission is rounded to eight decimals
        return False
    return max(size / held for size, held in zip(sizes, equity, strict=True)) < min(
        (size + step) / held for size, held in zip(sizes, equity, strict=True))


def _of_accounts(group: Mapping, step: Decimal | None, equity: Callable[[int], tuple[Decimal, Decimal] | None]) -> bool:
    """Whether every order of `group`, and its funding, differs in size alone, as the two sides' equity by the minute before the
    decision (_before) does."""
    entry = group["orders"][group["first"]] if group["stage"] == "decision" and group.get("first") is not None else None
    if step is None or entry is None or (entry["role"], entry["class"]) != ("entry", "quantity"):
        return False
    held, sizes = equity(_before(group)), [Decimal(entry[side]["qty"]) for side in ("run", "replay")]
    funding = [Decimal(group["funding"][side]) for side in ("run", "replay")]
    return held is not None and min(held) > 0 and all(
        _sized_alike(row, held, step) for row in group["orders"]) and \
        abs(funding[0] - funding[1] * sizes[0] / sizes[1]) <= native_reports.MONEY


def _before(group: Mapping) -> int:
    """The minute before the one at whose close `group` was decided: the last a source sizes an entry from."""
    decided = min(row[side]["init_ns"] for row in group["orders"][:1] for side in ("run", "replay") if row[side])
    return (decided + MILLISECOND_NS) // MINUTE_NS * MINUTE_NS - 2 * MINUTE_NS


def of_shared_account(group: Mapping, before: Iterable[Mapping], steps: Mapping[str, Decimal],
                      equity: Callable[[int], tuple[Decimal, Decimal] | None]) -> bool:
    """Contracts share one account: whether `group` differs only as much as the two accounts did when it was decided (#6587).
    It does so in size alone (_of_accounts; `equity`: a minute's, the run's and the replay's). Of the groups judged so far
    (`before`), one of another contract had shown a difference with a known cause by that minute's close, and none had shown
    by the decision a difference with no cause, or one that only follows another (`consequence`) and is no such size itself:
    what it did to the account is not explained."""
    if not _of_accounts(group, steps.get(symbol_of(group["instrument"])), equity):
        return False
    decided, explained = min(_shown(group), group["at_ns"]), False
    for other in before:
        cause, at = other.get("cause"), other["at_ns"] if other.get("first") is None else _shown(other)
        if cause in (None, "shared_account") or at >= decided:
            continue
        if cause == "unexplained" or cause == "consequence" and not _of_accounts(
                other, steps.get(symbol_of(other["instrument"])), equity):
            return False
        explained |= (cause != "consequence" and other.get("first") is not None and at < _before(group) + MINUTE_NS
                      and other["instrument"] != group["instrument"])
    return explained


def equity_differences(run_equity: list[tuple[int, Decimal]], replayed: Mapping[int, Decimal],
                       compared: list[dict] | None, taken: Mapping[int, int],
                       paused: Iterable[tuple[int, int]] = (),
                       marks: Callable[[str], Mapping[int, Decimal] | None] = lambda symbol: None,
                       places: Mapping[str, int] = MappingProxyType({})) -> list[dict]:
    """Each minute whose equities differ by more than native_reports.MONEY, with what the comparison knows of it (`cause`):
    `orders_differ` when a group that differs has a fill on either side by then (the equity follows the order
    differences already attributed), else `fill_timing` when an order filled on both sides is counted in the minute on
    one side only, else `paused` when a Paper run was down in the minute (`paused`: the [pause, resume] of each
    interruption, paper.compare), else `mark_rounding` when
    the difference is exactly the one its price-precision marks make on the open positions (mark_rounding, to
    native_reports.MONEY; user 2026-11-24, 「授权全部按建议修」), else `unexplained`; `orders` names the run's orders of that cause. A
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
    found = []
    for minute, value in run_equity:
        if minute not in replayed or abs(value - replayed[minute]) <= native_reports.MONEY:
            continue
        run_cut, replay_cut = taken.get(minute, minute + MINUTE_NS), minute + MINUTE_NS - MILLISECOND_NS
        differ = [names[i] for i in sorted({*run_firsts[bisect_right(run_fills, run_cut)],
                                            *replay_firsts[bisect_right(replay_fills, replay_cut)]})[:LISTED]]
        low, high = (bisect_right(same, cut, key=lambda item: item[0]) for cut in
                     (min(run_cut, replay_cut - reach), max(run_cut, replay_cut + reach)))
        timing = [names[i] for i in sorted(i for a, b, i in same[low:high]
                                           if (a <= run_cut) != (b <= replay_cut))[:LISTED]]
        down = any(minute <= resume and minute + MINUTE_NS > pause for pause, resume in paused)
        cause, orders = (("orders_differ", differ) if differ else ("fill_timing", timing) if timing
                         else ("paused", []) if down else ("unexplained", []))
        if cause == "unexplained" and compared is not None:
            rounding = mark_rounding(compared, minute, run_cut, marks, places)
            if rounding is not None and abs(value - replayed[minute] - rounding) <= native_reports.MONEY:
                cause = "mark_rounding"
        found.append({"minute": utc_text(minute), "minute_ns": minute, "run": str(value),
                      "replay": str(replayed[minute]), "difference": str(value - replayed[minute]), "cause": cause,
                      "orders": orders[:LISTED]})
    return found
