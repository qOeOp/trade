"""The live feed brought to the replay's cadence (one MARK a minute, one funding update per settlement), for Paper
and Live alike."""
from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, ClassVar

from nautilus_trader.model import FundingRateUpdate

from engine.config import MINUTE_NS

HOUR_NS = 60 * MINUTE_NS  # Binance's shortest funding interval


@dataclass
class Cadence:
    """Per instrument and consumer: which live MARK and funding updates count."""
    mark_minute: int | None = None
    next_funding_ns: int | None = None
    # (instrument ID, settled_ns, next_funding_ns, ts_event) -> [(settlement hour, published rate or None for the
    # stream's)] from the settlement named before a feed gap through the update after it
    # (engine.warmup_read.published_settlements); None in a process that set none
    published: ClassVar[Callable[[Any, int, int, int], list[tuple[int, Any]]] | None] = None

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
        estimate after a settlement comes an hour or more after it; one not published yet has the stream's rate. A settlement of the source's start hour is not here: a
        declared history holds one stamped T, and the warm-up gives one stamped after T (engine.history, step 6). An
        estimate before the named time that names a later one is no settlement: Binance moved it when it changed the
        funding interval. An estimate without a next funding time (Binance sent 0) is none either, and keeps the one
        known."""
        if update.next_funding_ns is None:
            return []
        settled, self.next_funding_ns = self.next_funding_ns, update.next_funding_ns
        if settled is None or update.next_funding_ns <= settled or update.ts_event < settled:
            return []
        found: list[tuple[int, Any]] = [(settled, None)]
        published = Cadence.published  # through the class: a partial is bound as a method on an instance
        if published is not None and update.ts_event >= settled + HOUR_NS:
            try:
                found = published(update.instrument_id, settled, update.next_funding_ns, update.ts_event) or found
            except (OSError, ValueError) as exc:  # the stream's own settlement still counts, as before #4532
                print(f"funding settlements of {update.instrument_id} after {settled} not read: {exc}",
                      file=sys.stderr, flush=True)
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
