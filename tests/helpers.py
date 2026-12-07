"""Helpers shared by test modules."""

from __future__ import annotations

import csv
import math
import shutil
import tempfile
import unittest
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any
from unittest import mock

from shared.errors import Refusal

# How long a test waits, in wall-clock seconds, for a Paper or Live warm-up's read at T on POOL: its prime and its read
# write the Catalog one after the other, which took 4.3 s on a loaded workstation, past the 5 s once waited (#4153).
READ_WAIT_S = 60


def refused(call: Callable[..., Any], *args: Any,
            error: type[BaseException] | tuple[type[BaseException], ...] = Refusal, **kwargs: Any) -> Any:
    """The `error` (a Refusal by default, or one of a tuple) that `call(*args, **kwargs)` raises; its `.code` is the
    refusal code."""
    try:
        call(*args, **kwargs)
    except error as caught:
        return caught
    raise AssertionError(f"{getattr(call, '__name__', call)} raised no {error}")


def assert_refused(test: unittest.TestCase, code: str, call: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """The Refusal `call(*args, **kwargs)` raises, after `test` checks that its code is `code`."""
    caught = refused(call, *args, **kwargs)
    test.assertEqual(caught.code, code, caught.message)
    return caught


def tempdir(cleanup: Callable[..., Any], prefix: str | None = None, dir: str | None = None) -> Path:
    """A new temporary directory that `cleanup` (a test's addCleanup or a class's addClassCleanup) removes."""
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=dir))
    cleanup(shutil.rmtree, path, True)
    return path


def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    """Write `rows` as a CSV file with a header of the first row's keys, as a native report file is laid out."""
    rows = list(rows)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def new_paper_session() -> mock.MagicMock:
    """engine.paper_session.Session of a new Paper run without the native cache: nothing saved, restored, refused,
    held or cut, and each start runs at once."""
    return mock.MagicMock(saved=None, ready=False, supported=False, holding=False, held=False, refused=None,
                          fallen=None, handing=None, since=None, restore_deadline=math.inf, working=set(), **{
                              "start.side_effect": lambda callback: callback(), "command.return_value": None,
                              "submitted.return_value": None, "metrics_after.return_value": None,
                              "due.return_value": None, "backend.accounts.return_value": {}})


def paper_start(test: unittest.TestCase) -> None:
    """A new_paper_session as engine.paper's run session for the rest of `test`."""
    from engine import paper

    patcher = mock.patch.object(paper, "SESSION", new_paper_session())
    patcher.start()
    test.addCleanup(patcher.stop)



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
