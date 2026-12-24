"""A held replay (`engine.run --held DIR`, #5082, docs/plans/held-replay-daily-compare-20261222.zh.md): one native
engine replays a Live run's window one day at a time and stays at each day's cut, so each daily comparison replays
one new day, not the run from its warm-up.

At each cut the process forks. The child ends the run there as a replay from the start ends it (`end()`, the
sources' on_stop, the observer's last valuation, the receipts' event count) and writes its reports into
<output>/cut-<n>/, then exits; the parent writes the child's exit into cut-<n>/status.json and waits for
DIR/next-<n+1>.json: {"market_root", "market_day", "universe", "end"} of the next cut's whole-window export, or
{"stop": true}. That export must give the engine what it already holds (each piece's instrument, lifecycle and
streams, each instance's inputs: holding); else the parent writes {"rebuild": why} into
cut-<n+1>/status.json and exits, and the caller replays from the start. A run that ends in the parent (a source's
shutdown or a breach) writes its reports into <output>/ as a replay from the start does. The caller checks that each
later export gives the days already streamed unchanged; the engine compares only what it holds of them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
import copy
import json
import os
from pathlib import Path
from typing import Any
import shutil
import sys
import time

STATUS = "status.json"
POLL_SECONDS = 1.0
CHILD = False  # this process is a cut's child: engine.run's main leaves it without teardown
KEPT: list = []  # a child's engine and its pieces: never freed, since a forked Nautilus traps freeing them


class Held:
    """The cut engine.run.stream calls after each day's events, and the feed of those events."""

    def __init__(self, inputs: Path, output: Path):
        self.inputs, self.output = inputs, output
        self.number, self.child = 0, False
        self.rows: list[dict] = []
        self.window: Any = None
        self.limitations: list[str] = []
        self.holds: dict = {}
        self.writers: tuple = ()

    def begin(self, rows: list[dict], window, limitations: list[str], holds: dict, writers: tuple) -> None:
        """The first cut's inputs, what the engine holds of them, and the (exposure table, account report) a child
        writes on in its own directory."""
        self.rows, self.window, self.limitations, self.holds, self.writers = rows, window, limitations, holds, writers

    def cut_dir(self) -> Path:
        return self.output / f"cut-{self.number}"

    def feed(self, first: Iterable, following: Callable[[dict], Iterable]) -> Iterator:
        """The replay's events: the first cut's, then each later cut's once its instruction arrives."""
        yield from first
        while True:
            yield self
            yield from following(self.instruction())

    def instruction(self) -> dict:
        path = self.inputs / f"next-{self.number + 1}.json"
        while not path.is_file():
            time.sleep(POLL_SECONDS)
        found = json.loads(path.read_text(encoding="utf-8"))
        if found.get("stop"):
            leave(0)
        return found

    def advance(self, rows: list[dict], window, limitations: list[str], holds: dict,
                events: Callable[[list[dict], tuple[int, int]], Iterable]) -> Iterable:
        """The next cut's events after the last cut, from its export; it must hold what the engine holds."""
        if holds != self.holds:
            write_status(self.output / f"cut-{self.number + 1}", {"cut": self.number + 1,
                                                                   "rebuild": difference(self.holds, holds)})
            leave(0)
        begun = self.window.end_ns
        self.rows, self.window, self.limitations = rows, window, limitations
        from engine import strategy as strategy_runtime
        strategy_runtime.metrics_ends(rows)  # a contract that ends after the last cut
        return events(rows, (begun, window.end_ns))

    def __call__(self, end: int | None) -> bool:
        """At the cut after the events up to `end`: True in the child, which ends the run; the parent waits for it."""
        self.number += 1
        directory = self.cut_dir()
        directory.mkdir(parents=True)
        exposures, account = self.writers
        exposures.flush()
        account.drain(None)
        sys.stdout.flush()
        sys.stderr.flush()
        pid = os.fork()
        if pid == 0:
            global CHILD
            CHILD = self.child = True
            from engine import strategy as strategy_runtime
            strategy_runtime.FAILURE_PATH = directory / "runtime_failures.jsonl"  # the child's ending's receipts
            exposures.move(directory)
            account.path = Path(shutil.copy2(account.path, directory / account.path.name))
            return True
        _, status = os.waitpid(pid, 0)
        write_status(directory, {"cut": self.number, "end_ns": end, "exit": os.waitstatus_to_exitcode(status)})
        return False


def difference(held: dict, found: dict) -> str:
    """The first piece or instance the next cut's export gives otherwise than the engine holds it."""
    for kind in ("rows", "instances"):
        for index, (old, new) in enumerate(zip(held[kind], found[kind], strict=False)):
            if old != new:
                return f"{kind[:-1]} {index} differs: {str(old)[:300]} / {str(new)[:300]}"
        if len(held[kind]) != len(found[kind]):
            return f"{len(found[kind])} {kind}, not {len(held[kind])}"
    return "the inputs differ"


def leave(code: int) -> None:
    """End this process without Python's or Nautilus's teardown: a forked child's engine shares nothing to close,
    and the parent's is never ended."""
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


def write_status(directory: Path, value: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / (STATUS + ".tmp")
    temporary.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    temporary.replace(directory / STATUS)


def holding(rows: list[dict], inputs: list[tuple]) -> dict:
    """What a held replay's engine holds of its inputs (engine.held): each piece's instrument, lifecycle and streams,
    and each instance's inputs (a copy: an instance keeps its own); a later cut's export must give the same. The
    streamed days' values are not compared here: its caller checks that a later export gives them unchanged."""
    return {"rows": [(str(row["instrument_id"]), type(row["instrument"]).to_dict(row["instrument"]), row["episode"],
                      sorted(row["counts"])) for row in rows],
            "instances": [copy.deepcopy(vars(given)) for _, given in inputs]}


class Following:
    """A held replay's reader of its next cut: (rows, window, limitations, what they hold) of the instruction's
    export, planned as engine.run plans a replay (`plan`); `market_day` is the last one read."""

    def __init__(self, config, strategy, account: Mapping, window, plan: Callable):
        self.config, self.strategy, self.account, self.window, self.plan = config, strategy, account, window, plan
        self.market_day: str = config.market_day

    def __call__(self, instruction: dict) -> tuple:
        from engine.config import parse_window, read_universe
        from engine.load import read_market
        self.market_day = instruction["market_day"]
        found_window = parse_window(self.window.start, self.window.trade_start, instruction["end"])
        found = read_market(Path(instruction["market_root"]), list(self.config.symbols), self.market_day,
                            found_window.start_ns, found_window.end_ns)
        pool = read_universe(Path(instruction["universe"]) if instruction.get("universe") else None,
                             list(self.config.symbols))
        inputs, limitations, _, _ = self.plan(found, found_window, self.strategy, pool,
                                              self.account["execution"] == "quotes", self.config.metrics, self.config.kline_flow,
                                              self.config.index_series)
        return found, found_window, limitations, holding(found, inputs)


def run(main: Callable[[], None]) -> None:
    """engine.run's main; in a cut's child, its exit without teardown (a failure's is in its receipts)."""
    try:
        main()
    except BaseException:
        if CHILD:
            import traceback
            traceback.print_exc()
            leave(1)
        raise
    if CHILD:
        leave(0)
