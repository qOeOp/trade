"""Paper's and Live's side of the runner's warm-up (engine.history, steps 0, 1 and 4): from T - PRIME_LEAD_NS prime
the native cache and subscribe the first live minute's check, at T + SETTLE_NS read Binance on POOL until
T + DEADLINE_NS, and log where the warm-up spent its time (engine.warmup_log).

A replay reads none of it, so it stays outside the replay image's import closure (engine.config.RUNTIME_SOURCE_PATHS):
a fix here leaves research's runtime identity alone. Paper's and Live's runner classes put Warming where a replay's put
engine.history.Warming, and their nodes add WarmupActor.
"""
from __future__ import annotations

import concurrent.futures
import queue
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any, cast

from nautilus_trader.trading import Strategy

from engine import history, warmup, warmup_log
from engine.config import MINUTE_NS, Refusal
from engine.history import SECOND_NS, requests, utc

SETTLE_NS = 15 * SECOND_NS
DEADLINE_NS = 45 * SECOND_NS  # the first live minute closes 60 s after T; its subscription must be in place by then
START_MARGIN_NS = 30 * SECOND_NS  # a Paper or Live T leaves the node this long to start
RETRY_NS = 2 * SECOND_NS
WAIT = timedelta(milliseconds=200)
# Paper and Live subscribe the first live minute's check this long after T when the cache was not primed (prime):
# Binance pushed the minute that closed at T by then in every trial (0.1 to 1.3 s, 2026-12-03), so the subscription
# sees the same bars as one made later.
FOLLOW_NS = 3 * SECOND_NS
# Paper and Live prime the cache this long before T (prime), once the minute that closed at T - 1 min has settled.
PRIME_LEAD_NS = MINUTE_NS - SETTLE_NS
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


class Warming(history.Warming):
    """engine.history.Warming with Paper's and Live's reads (`fetch`)."""

    def _warming_setup(self, *args, **kwargs) -> None:
        with SETUPS_LOCK:
            SETUPS[0] += 1
        super()._warming_setup(*args, **kwargs)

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
        """Prime the native cache with the contract's one-minute bars up to the minute that closed at T - 1 min, read on
        POOL (engine.warmup_read.fetch with `prime`), then subscribe the first live minute's check (WarmupActor.prime): rc7 subscribes a
        Binance connection's streams 300 ms apart, up to 200 a connection, so a pool's subscriptions take up to a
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
        if not any(period == "1-MINUTE" and first <= cut
                   for _, period, first, _ in requests(state["at"], state["declared"], state["since"])):
            cast("WarmupActor", history.ACTORS[0]).follow(self, state["instrument_id"], state["at"])
            return
        precisions = (instrument.price_precision, instrument.size_precision)
        state["priming"] = POOL.submit(lambda: state["fetch"](state["instrument_id"], state["at"], state["declared"],
                                                              precisions, since=state["since"], prime=True))
        state["priming"].add_done_callback(lambda _: warmup_log.mark(state, "prime_read"))
        self._warming_clock().set_timer("runner-warmup-primed", WAIT, callback=self._warming_primed)

    def _warming_primed(self, _event=None) -> None:
        """Hand the prime's ranges to WarmupActor.prime once: a slow node delivers the WAIT timer's events it queued
        before the timer was cancelled (#4143 on the release host: each contract's prime requested about 70 times)."""
        state = self._warming_state()
        if state["primed"] or not state["priming"].done() and not state["done"]:
            return
        state["primed"] = True
        self._warming_clock().cancel_timer("runner-warmup-primed")
        if not state["done"] and state["priming"].exception() is None and state["priming"].result():
            warmup_log.mark(state, "prime_requested")
            cast("WarmupActor", history.ACTORS[0]).prime(self, state["instrument_id"], state["at"], state["priming"].result())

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

        priming = state["priming"]

        def read():
            # after the contract's prime (queued on POOL before it, so running or done): their Catalog writes would
            # overlap, and the refused write would wait RETRY_NS
            if priming is not None:
                priming.exception()
            history_too, live_too = self._runner_reads_flow
            wanted = {"flows": state["flows"]} if history_too or live_too and state["since"] else {}
            return state["fetch"](state["instrument_id"], state["at"], state["declared"], precisions,
                                  funding=state["funding"], follow=state["follow"], since=state["since"], **wanted)

        state["read"] = read
        state["thread"] = POOL.submit(state["read"])
        state["thread"].add_done_callback(lambda _: warmup_log.mark(state, "read_at_t"))
        self._warming_clock().set_timer("runner-warmup-wait", WAIT, callback=self._warming_wait)

    def _warming_wait(self, _event=None) -> None:
        """The warm-up's read, on POOL: a network failure (OSError) is read again RETRY_NS later, on this timer
        rather than on a pool thread, while that is still before T + DEADLINE_NS (read_until's rule)."""
        state = self._warming_state()
        if state["done"]:
            return self._warming_clock().cancel_timer("runner-warmup-wait")
        now = self._warming_clock().timestamp_ns()
        if now >= state["at"] + DEADLINE_NS:
            found = state["result"]
            warmup_log.report(history.STATES, "timeout")
            return self._warming_stop("WARMUP_TIMEOUT", f"{state['instrument_id']}: the warm-up had not completed "
                                      f"{DEADLINE_NS // SECOND_NS} s after {utc(state['at'])} ({warmup_log.where(state)})"
                                      + (f" ({type(found).__name__}: {found})" if isinstance(found, BaseException) else ""))
        if state["requested"] or not state["thread"].done():
            return None
        failed = state["thread"].exception()
        if isinstance(failed, OSError) and now + RETRY_NS < state["at"] + DEADLINE_NS:
            state["result"] = failed
            if state.get("retry_at") is None:
                state["retry_at"] = now + RETRY_NS
            elif now >= state["retry_at"]:
                state["retry_at"] = None
                state["thread"] = POOL.submit(state["read"])
            return None
        if isinstance(failed, Refusal):
            return self._warming_stop(failed.code, str(failed))
        if failed is not None:
            return self._warming_stop("WARMUP_TIMEOUT", f"{state['instrument_id']}: Binance's history could not be read "
                                                         f"({type(failed).__name__}: {failed})")
        answers, state["settlements"], state["following"] = state["thread"].result()
        return self._warming_request(requests(state["at"], state["declared"], state["since"]), answers)

    def _warming_mark(self, state: dict, phase: str) -> None:
        warmup_log.mark(state, phase)

    def _warming_over(self, *, completed: bool) -> None:
        """Once every instance's warm-up is over, a completed one drops the pre-read, the primed minutes and the funding
        table (FORGET): only engine.warmup_read.fetch, at T, reads them. On POOL, not the node's thread: a failed
        instance's read may still hold the table's lock."""
        if completed and all(other["done"] for other in history.STATES.values()):
            for forget in FORGET:
                POOL.submit(forget, SETUPS[0])
        warmup_log.settled(history.STATES)


class WarmupActor(history.WarmupActor):
    """engine.history.WarmupActor that also checks that the first live minute after T is the one that closes at
    T + 1 minute."""

    def __init__(self, config=None):
        super().__init__(config)
        self.following: dict[str, tuple[int | None, Any]] = {}  # instrument ID: (T until checked, source)
        self.priming: dict[str, list[tuple]] = {}  # one-minute bar type: (first, last, source, T) of prime's requests

    def on_start(self) -> None:
        if history.STATES:  # a held Paper start warms nothing: no timer that would never stop
            warmup_log.watch(self.clock, lambda: all(state["done"] for state in history.STATES.values()))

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
            self.following[str(instrument_id)] = (at, source)
            self.subscribe_bars(warmup.bar_type(instrument_id, "1-MINUTE"))

    def on_bar(self, bar) -> None:
        iid = str(bar.bar_type.instrument_id)
        at, source = self.following.get(iid, (None, None))
        if at is None or bar.ts_event < at:
            return
        self.following[iid] = (None, source)
        if bar.ts_event != at + MINUTE_NS - warmup.MILLISECOND_NS:
            source._warming_failed("WARMUP_NOT_ADJACENT", f"{iid}: the first live minute after {utc(at)} closed at "
                                                         f"{utc(bar.ts_event + warmup.MILLISECOND_NS)}")
