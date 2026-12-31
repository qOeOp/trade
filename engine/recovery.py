"""The recovery check (`engine.run --recovery-check`, #5268): whether a source's Paper recovery reproduces its
decisions.

The replay runs twice on the same inputs, its chunks split at the same cut (`Cuts.mark`). In the second run, at the
cut, every started instance is saved (on_save), its Python state is replaced by that of a new instance of the entry
class executed again in a fresh module, as a new process builds it (class attributes and module globals reset), and it
is warmed again at the cut (engine.history, the replay's own warm-up): its history, then on_load of what it saved; once
every instance has loaded, their on_start in turn (Paper's order: engine.paper_source, engine.paper_session). The
native cache, positions, orders and account stay as they were, as Paper restores them. The cut is at the first UTC
day end after the first instance has started, after every event stamped at or before it. Every order the instances
submit, without its IDs, must be the same in both runs, or the check refuses (RECOVERY_DIVERGES)."""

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

# The fields of an order's initial event that a recovery may change without changing the decision: its IDs.
IDS = frozenset({"client_order_id", "event_id", "order_list_id", "parent_order_id", "linked_order_ids",
                 "exec_spawn_id", "trader_id"})


class Cuts:
    """The cut of a recovery check's uninterrupted run, which recovers nothing (engine.run.stream calls it)."""

    count = 0

    def mark(self, events: Iterable, settled: dict[str, list], starts: Iterable[int]) -> Iterator:
        """The replay's events with this object before the first event stamped after the first UTC day end after
        the first instance's start; `settled` are the contracts' funding settlements (engine.run.replay)."""
        self.settled = settled
        close, given, cut = min(starts) // history.DAY_NS * history.DAY_NS + history.DAY_NS, False, False
        for event in events:
            if given and not cut and event.ts_init > close:
                yield self
                cut = True
            yield event
            given = True

    def __call__(self, end: int) -> None:
        """A cut after the events up to `end`."""


def cuts(checking: bool) -> Cuts | None:
    """A recovery check's uninterrupted run is cut where its recovered one is (engine.run.main)."""
    return Cuts() if checking else None


def decisions(orders: Iterable) -> list[str]:
    """Each order's initial event without its IDs, as JSON text, ordered by ts_init then text."""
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
    receipts = strategy_runtime.FAILURE_PATH
    with tempfile.TemporaryDirectory(prefix="recovery-check-") as scratch:
        try:
            again, _, _ = replay(rows, window, loaded, pool, Path(scratch), account, tracks=config.tracks,
                                 cuts=recovery)
        finally:  # the run's failures, this check's refusal included, stay the run's receipts
            strategy_runtime.FAILURE_PATH = receipts
        recovered = decisions(again.cache.orders())
        again.engine.dispose()
    if not recovery.count:
        raise Refusal("RECOVERY_UNCHECKED", "no instance had started before a cut, so nothing was recovered")
    compare(uninterrupted, recovered, recovery.count)
    print(json.dumps({"recovery_check": {"orders": len(uninterrupted), "recoveries": recovery.count}}),
          file=sys.stderr, flush=True)


class Recovery(Cuts):
    """The cuts of the recovered run: `fresh()` builds the runner class around the entry class executed again in a
    fresh module; `catalogs` are the contracts' export Catalogs."""

    def __init__(self, fresh: Callable[[], type], catalogs: dict[str, str], funding: int):
        self.fresh, self.catalogs, self.funding = fresh, catalogs, funding

    def __call__(self, end: int) -> None:
        """T is the last minute whose events every contract has had."""
        at = (end + warmup.MILLISECOND_NS) // MINUTE_NS * MINUTE_NS
        started = [(instance._runner_inputs, instance) for instance in list[Any](strategy_runtime.STRATEGIES.values())
                   if history.STATES[str(instance._runner_inputs.strategy_id)]["done"]
                   and str(instance._runner_inputs.strategy_id) not in order_rules.WARMING]
        if not started:  # nothing to recover: the check counts no recovery (RECOVERY_UNCHECKED)
            return
        saved = [instance.save() for _, instance in started]
        ids = {str(inputs.strategy_id) for inputs, _ in started}
        runner, loaded = self.fresh(), list[Any]()
        instance: Any
        runner._runner_built_ns = at  # type: ignore[attr-defined]  # it is given the membership known then
        # The new process builds every instance on its one module in listing order, those not started yet too; they
        # keep their warm-up (the started ones warm again below).
        for instance in list[Any](strategy_runtime.STRATEGIES.values()):
            inputs, warming = instance._runner_inputs, history.STATES[str(instance._runner_inputs.strategy_id)]
            built = runner(inputs)  # registers itself, as a new process's instance does
            instance.__class__ = type(built)
            fresh = dict(vars(built))
            vars(instance).clear()
            vars(instance).update(fresh)
            strategy_runtime.STRATEGIES[inputs.instrument_id] = instance
            history.STATES[str(inputs.strategy_id)] = warming
        # An instance that has not started yet and warms at this T on its own (listed then) is not one of the recovered
        # process's: the recovered ones start together without it (engine.history.begin), and it warms afterwards.
        apart = {strategy_id: history.STATES.pop(strategy_id) for strategy_id, other in list(history.STATES.items())
                 if strategy_id not in ids and other["at"] == at and not other["begun"]}
        for (inputs, instance), state in zip(started, saved, strict=True):
            instance._warming_setup(StrategyId(str(inputs.strategy_id)), InstrumentId.from_str(inputs.instrument_id), at,
                                    vars(runner)["_runner_warmup"], self.funding, settlements=warmup.funding_history(
                                        self.settled.get(inputs.instrument_id, []), at, self.funding))
            # Once every recovered instance has warmed, each one's on_load (engine.paper_source.PaperSource._warming_begin).
            instance.__dict__["_warming_begin"] = functools.partial(self._load, instance, state, loaded)
        for inputs, instance in started:  # every one set up first, so none loads before all have their history
            self._history(instance, InstrumentId.from_str(inputs.instrument_id), at, vars(runner)["_runner_warmup"])
        history.STATES.update(apart)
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
        if not planned:  # otherwise the last history's on_historical_bars completed it, as in the replay (#5515)
            instance._warming_complete()


def compare(uninterrupted: list[str], recovered: list[str], cuts: int) -> None:
    """RECOVERY_DIVERGES unless both runs made the same decisions."""
    if uninterrupted == recovered:
        return
    first = next((index for index, (one, other) in enumerate(zip(uninterrupted, recovered, strict=False))
                  if one != other), min(len(uninterrupted), len(recovered)))
    raise Refusal("RECOVERY_DIVERGES", f"after {cuts} simulated Paper recovery the source made {len(recovered)} orders "
                                       f"where the uninterrupted replay made {len(uninterrupted)}, differing from order "
                                       f"{first + 1}: uninterrupted {uninterrupted[first:first + 1]} / recovered "
                                       f"{recovered[first:first + 1]}"[:2500])
