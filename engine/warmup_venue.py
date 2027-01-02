"""Paper's and Live's side of the runner's warm-up (engine.history, steps 0, 1 and 4): from T - PRIME_LEAD_NS prime
the native cache and subscribe the first live minute's check, at T + SETTLE_NS read Binance on POOL until
T + _warming_limit, request each contract's histories in its turn (Turns), and log where the warm-up spent its time
(engine.warmup_log).

A replay reads none of it, so it stays outside the replay image's import closure (engine.config.RUNTIME_SOURCE_PATHS):
a fix here leaves research's runtime identity alone. Paper's and Live's runner classes put Warming where a replay's put
engine.history.Warming, and their nodes add WarmupActor.
"""
from __future__ import annotations

import collections
import concurrent.futures
import contextlib
import functools
import queue
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

from nautilus_trader.model import BarType, InstrumentId
from nautilus_trader.persistence import ParquetDataCatalog
from nautilus_trader.trading import Strategy

from engine import boundary, history, warmup, warmup_log
from engine.config import MINUTE_NS, Refusal
from engine.history import SECOND_NS, requests, utc

SETTLE_NS = 15 * SECOND_NS
DEADLINE_NS = 45 * SECOND_NS  # what is subscribed only once warmed must be in place by T + 1 min; else LIMIT_NS
LIMIT_NS = 55 * SECOND_NS  # the rest of the minute is for the sources' starts (_warming_limit)
START_MARGIN_NS = 30 * SECOND_NS  # a Paper or Live T leaves the node this long to start
RETRY_NS = 2 * SECOND_NS
WAIT = timedelta(milliseconds=200)
# Paper and Live subscribe the first live minute's check this long after T when the cache was not primed (prime):
# Binance pushed the minute that closed at T by then in every trial (0.1 to 1.3 s, 2026-12-03), so the subscription
# sees the same bars as one made later.
FOLLOW_NS = 3 * SECOND_NS
# Paper and Live prime the cache this long before T (prime), once the minute that closed at T - 1 min has settled.
PRIME_LEAD_NS = MINUTE_NS - SETTLE_NS
# Paper and Live ask again at these times from T for streams whose connection failed (ask_again), each as another price of
# rc7's. Only the first two ask for minutes: a connection takes a minute to ask for its 200 streams, and a contract whose
# first live minute is not the one closing at T + 1 min ends the warm-up (WarmupActor.on_bar). The second is as late as that
# allows: a node may start 30 s before T (START_MARGIN_NS), and its contracts are followed some seconds later.
AGAIN = ((-35 * SECOND_NS, "MID"), (-5 * SECOND_NS, "BID"), (10 * SECOND_NS, "ASK"), (30 * SECOND_NS, "MARK"))
# rc7 asks for a connection's streams this far apart, for at most so many a connection, and hands on nothing of the connection
# meanwhile: what came during its queue comes at its end, which takes no more than SETTLING_NS to be worked off (#7018).
PACE_NS, CONNECTION = 300_000_000, 200
SETTLING_NS = 2 * SECOND_NS
STREAMS = 4_000  # rc7's market streams a process: 20 connections of 200; it only logs one above them
# The process's Binance REST reads run on these few threads, never one per contract: a runner's --pids-limit would
# cap its contracts (#4143: 518 contracts could not start a thread each); engine.rest_pace paces what they send.
WORKERS = 8


class Pool:
    """(POOL) A few daemon threads running submitted reads, each answered by a concurrent.futures.Future: unlike a
    ThreadPoolExecutor's, they never hold the process's exit for the reads still queued or running."""

    def __init__(self, workers: int) -> None:
        self.workers = workers
        self.jobs: queue.SimpleQueue[tuple[concurrent.futures.Future, Callable, tuple]] = queue.SimpleQueue()
        self.threads: list[threading.Thread] = []
        self.lock = threading.Lock()

    def submit(self, fn: Callable, *args) -> concurrent.futures.Future:
        found: concurrent.futures.Future = concurrent.futures.Future()
        self.jobs.put((found, fn, args))
        with self.lock:
            if len(self.threads) < self.workers:
                thread = threading.Thread(target=self.work, name=f"binance-rest-{len(self.threads)}", daemon=True)
                self.threads.append(thread)
                thread.start()
        return found

    def work(self) -> None:
        while True:
            found, fn, args = self.jobs.get()
            if not found.set_running_or_notify_cancel():
                continue
            try:
                found.set_result(fn(*args))
            except BaseException as exc:  # handed to whoever waits on the future
                found.set_exception(exc)


POOL = Pool(WORKERS)
# The warm-ups set up in this process, so a forget queued on POOL (_warming_over) leaves a later warm-up's reads alone.
SETUPS = [0]
SETUPS_LOCK = threading.Lock()
# What Paper and Live read from Binance for their warm-ups (engine.warmup_read) registers here how it drops those
# reads once every instance's warm-up is over: forget(setups), unless a warm-up was set up since.
FORGET: list[Callable[[int], None]] = []
history.CLEARS.append(warmup_log.clear)


def read_until(fn: Callable[[], Any], deadline_ns: int, retry_ns: int = RETRY_NS) -> Any:
    """fn()'s answer, on the caller's background thread (rc7 has no executor for it): an OSError (the network) reads
    again after retry_ns while that is still before deadline_ns (wall clock) and is raised after; any other exception
    is raised at once."""
    while True:
        try:
            return fn()
        except OSError:
            if time.time_ns() + retry_ns >= deadline_ns:
                raise
            time.sleep(retry_ns / SECOND_NS)


def start_at(now_ns: int) -> int:
    """The first whole minute at least START_MARGIN_NS after `now_ns`: a Paper or Live start's T."""
    return -(-(now_ns + START_MARGIN_NS) // MINUTE_NS) * MINUTE_NS


# (instrument ID, part) -> the files shelve wrote: (where each waits, its place in the run's Catalog).
SHELVED: dict[tuple[str, str], list[tuple[Path, Path]]] = {}
history.CLEARS.append(SHELVED.clear)


def shelve(catalog, instrument_id, part: str, bars: list, first: int, last: int) -> None:
    """Write a contract's bars of [first, last] where they wait for its turn (Turns): a Catalog of their own beside the
    run's data, one for those written before T ("early") and one for those written at T ("at-t"), so a turn never takes
    a file still being written."""
    root = Path(catalog) / "shelf" / str(instrument_id) / part
    root.mkdir(parents=True, exist_ok=True)
    ParquetDataCatalog(str(root)).write_bars(bars, start=first, end=last)
    SHELVED[(str(instrument_id), part)] = [(file, Path(catalog) / file.relative_to(root)) for file in root.rglob("*.parquet")]


class Turns:
    """The run's Catalog holds the bars of only a few contracts at a time, each while its requests are answered: rc7
    lists the whole Catalog for every request, so with all of them there a pool's requests cost its size squared
    (#6705: 0.8 ms a request with one contract, 25 ms with 515). First come, first served."""

    WIDTH = 2  # one is answered while the next one's requests wait in the engine
    STUCK_NS = 5 * SECOND_NS  # a turn unanswered this long no longer keeps the others waiting

    def __init__(self) -> None:
        self.waiting: collections.deque[tuple[Any, tuple[str, ...], int, Callable[[], None]]] = collections.deque()
        self.held: dict[str, dict] = {}  # instrument ID -> its turn: requests unanswered, when it began, files moved

    def take(self, source, parts: tuple[str, ...], requests: int, ask: Callable[[], None]) -> None:
        """Call `ask`, which makes `requests` requests of the bars on the source's shelves `parts`, in its turn."""
        self.waiting.append((source, parts, requests, ask))
        self.advance()

    def advance(self) -> None:
        while self.waiting:
            source, parts, requests, ask = self.waiting[0]
            state = source._warming_state()
            iid = str(state["instrument_id"])
            busy = [turn for turn in self.held.values() if time.monotonic_ns() - turn["began"] < self.STUCK_NS]
            if not state["done"] and iid not in self.held and len(busy) >= self.WIDTH:
                return
            self.waiting.popleft()
            if not state["done"]:  # a contract whose turn has not ended goes on with it
                turn = self.held.setdefault(iid, {"left": 0, "began": time.monotonic_ns(), "files": []})
                turn["left"] += requests
                turn["files"] += self.lay(iid, parts, turn["files"])
                ask()

    @staticmethod
    def lay(iid: str, parts: tuple[str, ...], laid: list) -> list[tuple[Path, Path]]:
        """Move the contract's files into the run's Catalog; returns those moved."""
        moved = [found for part in parts for found in SHELVED.get((iid, part), ()) if found not in laid]
        for file, place in moved:
            place.parent.mkdir(parents=True, exist_ok=True)
            file.rename(place)
        return moved

    def answered(self, instrument_id) -> None:
        """One of the contract's requests was answered: after the last, its files leave the run's Catalog."""
        turn = self.held.get(str(instrument_id))
        if turn is not None:
            turn["left"] -= 1
            if turn["left"] <= 0:
                self.leave(instrument_id)

    def leave(self, instrument_id) -> None:
        for file, place in self.held.pop(str(instrument_id), {"files": ()})["files"]:
            place.rename(file)
            with contextlib.suppress(OSError):  # another file of the bar type is still there
                place.parent.rmdir()
        self.advance()


class Warming(history.Warming):
    """engine.history.Warming with Paper's and Live's reads (`fetch`)."""

    def _warming_setup(self, strategy_id, instrument_id, *args, **kwargs) -> None:
        with SETUPS_LOCK:
            SETUPS[0] += 1
        super()._warming_setup(strategy_id, instrument_id, *args, **kwargs)
        for part in ("early", "at-t"):  # an earlier run's in this process
            SHELVED.pop((str(instrument_id), part), None)

    def _warming_clock(self):
        return boundary.RunnerClock(super()._warming_clock(), self)

    def on_start(self):
        state = self._warming_state()
        fetching = state["fetch"] and (requests(state["at"], state["declared"], state["since"]) or state["funding"]
                                       or state["follow"]
                                       or state["reads"])
        when = state["at"] + (SETTLE_NS if fetching else 0)
        clock = self._warming_clock()
        if state["fetch"] is not None:  # Paper and Live: prime, and the first live minute's check by T + FOLLOW_NS
            if clock.timestamp_ns() < state["at"] - PRIME_LEAD_NS:
                clock.set_time_alert_ns("runner-warmup-prime", state["at"] - PRIME_LEAD_NS, self._warming_prime)
            elif clock.timestamp_ns() < state["at"] + SETTLE_NS:
                self._warming_prime()
            if clock.timestamp_ns() > state["at"] + FOLLOW_NS:
                self._warming_follow()
            else:
                clock.set_time_alert_ns("runner-warmup-follow", state["at"] + FOLLOW_NS, self._warming_follow)
        if clock.timestamp_ns() > when:
            self._warming_go()
        else:
            clock.set_time_alert_ns("runner-warmup", when, self._warming_go)

    def _warming_prime(self, _event=None) -> None:
        """Prime the native cache with the contract's one-minute bars up to the minute that closed at T - 1 min and
        request the longer histories that closed long before T (engine.warmup_read._early; their answers wait for T,
        _warming_hand: #6705), both prepared on POOL (engine.warmup_read.fetch with `prime`), then subscribe the first
        live minute's check (WarmupActor.prime): rc7 subscribes a Binance connection's streams 300 ms apart, up to 200 a connection, so a pool's subscriptions take up to a
        minute (#4143: made at T + 3 s, 4 of 209 contracts missed the minute closing at T + 1 min). A contract with no
        one-minute bar to prime up to T - 1 min needs no prime and subscribes at once. Nothing refuses here: without a
        primed cache a contract that primes minutes still subscribes at T + FOLLOW_NS (_warming_follow)."""
        state = self._warming_state()
        if state["done"] or not history.ACTORS:
            return
        instrument = Strategy.cache.__get__(self, type(self)).instrument(state["instrument_id"])
        if instrument is None:
            return
        cut = state["at"] - MINUTE_NS - warmup.MILLISECOND_NS
        planned = requests(state["at"], state["declared"], state["since"])
        actor = cast("WarmupActor", history.ACTORS[0])
        now = self._warming_clock().timestamp_ns()
        if now <= state["at"] - SETTLE_NS:
            actor.hold(state["instrument_id"], state["at"], state["declared"])
            if now <= state["at"] - PRIME_LEAD_NS + 2 * SECOND_NS:
                actor.closing.append((state["instrument_id"], state["at"], state["declared"]))
        if not any(period == "1-MINUTE" and first <= cut for _, period, first, _ in planned):
            actor.follow(self, state["instrument_id"], state["at"])
            if not any(role == "history" and period != "1-MINUTE" for role, period, _, _ in planned):
                return
        precisions = (instrument.price_precision, instrument.size_precision)
        wanted = self._warming_wanted()
        state["priming"] = POOL.submit(lambda: state["fetch"](state["instrument_id"], state["at"], state["declared"],
                                                              precisions, since=state["since"], prime=True,
                                                              **wanted))
        state["priming"].add_done_callback(lambda _: warmup_log.mark(state, "prime_read"))
        actor.when_read(state["priming"], self._warming_primed, self)

    def _warming_wanted(self) -> dict:
        """Where fetch puts the klines' trades and taker buys, for a source that receives them. Not for a
        thread of POOL: rc7 aborts the process when another thread than its own touches a strategy."""
        history_too, live_too = self._runner_reads_flow
        state = self._warming_state()
        return {"flows": state["flows"]} if history_too or live_too and state["since"] else {}

    def _warming_primed(self) -> None:
        """Request what the prime wrote, in the contract's turn: the minutes for the cache (WarmupActor.prime), and
        the longer histories for the source."""
        state = self._warming_state()
        if state["done"] or state["priming"].exception() is not None or not state["priming"].result():
            return
        found, actor = state["priming"].result(), cast("WarmupActor", history.ACTORS[0])
        minutes = [(first, last) for period, first, last in found if period == "1-MINUTE"]
        early = [row for row in found if row[0] != "1-MINUTE"]
        state["early"] = {period: None for period, _, _ in early}

        def ask() -> None:
            warmup_log.mark(state, "prime_requested")
            if minutes:
                actor.prime(self, state["instrument_id"], state["at"], minutes)
            for period, first, last in early:
                Strategy.request_bars(self, warmup.bar_type(state["instrument_id"], period),  # type: ignore[arg-type]
                                      start=utc(first), end=utc(last))

        actor.turns.take(self, ("early",), len(found), ask)

    def _warming_follow(self, _event=None) -> None:
        """Subscribe the first live minute's check (WarmupActor.follow), when prime did not, once the minute that
        closed at T has passed, so that no live minute reaches the cache before the warm-up's."""
        state = self._warming_state()
        if history.ACTORS and not state["done"]:
            history.ACTORS[0].follow(self, state["instrument_id"], state["at"])

    def _warming_go(self, _event=None) -> None:
        state = self._warming_state()
        planned = requests(state["at"], state["declared"], state["since"])
        if state["fetch"] is None or not (planned or state["funding"] or state["follow"] or state["reads"]):
            return self._warming_request(planned, None)
        instrument = Strategy.cache.__get__(self, type(self)).instrument(state["instrument_id"])
        if instrument is None:
            return self._warming_stop("WARMUP_INSUFFICIENT", f"{state['instrument_id']}: the venue gave no instrument")
        precisions = (instrument.price_precision, instrument.size_precision)

        priming, wanted = state["priming"], self._warming_wanted()

        def read():
            # after the contract's prime (queued on POOL before it, so running or done): their Catalog writes would
            # overlap, and the refused write would wait RETRY_NS
            if priming is not None:
                priming.exception()
            return state["fetch"](state["instrument_id"], state["at"], state["declared"], precisions,
                                  funding=state["funding"], follow=state["follow"], since=state["since"], **wanted)

        state["read"] = read
        state["thread"] = POOL.submit(state["read"])
        state["thread"].add_done_callback(lambda _: warmup_log.mark(state, "read_at_t"))
        cast("WarmupActor", history.ACTORS[0]).when_read(state["thread"], self._warming_wait, self)
        # history.Warming cancels it by this name once the warm-up is over
        self._warming_clock().set_time_alert_ns("runner-warmup-wait", state["at"] + self._warming_limit(),
                                               self._warming_late)

    def _warming_limit(self) -> int:
        """How long after T the warm-up may take: LIMIT_NS where all that ends with the first live minute is subscribed
        apart from it (WarmupActor.hold, #6705), else DEADLINE_NS: the node started too late for that, a declared
        longer kline is left to the source (no stream free, or hold_closed), whose subscriptions then hold up the minutes
        on their connection, or the minute ends an hour, whose settlement Paper hears only once started."""
        state = self._warming_state()
        iid = str(state["instrument_id"])
        held = cast("WarmupActor", history.ACTORS[0]).holding.get(iid) if history.ACTORS else None
        apart = held is not None and all(period == "1-MINUTE" or warmup.bar_type(iid, period) in held
                                         for period, _ in state["declared"])
        return LIMIT_NS if apart and (state["at"] + MINUTE_NS) % history.HOUR_NS else DEADLINE_NS

    def _warming_complete(self) -> None:
        """Not before the subscriptions made before T are through (WarmupActor.through): the minute that closed at T waits
        behind them, and a source that had started would get it once more: an indicator registered with Nautilus counts
        it again, and Paper fills an order of on_start from it (#7018). The warm-up's limit comes first."""
        state = self._warming_state()
        if state["done"]:
            return
        if history.ACTORS:
            actor = cast("WarmupActor", history.ACTORS[0])
            if time.time_ns() < min(actor.through(), state["at"] + self._warming_limit() - RETRY_NS):
                actor.waiting.append(self)
                return
        super()._warming_complete()

    def _warming_late(self, _event=None, *, came: bool = False) -> None:
        """WARMUP_TIMEOUT at T + _warming_limit, or when the first live bar `came` before it (WarmupActor.on_bar)."""
        state = self._warming_state()
        if state["done"]:
            return
        found = state["result"]
        warmup_log.report(history.STATES, "timeout")
        when = "when the first live bar came" if came else f"{self._warming_limit() // SECOND_NS} s"
        self._warming_stop("WARMUP_TIMEOUT", f"{state['instrument_id']}: the warm-up had not completed "
                           f"{when} after {utc(state['at'])} ({warmup_log.where(state)})"
                           + (f" ({type(found).__name__}: {found})" if isinstance(found, BaseException) else ""))

    def _warming_again(self, _event=None) -> None:
        state = self._warming_state()
        if not state["done"]:
            state["thread"] = POOL.submit(state["read"])
            cast("WarmupActor", history.ACTORS[0]).when_read(state["thread"], self._warming_wait, self)

    def _warming_wait(self) -> None:
        """The warm-up's read, on POOL, has ended: a network failure (OSError) is read again RETRY_NS later, on a clock
        alert rather than on a pool thread, while that is still before the limit (read_until's rule)."""
        state = self._warming_state()
        if state["done"]:
            return None
        now, limit = self._warming_clock().timestamp_ns(), state["at"] + self._warming_limit()
        if now >= limit:
            return self._warming_late()
        failed = state["thread"].exception()
        if isinstance(failed, OSError) and now + RETRY_NS < limit:
            state["result"] = failed
            self._warming_clock().set_time_alert_ns("runner-warmup-again", now + RETRY_NS, self._warming_again)
            return None
        if isinstance(failed, Refusal):
            return self._warming_stop(failed.code, str(failed))
        if failed is not None:
            return self._warming_stop("WARMUP_TIMEOUT", f"{state['instrument_id']}: Binance's history could not be read "
                                                         f"({type(failed).__name__}: {failed})")
        answers, state["settlements"], state["following"] = state["thread"].result()
        return self._warming_request(requests(state["at"], state["declared"], state["since"]), answers)

    def _warming_request(self, planned, answers) -> None:
        """history.Warming's requests in the contract's turn, without the histories requested before T (`early`)."""
        state = self._warming_state()
        early = state.get("early", {})
        kept = [index for index, (role, period, _, _) in enumerate(planned) if role != "history" or period not in early]
        asked = sum(planned[index][0] == "history" for index in kept)

        def ask() -> None:
            for index, (role, period, _, _) in enumerate(planned):
                if index not in kept:
                    state["pending"].add((role, period))
                    state["expected"][(role, period)] = answers[index]
            super(Warming, self)._warming_request([planned[index] for index in kept],
                                                  None if answers is None else [answers[index] for index in kept])
            self._warming_hand()

        if not asked:
            return ask()
        state["requested"] = True
        return cast("WarmupActor", history.ACTORS[0]).turns.take(self, ("early", "at-t"), asked, ask)

    def _warming_hand(self) -> None:
        """Give history.Warming the early answers whose place it is: the source receives its histories in the order
        declared, each once those before it have come, as when all are requested at T."""
        state = self._warming_state()
        early = state.get("early", {})
        for period, _ in state["declared"]:
            if ("history", period) in state["pending"]:
                if early.get(period) is None:
                    return
                super().on_historical_bars(early.pop(period))

    def on_historical_bars(self, bars):
        state = self._warming_state()
        if not bars:
            return None
        early, period = state.get("early", {}), str(bars[0].bar_type).removeprefix(
            f"{state['instrument_id']}-").removesuffix("-LAST-EXTERNAL")
        if history.ACTORS:
            cast("WarmupActor", history.ACTORS[0]).turns.answered(state["instrument_id"])
        if period in early and not state["done"]:
            early[period] = list(bars)
            if None not in early.values():
                warmup_log.mark(state, "prime_answered")
        else:
            super().on_historical_bars(bars)
        return self._warming_hand()

    def _warming_stop(self, code: str, text: str) -> None:
        super()._warming_stop(code, text)
        if history.ACTORS:
            cast("WarmupActor", history.ACTORS[0]).turns.leave(self._warming_state()["instrument_id"])

    def _warming_mark(self, state: dict, phase: str) -> None:
        warmup_log.mark(state, phase)
        if phase == "complete" and history.ACTORS:
            cast("WarmupActor", history.ACTORS[0]).turns.leave(state["instrument_id"])

    def _warming_over(self, *, completed: bool) -> None:
        """Once every instance's warm-up is over, a completed one drops the pre-read, the primed minutes and the funding
        table (FORGET): only engine.warmup_read.fetch, at T, reads them. On POOL, not the node's thread: a failed
        instance's read may still hold the table's lock."""
        if completed and all(other["done"] for other in history.STATES.values()):
            for forget in FORGET:
                POOL.submit(forget, SETUPS[0])
        warmup_log.settled(history.STATES)


def ask_again(actor, iid: str, kinds, index: int) -> None:
    """Ask again for the contract's mark price and bars: rc7 asks Binance for a stream once, and when the new connection it
    needs fails, it never comes (#7040). Binance hears only of those: rc7's Binance client sends no request for a stream
    that one of its connections has or still queues. It never gets a command it had before from rc7's engine, so each time
    (`index`) asks in another way for the same stream: for a bar of another price, and for the contract with its name's
    last letters in lower case, as Binance's streams have all of it. What comes is stamped with the contract and bar type
    it is."""
    name, rest = iid.split("-", 1)
    actor.subscribe_mark_prices(InstrumentId.from_str(f"{name[:-index - 1]}{name[-index - 1:].lower()}-{rest}"))
    for kind in kinds:
        actor.subscribe_bars(BarType.from_str(str(kind).replace("-LAST-", f"-{AGAIN[index][1]}-")))


class WarmupActor(history.WarmupActor):
    """engine.history.WarmupActor that also checks that the first live minute after T is the one that closes at
    T + 1 minute."""

    def __init__(self, config=None):
        super().__init__(config)
        self.following: dict[str, tuple[int | None, Any]] = {}  # instrument ID: (T until checked, source)
        self.priming: dict[str, list[tuple]] = {}  # one-minute bar type: (first, last, source, T) of prime's requests
        self.holding: dict[str, list] = {}  # instrument ID: its longer klines subscribed before T (hold)
        self.closing: list[tuple[Any, int, Any]] = []  # (instrument ID, T, declared) whose klines closing at T wait for it (hold_closed)
        self.turns = Turns()
        self.followed: int | None = None  # when the last minutes were subscribed before T
        self.waiting: list[Warming] = []  # sources whose warm-up is over but for the subscriptions (through)
        self.at: int | None = None  # T, until every instance's warm-up is over at a live bar
        self.read: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()  # what follows each read that ended

    def on_start(self) -> None:
        if history.STATES:  # a held Paper start warms nothing: no timer that would never stop
            warmup_log.watch(self.clock, lambda: all(state["done"] for state in history.STATES.values()))
            self.clock.set_timer("runner-warmup-reads", WAIT, callback=self.follow_reads)
            at = min(state["at"] for state in history.STATES.values())
            for index, (from_t, _) in enumerate(AGAIN):
                self.clock.set_time_alert_ns(f"runner-warmup-again-{index}", at + from_t, functools.partial(self.ask_again, index))

    def when_read(self, future: concurrent.futures.Future, then: Callable[[], None], source) -> None:
        """Call `then` on the node's thread once `future`, a read on POOL of `source`'s, has ended. One timer serves every contract: a
        timer each, 515 of them every WAIT, kept a slow node from its data until the last read was in (#6705)."""
        then = boundary.receipted("warmup_read", then, source)
        future.add_done_callback(lambda _: self.read.put(then))

    def follow_reads(self, _event=None) -> None:
        with contextlib.suppress(queue.Empty):
            while True:
                self.read.get_nowait()()
        self.turns.advance()
        self.hold_closed()
        waiting, self.waiting = self.waiting, []
        for source in waiting:
            source._warming_complete()
        if all(state["done"] for state in history.STATES.values()):
            self.clock.cancel_timer("runner-warmup-reads")

    def ask_again(self, index: int, _event=None) -> None:
        """Ask again for what the run follows by now, without the minutes once they would come too late (AGAIN)."""
        for iid in self.following.keys() | self.holding.keys():
            minute = [warmup.bar_type(iid, "1-MINUTE")] if AGAIN[index][0] < 0 and iid in self.following else []
            ask_again(self, iid, [*minute, *self.holding.get(iid, ())], index)

    def prime(self, source, instrument_id, at: int, ranges) -> None:
        """Request the one-minute bars engine.warmup_read.fetch wrote for `ranges` (with `prime`), in the warm-up's
        order, so the cache holds the warm-up's minutes up to T - 1 min as a replay's does (rc7 skips a cached bar older
        than the newest one, a requested one too); once they are answered, subscribe the first live minute's check: no
        live minute is older then, and the subscriptions have until the minute closing at T + 1 min, not T + 3 s to it."""
        minute = warmup.bar_type(instrument_id, "1-MINUTE")
        for first, last in ranges:
            self.priming.setdefault(str(minute), []).append((first, last, source, at))
            self.request_bars(minute, start=utc(first), end=utc(last))

    def on_historical_bars(self, bars) -> None:
        if not bars:
            return None
        stamps = [bar.ts_event for bar in bars]
        primes = self.priming.get(str(bars[0].bar_type), [])
        if primes:
            self.turns.answered(bars[0].bar_type.instrument_id)
        for index, (first, last, source, at) in enumerate(primes):
            if first <= stamps[0] and stamps[-1] <= last:
                del primes[index]
                if not primes:
                    warmup_log.mark(source._warming_state(), "prime_answered")
                    self.follow(source, bars[0].bar_type.instrument_id, at)
                return None
        return super().on_historical_bars(bars)

    def follow(self, source, instrument_id, at: int) -> None:
        if str(instrument_id) not in self.following:
            self.following[str(instrument_id)], self.at = (at, source), at
            if (now := time.time_ns()) < at:
                self.followed = now
            self.subscribe_bars(warmup.bar_type(instrument_id, "1-MINUTE"))

    def through(self) -> int:
        """When Binance has been asked for every stream subscribed with the minutes before T, and what came meanwhile is here."""
        streams = 2 * len(self.following) + sum(map(len, self.holding.values()))  # each a minute and a mark price
        return 0 if self.followed is None else self.followed + PACE_NS * min(CONNECTION, streams) + SETTLING_NS

    def hold(self, instrument_id, at: int, declared) -> None:
        """Subscribe the contract's mark price before T, so that its first bar finds one in Paper as in Live (#6705),
        and its declared klines longer than a minute, for its source: rc7 sends a
        connection's subscriptions 300 ms apart, so those a pool's sources make once warmed take over a minute, and a
        kline closing at T + 1 min was missed (#6807). One that closes at T waits (hold_closed): its live bar would
        reach the cache before its history, which rc7 then does not cache. Any other closes no sooner than T + 1 min,
        when the warm-up is over (on_bar). A node that starts later than T - SETTLE_NS holds none: they would keep the
        minutes' subscriptions, which share their connections, past T + 1 min. Nor do they take the minutes' streams.
        They are kept for the run; a replay's cache gets every declared kline too, subscribed or not. While a
        subscription or unsubscription waits its 300 ms, rc7 hands on nothing of that connection: ending one a contract
        at the start made the first live minutes of 60 contracts 10 s late (#6705)."""
        self.holding.setdefault(str(instrument_id), [])
        self.subscribe_mark_prices(instrument_id)  # kept: Paper's recorder and Live's Observer follow it for the run
        self.hold_klines(instrument_id, [period for period, _ in declared if warmup.bucket_start(at, period) != at])

    def hold_closed(self) -> None:
        """Subscribe the declared longer klines that closed at T, once Binance has pushed those (FOLLOW_NS) and every
        contract's minutes are subscribed, which must not wait behind them. Left to the sources as they start, they held
        up the first live minutes (#6904). A node whose prime came later than T - PRIME_LEAD_NS still leaves them: its
        subscriptions may not be through by then, and more of them would keep the minute closing at T waiting until a
        source has started."""
        if not self.closing or self.clock.timestamp_ns() < self.closing[0][1] + FOLLOW_NS or not all(
                state["done"] or str(state["instrument_id"]) in self.following for state in history.STATES.values()):
            return
        for instrument_id, at, declared in self.closing:
            self.hold_klines(instrument_id, [period for period, _ in declared if warmup.bucket_start(at, period) == at])
        self.closing = []

    def hold_klines(self, instrument_id, periods) -> None:
        for period in periods:
            free = STREAMS - 2 * len(history.STATES) - sum(map(len, self.holding.values()))  # each a minute and a mark price
            if period != "1-MINUTE" and free > 0:
                self.holding[str(instrument_id)].append(kind := warmup.bar_type(instrument_id, period))
                self.subscribe_bars(kind)

    def on_bar(self, bar) -> None:
        """Refuse every instance still warming when the first live bar comes, whatever this machine's clock says: its
        source would miss the bar with nothing to show it. Then check the contract's first live minute."""
        iid = str(bar.bar_type.instrument_id)
        if self.at is not None and bar.ts_event >= self.at:
            self.at = None
            for state in [state for state in history.STATES.values() if not state["done"]]:
                _, late = self.following.get(str(state["instrument_id"]), (None, None))
                if late is not None:
                    late._warming_late(came=True)
        if bar.bar_type != warmup.bar_type(iid, "1-MINUTE"):
            return
        at, source = self.following.get(iid, (None, None))
        if at is None or bar.ts_event < at:
            return
        self.following[iid] = (None, source)
        if bar.ts_event != at + MINUTE_NS - warmup.MILLISECOND_NS:
            source._warming_failed("WARMUP_NOT_ADJACENT", f"{iid}: the first live minute after {utc(at)} closed at "
                                                         f"{utc(bar.ts_event + warmup.MILLISECOND_NS)}")
