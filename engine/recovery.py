"""The recovery check (`engine.run --recovery-check`, #5268): whether a source's Paper recovery reproduces its
decisions.

The replay runs twice on the same inputs, its chunks split at the same cuts (`Cuts.mark`). In the second run, at each
cut, every started instance is saved (on_save), its Python state is replaced by that of a new instance of the entry
class executed again in a fresh module, as a new process builds it (class attributes and module globals reset), and it
is warmed again at the cut (engine.history, the replay's own warm-up): its history, then on_load of what it saved; once
every instance has loaded, their on_start in turn (Paper's order: engine.paper_source, engine.paper_session). The
native cache, positions, orders and account stay as they were, as Paper restores them. The cuts, at each of the first
CLOSES bucket ends C of the source's longest declared period (a day without one) after the first instance has started: after
every event stamped C or earlier, and after half of the first group of events stamped later (some contracts have had
it, others not, as each Paper source's boundary is its own). Every order the instances submit, without its IDs, must
be the same in both runs, or the check refuses (RECOVERY_DIVERGES)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
import functools
import json
from pathlib import Path
import sys
from typing import Any

from nautilus_trader.model import InstrumentId, StrategyId

from engine import history, order_rules, strategy as strategy_runtime, warmup
from engine.config import MINUTE_NS, Refusal

CLOSES = 2
# The fields of an order's initial event that a recovery may change without changing the decision: its IDs.
IDS = frozenset({"client_order_id", "event_id", "order_list_id", "parent_order_id", "linked_order_ids",
                 "exec_spawn_id", "trader_id"})
SHOWN = 3  # the differing decisions a refusal names


def closes(loaded, starts: Iterable[int], end_ns: int) -> list[int]:
    """The first CLOSES bucket ends of the longest declared period (1-DAY without one) after the first instance's
    start and before the window's end."""
    periods = [period for period, _ in loaded.warmup if period != "1-MINUTE"] or ["1-DAY"]
    step = max(warmup.period_ns(period) for period in periods)
    first = min(starts) // step * step + step
    return [at for at in range(first, end_ns, step)][:CLOSES]


class Cuts:
    """The cuts of a recovery check's uninterrupted run, which recover nothing (engine.run.stream calls each one)."""

    count = 0

    def mark(self, loaded, events: Iterable, settled: dict[str, list], starts: Iterable[int], end_ns: int) -> Iterator:
        """The replay's events with this object after the last event stamped at or before each of `closes` and after
        half of the group stamped next; `settled` are the contracts' funding settlements (engine.run.replay)."""
        self.settled = settled
        iterator, pending, given = iter(events), closes(loaded, starts, end_ns), False
        event = next(iterator, None)
        while event is not None:
            if pending and given and event.ts_init > pending[0]:
                while pending and event.ts_init > pending[0]:
                    pending.pop(0)
                group = [event]
                event = next(iterator, None)
                while event is not None and event.ts_init == group[0].ts_init:
                    group.append(event)
                    event = next(iterator, None)
                half = len(group) // 2
                yield self
                yield from group[:half]
                if half:
                    yield self
                yield from group[half:]
                continue
            yield event
            given = True
            event = next(iterator, None)

    def __call__(self, end: int, whole: bool) -> None:
        """A cut after the events up to `end`, the group stamped `end` given whole or not."""


def cuts(checking: bool) -> Cuts | None:
    """A recovery check's uninterrupted run is cut where its recovered one is (engine.run.main)."""
    return Cuts() if checking else None


def decisions(orders: Iterable) -> list[str]:
    """Each order's initial event without its IDs, as JSON text, in the order they were submitted."""
    found = []
    for order in orders:
        event = order.events()[0].to_dict()
        found.append(json.dumps({key: value for key, value in event.items() if key not in IDS}, sort_keys=True,
                                default=str))
    return sorted(found, key=lambda text: (json.loads(text).get("ts_init", 0), text))


def check(config, rows: list[dict], window, loaded, pool: dict, account, finished, replay: Callable,
          runner_class: Callable) -> None:
    """The replay `finished`, run with the cuts, against the same replay recovered at each cut (engine.run.main hands
    over its runner configuration, its replay and its runner class)."""
    import tempfile
    from engine.load import load_strategy
    source: Path = config.strategy_file

    def fresh() -> type:
        """The runner's class around the entry class of the source executed again in a fresh module, as a new
        process builds it: class attributes and module globals as the source defines them (the runner finds it by
        name from then on)."""
        sys.modules.pop(f"_strategy_{loaded.content_hash}", None)
        return runner_class(load_strategy(source, loaded.entry_class, loaded.content_hash), fresh=True)

    uninterrupted = decisions(finished.cache.orders())
    finished.engine.dispose()
    fresh()  # the recovered run's instances are built on a fresh module too
    recovery = Recovery(fresh, {str(row["instrument_id"]): str(row["catalog_path"]) for row in rows}, loaded.funding)
    with tempfile.TemporaryDirectory(prefix="recovery-check-") as scratch:
        again, _, _ = replay(rows, window, loaded, pool, Path(scratch), account, metrics=config.metrics,
                         cuts=recovery)
        recovered = decisions(again.cache.orders())
        again.engine.dispose()
    compare(uninterrupted, recovered, recovery.count)
    print(json.dumps({"recovery_check": {"orders": len(uninterrupted), "recoveries": recovery.count}}),
          file=sys.stderr, flush=True)


class Recovery(Cuts):
    """The cuts of the recovered run: `fresh()` builds the runner class around the entry class executed again in a
    fresh module; `catalogs` are the contracts' export Catalogs."""

    def __init__(self, fresh: Callable[[], type], catalogs: dict[str, str], funding: int):
        self.fresh, self.catalogs, self.funding = fresh, catalogs, funding

    def __call__(self, end: int, whole: bool) -> None:
        """T is the last minute whose events every contract has had."""
        at = (end + warmup.MILLISECOND_NS) // MINUTE_NS * MINUTE_NS - (0 if whole else MINUTE_NS)
        started = [(instance._runner_inputs, instance) for instance in list[Any](strategy_runtime.STRATEGIES.values())
                   if history.STATES[str(instance._runner_inputs.strategy_id)]["done"]
                   and str(instance._runner_inputs.strategy_id) not in order_rules.WARMING]
        saved = [instance.save() for _, instance in started]
        runner, loaded = self.fresh(), list[Any]()
        instance: Any
        for (inputs, instance), state in zip(started, saved, strict=True):
            built = runner(inputs)  # registers itself, as a new process's instance does
            instance.__class__ = type(built)
            fresh = dict(vars(built))
            vars(instance).clear()
            vars(instance).update(fresh)
            strategy_runtime.STRATEGIES[inputs.instrument_id] = instance
            contract = InstrumentId.from_str(inputs.instrument_id)
            instance._warming_setup(StrategyId(str(inputs.strategy_id)), contract, at, vars(runner)["_runner_warmup"],
                                    self.funding, settlements=warmup.funding_history(
                                        self.settled.get(inputs.instrument_id, []), at, self.funding))
            # Its own warm-up, then on_load (engine.paper_source.PaperSource._warming_begin).
            instance.__dict__["_warming_begin"] = functools.partial(self._load, instance, state, loaded)
            self._history(instance, contract, at, vars(runner)["_runner_warmup"])
        if len(loaded) != len(started):
            raise Refusal("RECOVERY_DIVERGES", f"{len(started) - len(loaded)} of {len(started)} instances did not warm "
                                               "again in a simulated Paper recovery")
        for instance in loaded:  # every on_start once all have loaded (engine.paper_session.Session.maybe_begin)
            history.Warming._warming_begin(instance)
        self.count += 1

    @staticmethod
    def _load(instance, state: dict, loaded: list) -> None:
        del instance.__dict__["_warming_begin"]
        instance.load(state)
        loaded.append(instance)

    def _history(self, instance, contract, at: int, declared) -> None:
        """The instance's declared history at `at` from its export, as the replay's warm-up requests it
        (engine.history.Warming._warming_request), handed over at once."""
        from nautilus_trader.persistence import ParquetDataCatalog
        state = instance._warming_state()
        planned = [request for request in history.requests(at, declared) if request[0] == "history"]
        state["requested"] = True
        state["pending"].update((role, period) for role, period, _, _ in planned)
        catalog = ParquetDataCatalog(self.catalogs[str(contract)])
        for _, period, first, last in planned:
            bars = catalog.query_bars([str(warmup.bar_type(contract, period))], start=first, end=last)
            instance.on_historical_bars(sorted(bars, key=lambda bar: bar.ts_event))
        if not state["pending"]:
            instance._warming_complete()


def compare(uninterrupted: list[str], recovered: list[str], cuts: int) -> None:
    """RECOVERY_DIVERGES unless both runs made the same decisions."""
    if uninterrupted == recovered:
        return
    first = next((index for index, (one, other) in enumerate(zip(uninterrupted, recovered)) if one != other),
                 min(len(uninterrupted), len(recovered)))
    shown = "; ".join(f"uninterrupted {one} / recovered {other}" for one, other in
                      zip(uninterrupted[first:first + SHOWN] + [None] * SHOWN,
                          recovered[first:first + SHOWN] + [None] * SHOWN) if one or other)
    raise Refusal("RECOVERY_DIVERGES", f"after {cuts} simulated Paper recoveries the source made "
                                       f"{len(recovered)} orders where the uninterrupted replay made "
                                       f"{len(uninterrupted)}, differing from order {first + 1}: {shown[:2000]}")
