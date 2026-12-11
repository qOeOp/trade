"""Helpers shared by the engine's test modules: native report files, the Paper runner's session and patches, and a
fake native cache's order indexes."""

from __future__ import annotations

import csv
import math
import unittest
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any
from unittest import mock

# How long a test waits, in wall-clock seconds, for a Paper or Live warm-up's read at T on POOL: its prime and its read
# write the Catalog one after the other, which took 4.3 s on a loaded workstation, past the 5 s once waited (#4153).
READ_WAIT_S = 60


def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    """Write `rows` as a CSV file with a header of the first row's keys, as a native report file is laid out."""
    rows = list(rows)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def runner_market(catalog: Path, output: Path, bars: list, cache, mark, at: int) -> None:
    """What the runner writes beside a bare BacktestEngine's reports: its execution bars in the Catalog at `catalog`
    (engine.write_fill_volumes reads each fill's market there; an earlier call's bars are replaced) and its capital observer's last valuation, at `at`
    and the price `mark`, of the positions open in `cache` (exposures.csv.gz)."""
    from nautilus_trader.persistence import ParquetDataCatalog

    from engine.report import EXPOSURES, ExposureWriter
    import shutil
    output.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(catalog / "data" / "bars", ignore_errors=True)  # an earlier case's bars at the same times
    ParquetDataCatalog(str(catalog)).write_bars(bars)
    exposures = ExposureWriter(output / EXPOSURES)
    for position in cache.positions_open():
        exposures.write((at, str(position.id), str(position.notional_value(mark)), str(position.unrealized_pnl(mark)),
                         str(position.realized_pnl)))
    exposures.close()


def new_paper_session() -> mock.MagicMock:
    """engine.paper_session.Session of a new Paper run without the native cache: nothing saved, restored, refused,
    held or cut, and each start runs at once."""
    return mock.MagicMock(saved=None, ready=False, supported=False, holding=False, held=False, refused=None,
                          fallen=None, handing=None, since=None, restore_deadline=math.inf, working=set(), **{
                              "start.side_effect": lambda callback: callback(), "command.return_value": None,
                              "submitted.return_value": None, "metrics_after.return_value": None,
                              "due.return_value": None, "backend.accounts.return_value": {}})


def paper_start(test: unittest.TestCase) -> None:
    """A new_paper_session as the Paper run's session for the rest of `test`."""
    test.enterContext(paper_patch("SESSION", new_paper_session()))


@contextmanager
def paper_patch(name: str, new: Any = mock.DEFAULT, **kwargs: Any) -> Iterator[Any]:
    """mock.patch.object of `name` in each module of the Paper runner that holds it, all with the same replacement (a
    MagicMock of `kwargs` by default): its modules import the run's shared names (engine.paper_journal) by name."""
    from engine import paper, paper_journal, paper_recorder, paper_source

    new = mock.MagicMock(**kwargs) if new is mock.DEFAULT else new
    with ExitStack() as stack:
        for module in (paper_journal, paper_source, paper_recorder, paper):
            if hasattr(module, name):
                stack.enter_context(mock.patch.object(module, name, new))
        yield new


def order_indexes(orders: Callable[..., list]) -> dict[str, Callable[..., Any]]:
    """A fake native cache's order indexes (engine.order_rules.unclosed) read from `orders(**filters)` at each call:
    the open, in-flight and emulated ones empty, so every unclosed order is found through the IDs, as an initialized
    one is. An order's ID is the fake object's identity."""
    def ids(closed: bool | None, **filters) -> list[int]:
        return [id(order) for order in orders(**filters)
                if closed is None or getattr(order, "is_closed", False) == closed]

    return {"client_order_ids_open": lambda **_: [], "client_order_ids_inflight": lambda **_: [],
            "client_order_ids_emulated": lambda **_: [], "orders_total_count": lambda: len(ids(None)),
            "orders_closed_count": lambda: len(ids(True)), "client_order_ids": lambda **f: ids(None, **f),
            "client_order_ids_closed": lambda **f: ids(True, **f),
            "order": lambda identity: next(order for order in orders() if id(order) == identity)}


def native_cache_mock(**kwargs: Any) -> mock.Mock:
    """A mock native cache whose order indexes follow whatever its `orders` is set to give."""
    cache = mock.Mock(**kwargs)
    cache.configure_mock(**order_indexes(lambda **filters: cache.orders(**filters)))
    return cache
