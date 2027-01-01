"""The recovery check (`engine.run --recovery-check`, #5268): whether a source's Paper recovery reproduces its
decisions.

The replay runs twice on the same inputs, its chunks split at the same cut (`Cuts.mark`). In the second run, at the
cut, every started instance is saved (on_save), its Python state is replaced by that of a new instance of the entry
class executed again in a fresh module, as a new process builds it (class attributes and module globals reset), and it
is warmed again at the cut (engine.history, the replay's own warm-up): its history, then on_load of what it saved; once
every instance has loaded, their on_start in turn (Paper's order: engine.paper_source, engine.paper_session). The
native cache, positions, orders and account stay as they were, as Paper restores them. The cut is at the first UTC
day end after the first instance has started, after every event stamped at or before it. Every order the instances
submit, without its IDs, must be the same in both runs, or the check refuses (RECOVERY_DIVERGES).

A source that declares the protocol is refused too (RECOVERY_UNSUPPORTED) for what makes Paper refuse every later
checkpoint of its run (engine.paper_session.Session.cut), if it did it in the second run (Watch). Paper holds the run of
any other source after an interruption instead of resuming it, so nothing is asked of that one."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
import functools
import json
from pathlib import Path
import sys
from typing import Any, cast

from nautilus_trader.model import InstrumentId, StrategyId
from nautilus_trader.trading import Strategy

from engine import flow, history, index_klines, order_rules, strategy as strategy_runtime, warmup
from engine.config import MINUTE_NS, Refusal, instrument_id, utc_text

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


def declares_recovery(strategy_class: type) -> bool:
    """Whether the loaded entry class declares Paper recovery: PAPER_RECOVERY == 1 as Python resolves it, and on_save
    and on_load defined by a class of its MRO above Strategy. The runner's own verdict (the source has to run to tell
    it); journalled on the run's `started` line as `recovery_declared` (engine.paper), which the page and paper
    compare read."""
    source_bases = strategy_class.__mro__[:strategy_class.__mro__.index(Strategy)]
    hooks = {name for base in source_bases for name, value in vars(base).items() if callable(value)}
    return getattr(strategy_class, "PAPER_RECOVERY", None) == 1 and {"on_save", "on_load"} <= hooks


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
    watch = Watch({str(row["instrument_id"]) for row in rows} | {instrument_id(row["symbol"]) for row in rows})

    def fresh() -> type:
        """The runner's class around the entry class of the source executed again in a fresh module, as a new
        process builds it: class attributes and module globals as the source defines them (the runner finds it by
        name from then on)."""
        sys.modules.pop(f"_strategy_{loaded.content_hash}", None)
        return watch.around(runner_class(load_strategy(source, loaded.entry_class, loaded.content_hash), fresh=True))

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
    if declares_recovery(loaded.strategy_class) and (found := watch.found()):
        raise Refusal("RECOVERY_UNSUPPORTED", found)
    if not recovery.count:
        raise Refusal("RECOVERY_UNCHECKED", "no instance had started before a cut, so nothing was recovered")
    compare(uninterrupted, recovered, recovery.count)
    print(json.dumps({"recovery_check": {"orders": len(uninterrupted), "recoveries": recovery.count}}),
          file=sys.stderr, flush=True)


class Watch:
    """What the instances of a run do that Paper's checkpoint refuses from then on: any timer, and any subscription but
    the fixed ones of on_start (engine.paper_source.PaperClock, _PaperConfigured, engine.paper_session.Session.cut).
    `contracts`: the run's instrument IDs, an export's pieces and Paper's. Instances that start at one instant are judged
    once all have, as Paper is ready only then (engine.paper_session.Session.maybe_begin)."""

    FED = frozenset({flow.KIND, "Metrics", *index_klines.TYPES})

    def __init__(self, contracts: set[str]):
        self.contracts = contracts
        self.starting: list[tuple[int, set[str], set[str]]] = []  # (when, the bar types required, those it holds)
        self.timers, self.absent, self.extra, self.changes = set[str](), set[str](), set[str](), set[str]()

    def around(self, made: type) -> type:
        """The runner class `made` with its instances watched."""
        watch, source = self, cast(Any, made)
        begin, follow, leave = source._source_on_start, source.subscribe_bars, source.unsubscribe_bars
        feed, end = source.subscribe_data, source.unsubscribe_data

        class Clock(strategy_runtime.GuardedClock):
            def __getattr__(self, name):
                found = super().__getattr__(name)
                if name not in strategy_runtime.CLOCK_CALLBACK_APIS:
                    return found

                def register(*args, **kwargs):
                    watch.timers.add(name)
                    return found(*args, **kwargs)
                return register

        def now(self) -> int:
            return Strategy.clock.__get__(self, type(self)).timestamp_ns()

        def started(self) -> bool:
            """Whether every instance that started with this one has; first judges those of an earlier instant."""
            watch.judge(now(self))
            return vars(self).get("_runner_recovery_started", now(self)) < now(self)

        def on_start(self):
            begin(self)
            vars(self)["_runner_recovery_started"] = now(self)
            periods = {"1-MINUTE", *(period for period, _ in source._runner_warmup)}
            watch.starting.append((now(self), {str(warmup.bar_type(self._runner_inputs.instrument_id, period))
                                               for period in periods}, strategy_runtime.klines_of(self)["bars"]))

        def subscribe_bars(self, bar_type, *args, **kwargs):
            if started(self) or args or kwargs:
                watch.changes.add(f"subscribe_bars {bar_type}" + (" with more arguments" if args or kwargs else ""))
            return follow(self, bar_type, *args, **kwargs)

        def unsubscribe_bars(self, bar_type, *args, **kwargs):
            watch.judge(now(self))
            watch.changes.add(f"unsubscribe_bars {bar_type}")
            return leave(self, bar_type, *args, **kwargs)

        def subscribe_data(self, data_type, *args, **kwargs):
            if data_type.type_name in watch.FED:
                vars(self).setdefault("_runner_recovery_fed", set()).add(str(data_type))
                if started(self):
                    watch.changes.add(f"subscribe_data {data_type}")
            return feed(self, data_type, *args, **kwargs)

        def unsubscribe_data(self, data_type, *args, **kwargs):
            if data_type.type_name == flow.KIND or str(data_type) in vars(self).get("_runner_recovery_fed", ()):
                watch.changes.add(f"unsubscribe_data {data_type}")
            return end(self, data_type, *args, **kwargs)

        source.clock = property(lambda self: Clock(Strategy.clock.__get__(self, type(self)), self))
        source._source_on_start = on_start
        source.subscribe_bars, source.unsubscribe_bars = subscribe_bars, unsubscribe_bars
        source.subscribe_data, source.unsubscribe_data = subscribe_data, unsubscribe_data
        return made

    def judge(self, before: int | None = None) -> None:
        """The subscriptions of the instances that started before `before` (without it, of all) against those a
        checkpoint requires and allows."""
        for _, own, bars in (item for item in self.starting if before is None or item[0] < before):
            self.absent |= own - bars
            self.extra |= {bar for bar in bars - own if bar.endswith("-1-MINUTE-LAST-EXTERNAL")
                           or bar.rsplit("-", 4)[0] not in self.contracts}
        self.starting = [item for item in self.starting if before is not None and item[0] >= before]

    def found(self) -> str | None:
        """Why Paper could never resume a run of the source, and what to change, or None."""
        self.judge()
        said = [text.format(", ".join(sorted(what)[:3])) for what, text in (
            (self.timers, "it sets a timer on its clock ({}), which no checkpoint can hold: end a wait or an entry's "
                          "lifetime in on_bar instead, on the first one-minute bar whose ts_event reaches its deadline"),
            (self.absent, "its on_start leaves out {}: subscribe each instance there to its contract's one-minute bars and "
                          "to the klines of every period WARMUP declares, one read only as history too, or take that "
                          "period out of WARMUP"),
            (self.extra, "its on_start subscribes to {}: of other contracts subscribe only to klines longer than a minute "
                         "of a period WARMUP declares, and only of the run's contracts"),
            (self.changes, "it changes its subscriptions ({}): make each once, in on_start, with the bar type or data type "
                           "alone, and end none; ignore in on_bar what is not needed")) if what]
        return "Paper could never resume a run of this source: " + "; ".join(said) if said else None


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
        (engine.history.Warming._warming_request), handed over at once. One the export does not hold whole is
        RECOVERY_UNCHECKED: the market's gap, not the source's."""
        from nautilus_trader.persistence import ParquetDataCatalog
        state = instance._warming_state()
        planned = [request for request in history.requests(at, declared) if request[0] == "history"]
        state["requested"] = True
        state["pending"].update((role, period) for role, period, _, _ in planned)
        catalog = ParquetDataCatalog(self.catalogs[str(contract)])
        for _, period, first, last in planned:
            bars = catalog.query_bars([str(warmup.bar_type(contract, period))], start=first, end=last)
            count = dict(declared)[period]
            if not warmup.adjacent(sorted(bar.ts_event for bar in bars), at, period, count):
                raise Refusal("RECOVERY_UNCHECKED", f"the market holds {len(bars)} of the {count} {period} klines of {contract} "
                                                    f"that close from {utc_text(first)} to {utc_text(last)}, which its "
                                                    "WARMUP declares, so its recovery cannot be judged there")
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
                                       f"where the uninterrupted replay made {len(uninterrupted)}. Possible causes: "
                                       "on_save and on_load do not carry all its state; its instances act on state they "
                                       "share on the bar that writes it, which can differ between any two replays. The "
                                       f"orders differ from order {first + 1}: uninterrupted {uninterrupted[first:first + 1]} / recovered "
                                       f"{recovered[first:first + 1]}"[:2500])
