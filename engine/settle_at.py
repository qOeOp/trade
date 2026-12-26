"""A replay's settlement at a price between the contract's ticks, as the comparison's replay of a Paper run makes it
(engine.settlement): before it the contract is published with that price's decimals, without which Nautilus leaves the
position open. engine.run.stream ends a chunk before it and calls the object given here."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import Any

from engine import held, recovery
from engine.load import priced_at


class At:
    """The settlements of one time that need it."""

    def __init__(self, engine: Any, closes: list):
        self.engine, self.closes = engine, closes

    def __call__(self, end: int) -> None:
        """After the events up to `end`."""
        for close in self.closes:
            contract = self.engine.cache.instrument(close.instrument_id)
            self.engine.add_instrument(priced_at(contract, close.close_price.as_decimal())[0])


def mark(engine: Any, events: Iterable, closes: Iterable) -> Iterable:
    """`events` with an At before the first event of each such settlement's time, of the InstrumentClose `closes`;
    `events` itself when there is none."""
    between = sorted((close for close in closes if close.close_price.as_decimal()
                      % engine.cache.instrument(close.instrument_id).price_increment.as_decimal()),
                     key=lambda close: close.ts_init)
    return _marked(engine, events, between) if between else events


def _marked(engine: Any, events: Iterable, left: list) -> Iterator:
    for event in events:
        if left and not isinstance(event, held.Held | recovery.Cuts) and event.ts_init >= left[0].ts_init:
            yield At(engine, [close for close in left if close.ts_init <= event.ts_init])
            left = [close for close in left if close.ts_init > event.ts_init]
        yield event
