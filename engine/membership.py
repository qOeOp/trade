"""A running contract's universe membership, month by month, as Paper and Live read it (coverage U9).

The run's universe file gives the months up to its first; each later month comes from a file the host writes beside
it, `membership/<YYYY-MM>.json` ({"market_day", "members"}: the run's contracts in that month's universe), computed
from Binance's public daily klines from the last hours before the month on (market.universe.month_file). The runner reads a month's file when the source or the entry check first
looks after the month began; until it is there the contract is no member, so entries are not sent and the contract
only reduces (docs/plans/paper-monthly-membership-20261111.zh.md). From the read of Binance's contract list that shows
its delisting scheduled it is no member either, as in a replay from the notice on
(docs/plans/entry-stop-at-delisting-notice-20261227.zh.md).
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
import hashlib
import json
from pathlib import Path

from engine.config import Refusal

MONTHS = "membership"  # beside the universe file
# How long before a month its file is first tried: a contract that has traded on that day already meets the rule's last
# day. An uncalibrated example value, hours enough to outlast a restart or a stalled network.
AHEAD_NS = 12 * 3600 * 10**9
RETRY_SECONDS = 600  # between tries of one month: Binance did not answer, or a contract has yet to trade that day


class Tries:
    """A host's tries at each run's next month, in memory: one a RETRY_SECONDS, and one at once when the month begins, when
    whatever was yet to trade has or has not."""

    def __init__(self) -> None:
        self._last: dict[object, tuple[str, bool, float]] = {}

    def may(self, run: object, month: str, now_ns: int, at: float) -> bool:
        """Whether to try `run`'s `month` now, monotonic time `at`; True counts as the try."""
        begun = month <= f"{datetime.fromtimestamp(now_ns // 10**9, UTC):%Y-%m}"
        last = self._last.get(run)
        if last is not None and last[:2] == (month, begun) and at - last[2] < RETRY_SECONDS:
            return False
        self._last[run] = (month, begun, at)
        return True


def month_due(inputs: Path, first: str, now_ns: int) -> str | None:
    """The month (YYYY-MM) whose file the host is to write next in `inputs`/MONTHS: the one after the latest it holds, or
    after `first`, which the universe file covers; None until AHEAD_NS before it begins. One at a time, so no month is
    passed over."""
    last = max([first, *(path.stem for path in (inputs / MONTHS).glob("*.json"))])
    begins = month_end_ns(int(datetime.fromisoformat(f"{last}-01T00:00:00+00:00").timestamp()) * 10**9)
    return f"{datetime.fromtimestamp(begins // 10**9, UTC):%Y-%m}" if now_ns >= begins - AHEAD_NS else None


def month_end_ns(at_ns: int) -> int:
    """The first instant of the UTC month after the one holding `at_ns`."""
    moment = datetime.fromtimestamp(at_ns // 10**9, UTC)
    following = date(moment.year + moment.month // 12, moment.month % 12 + 1, 1)
    return int(datetime(following.year, following.month, 1, tzinfo=UTC).timestamp()) * 10**9


def opening(intervals, start_ns: int, end_ns: int) -> list[tuple[int, int]]:
    """A contract's membership in the universe file from `start_ns` to `end_ns`, the end of the months it holds."""
    from engine.load import episode_membership  # Nautilus: paper serve reads MONTHS without it (month_due)
    return [(max(low, start_ns), min(high, end_ns)) for low, high in episode_membership(tuple(intervals), None)
            if high > start_ns and low < end_ns]


class Noticed(Sequence):
    """A contract's `universe_membership` in the replay of a Paper or Live run that gave its source a PRE_CLOSE at `at_ns`
    (engine.load.derived_instruments): `intervals` until then, as the run knew no better, and cut there from then on. `now`:
    the source's clock, None while the source is built. A research replay's is cut from the start."""

    def __init__(self, intervals, at_ns: int):
        self._intervals, self._at_ns = tuple(tuple(interval) for interval in intervals), at_ns
        self.now: Callable[[], int] | None = None

    def _held(self) -> tuple[tuple[int, int], ...]:
        if self.now is None or self.now() < self._at_ns:
            return self._intervals
        return tuple((low, min(high, self._at_ns)) for low, high in self._intervals if low < self._at_ns)

    def __getitem__(self, index):
        return self._held()[index]

    def __len__(self) -> int:
        return len(self._held())


class Membership(Sequence):
    """A contract's `universe_membership`: [start_ns, end_ns) intervals known until `known_until_ns`, growing as the
    month files in `months` arrive. `now` is the clock it is read at; `record(event, **fields)` journals each month
    read (`membership`, with the file's sha256) and, once per month, a month whose file is not there yet
    (`membership_stale`, with `stale_code`). A copy taken earlier keeps the months it held. `listed` leaves out the time
    from a read that shows the contract's delisting scheduled to one that shows it withdrawn, and journals both."""

    def __init__(self, symbol: str, intervals, known_until_ns: int, months: Path | None, *,
                 now: Callable[[], int], record: Callable[..., None], stale_code: str):
        self.symbol, self.known_until_ns, self._months = symbol, known_until_ns, months
        self._intervals = [tuple(interval) for interval in intervals]
        self._now, self._record, self._stale_code = now, record, stale_code
        self._stale: set[str] = set()
        self.scheduled = False  # whether Binance has the contract's delisting scheduled, by the latest read
        self._cuts: list[tuple[int, int | None]] = []  # [from, to) out of the pool for it; None: still scheduled

    def _refresh(self) -> None:
        while self._months is not None and self._now() >= self.known_until_ns:
            month = datetime.fromtimestamp(self.known_until_ns // 10**9, UTC).strftime("%Y-%m")
            path = self._months / f"{month}.json"
            try:
                data = path.read_bytes()
            except FileNotFoundError:
                if month not in self._stale:
                    self._stale.add(month)
                    self._record("membership_stale", code=self._stale_code, symbol=self.symbol, month=month)
                return
            try:
                members = json.loads(data)["members"]
                if not isinstance(members, list) or not all(isinstance(member, str) for member in members):
                    raise ValueError("members is not a list of symbols")
            except (ValueError, KeyError, TypeError) as exc:
                raise Refusal("UNIVERSE_FILE_INVALID", f"{path}: {exc}") from exc
            end = month_end_ns(self.known_until_ns)
            member = self.symbol in members
            if member and self._intervals and self._intervals[-1][1] == self.known_until_ns:
                self._intervals[-1] = (self._intervals[-1][0], end)
            elif member:
                self._intervals.append((self.known_until_ns, end))
            self._record("membership", symbol=self.symbol, month=month, member=member,
                         sha256=hashlib.sha256(data).hexdigest())
            self.known_until_ns = end

    def listed(self, row) -> None:
        """Take the contract's row of a read of Binance's contract list. One that shows it neither trading nor scheduled
        (it settles, halts or is missing) changes nothing; a postponed delisting is still scheduled."""
        from engine.delisting import PERPETUALS, scheduled_ms  # Nautilus, as opening
        when = scheduled_ms(row)
        if (when is not None) == self.scheduled or when is None and not (
                isinstance(row, dict) and row.get("status") == "TRADING" and row.get("contractType") in PERPETUALS
                and type(row.get("deliveryDate")) is int):
            return
        at, self.scheduled = self._now(), when is not None
        self._cuts = [*self._cuts, (at, None)] if self.scheduled else [*self._cuts[:-1], (self._cuts[-1][0], at)]
        self._record("delisting_scheduled", symbol=self.symbol, ts_event=at, scheduled_ms=when)

    def _held(self) -> tuple[tuple[int, int], ...]:
        self._refresh()
        found = self._intervals
        for since, until in self._cuts:
            found = [piece for low, high in found
                     for piece in ((low, min(high, since)), (high if until is None else max(low, until), high))
                     if piece[0] < piece[1]]
        return tuple(found)

    def __getitem__(self, index):
        return self._held()[index]

    def __len__(self) -> int:
        return len(self._held())

    def __iter__(self):
        return iter(self._held())

    def __repr__(self) -> str:
        return f"Membership({self.symbol}, {self._intervals!r}, cut {self._cuts!r})"

    def member_at(self, at_ns: int) -> bool:
        return any(low <= at_ns < high for low, high in self)

