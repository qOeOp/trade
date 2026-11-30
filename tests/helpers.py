"""Helpers shared by test modules."""

from __future__ import annotations

import csv
import math
import shutil
import tempfile
import unittest
from collections.abc import Callable, Iterable, Mapping
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from shared.errors import Refusal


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


class PaperStart:
    """engine.paper_session.Session of a new Paper run, for a test without the native cache: nothing saved or
    restored, each start runs at once, and nothing is refused, held or cut. `fields` set any attribute."""

    def __init__(self, **fields: Any) -> None:
        self.saved: dict | None = None
        self.ready = self.supported = self.holding = self.held = False
        self.refused: str | None = None
        self.fallen: str | None = None
        self.handing: tuple | None = None
        self.since: dict | None = None
        self.restore_deadline = math.inf
        self.working: set[str] = set()
        self.cache: Any = None
        self.expected_starts = 0
        self.backend = SimpleNamespace(health=lambda: None, config=None, accounts=dict, open_contracts=set)
        self.__dict__.update(fields)

    def callback(self) -> Any:
        return nullcontext()

    def start(self, callback: Callable[[], Any]) -> None:
        callback()

    def submitted(self, order: Any) -> None:
        return None

    def command(self, kind: str) -> None:
        return None

    def metrics_after(self) -> None:
        return None

    def due(self, cache: Any, now: int) -> None:
        return None

    def restore_source(self, source: Any, instrument_id: str) -> None:
        pass

    def restore_recorder(self, recorder: Any) -> None:
        pass

    def try_cut(self, cache: Any) -> None:
        pass

    def before_stop(self, cache: Any) -> None:
        pass


def paper_start(test: unittest.TestCase, **fields: Any) -> PaperStart:
    """A PaperStart as engine.paper's run session for the rest of `test`."""
    from engine import paper

    session = PaperStart(**fields)
    patcher = mock.patch.object(paper, "SESSION", session)
    patcher.start()
    test.addCleanup(patcher.stop)
    return session
