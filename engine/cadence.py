"""The live feed brought to the replay's cadence (one MARK a minute, one funding update per settlement), for Paper
and Live alike."""
from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, ClassVar

from nautilus_trader.model import FundingRateUpdate

from engine.config import MINUTE_NS
from engine.warmup_log import utc

# The first estimate after a settlement carries its rate only when it comes right after it (2026-11-15 probes); one
# a feed gap delays longer is the next window's (#5171). Binance lists a settlement in its funding-rate history
# within 2 to 21 s (engine.warmup_read.PUBLISH_NS).
LATE_NS = MINUTE_NS


@dataclass
class Cadence:
    """Per instrument and consumer: which live MARK and funding updates count."""
    mark_minute: int | None = None
    next_funding_ns: int | None = None
    # (instrument ID, settled_ns, next_funding_ns, ts_event) -> [(settlement hour, published rate or None for the
    # stream's)] from the settlement named before a feed gap through the update after it
    # (engine.warmup_read.published_settlements); None in a process that set none
    published: ClassVar[Callable[[Any, int, int, int], list[tuple[int, Any]]] | None] = None

    def __post_init__(self) -> None:
        # The last rate estimated for the settlement at next_funding_ns; not a field, so a checkpoint (asdict) keeps
        # none and a restored cadence has the stream's rate where it would read it.
        self.estimate: Any = None
        # When Binance delisted the contract; not a field either: a recovery drops what never comes (drop_settlements).
        self.stopped_ns: int | None = None

    def end(self, stopped_ns: int) -> None:
        """Binance delisted the contract at `stopped_ns`: a settlement named at or after it never comes, by a later
        estimate either."""
        self.stopped_ns = stopped_ns
        if self.next_funding_ns is not None and self.next_funding_ns >= stopped_ns:
            self.next_funding_ns = None

    def mark(self, update) -> bool:
        """The first MARK of each minute passes."""
        minute = update.ts_event // MINUTE_NS
        if self.mark_minute is not None and minute <= self.mark_minute:
            return False
        self.mark_minute = minute
        return True

    def funding(self, update) -> list[FundingRateUpdate]:
        """The settlements the live estimates passed, if this update is the first after them: the updates the replay
        gives, with the rate settled, each stamped at its settlement's hour and naming it as its next funding. The
        replay's update is stamped at Binance's settlement time, which can be some milliseconds after the hour.
        Binance's first estimate after a settlement carried the settled rate in the native probes (2026-11-15: the
        rate its funding-rate history then published); the sealing step accounts with the rate Binance publishes. A
        feed silent past more than one settlement (#4532) brings the rate of the latest only: the settlements and
        their rates are then Binance's published ones (`published`, set by the runner), read only when the first
        estimate after a settlement comes a minute or more after it (LATE_NS), when it is the next window's; one not
        published yet has the stream's rate, the one named before the gap the last estimate before it. A settlement of
        the source's start hour is not here: a declared history holds one stamped T, and the warm-up gives one stamped
        after T (engine.history, step 6). An
        estimate before the named time that names a later one is no settlement: Binance moved it when it changed the
        funding interval. An estimate without a next funding time (Binance sent 0) is none either, and keeps the one
        known."""
        if update.next_funding_ns is None:
            return []
        settled, self.next_funding_ns = self.next_funding_ns, update.next_funding_ns
        if self.stopped_ns is not None:
            self.end(self.stopped_ns)
        before, self.estimate = self.estimate, update.rate
        if settled is None or update.next_funding_ns <= settled or update.ts_event < settled:
            return []
        found: list[tuple[int, Any]] = [(settled, None)]
        if update.ts_event < settled + LATE_NS:
            return self._updates(update, found)
        found = [(settled, before)]
        published = Cadence.published  # through the class: a partial is bound as a method on an instance
        if published is not None:
            try:
                found = [(stamp, before if rate is None and stamp == settled else rate) for stamp, rate in
                         published(update.instrument_id, settled, update.next_funding_ns, update.ts_event) or found]
            except (OSError, ValueError) as exc:  # the settlement still counts, at the last estimate before it
                print(f"Funding settlements of {update.instrument_id} after {utc(settled)} could not be read ({exc}); the "
                      f"settlement counts at the last estimate before it.",
                      file=sys.stderr, flush=True)
        return self._updates(update, found)

    @staticmethod
    def _updates(update, found: list[tuple[int, Any]]) -> list[FundingRateUpdate]:
        return [FundingRateUpdate(update.instrument_id, update.rate if rate is None else Decimal(rate), stamp,
                                  update.ts_init, None, stamp) for stamp, rate in found]

    @staticmethod
    def wrap(name: str, attribute: str, deliver: Callable[[Any, Any, Any], Any],
             skipped: Callable[[Any], Any] = lambda update: None) -> Callable[[Any, Any], Any]:
        """The runner's `name` callback (on_mark_price or on_funding_rate): the instance's Cadence of the update's
        contract (its `attribute`, by instrument ID) decides which live update counts, `deliver(instance, passed,
        update)` takes the update the replay gives for it and `skipped(update)` every other."""
        def callback(self, update):
            cadence = getattr(self, attribute).setdefault(str(update.instrument_id), Cadence())
            if name == "on_mark_price":
                return deliver(self, update, update) if cadence.mark(update) else skipped(update)
            passed = cadence.funding(update)
            if not passed:
                return skipped(update)
            for each in passed:
                deliver(self, each, update)
            return None
        return callback


def drop_settlements(saved: dict, ended: Mapping[str, int | None], now: int) -> None:
    """Drop from a checkpoint the settlements it follows of the contracts that stopped trading (`ended`, with when, None
    if Binance does not say), all but one between its cut and `now` and before that, which may have fallen while the run
    was down: one the cut had passed was the contract's last, and one still ahead or not before the delisting never comes. rc7 delivers no estimate of such a contract that names a later one, so
    either would stay due and hold a recovery (engine.paper_session.settlement_due)."""
    funding = (saved.get("recorder") or {}).get("funding", {})
    cadences = [source["cadence"] for source in saved.get("sources", {}).values()]
    for iid, stopped in ended.items():
        last = now if stopped is None else min(now, stopped - 1)
        if iid in funding and not saved["cut_ns"] < (funding[iid] or 0) <= last:
            funding[iid] = None
        for cadence in cadences:
            if iid in cadence and not saved["cut_ns"] < (cadence[iid]["next_funding_ns"] or 0) <= last:
                cadence[iid]["next_funding_ns"] = None
