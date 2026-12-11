"""Where a Paper or Live warm-up (engine.warmup_venue) spent its time, in the runner log (#4186): a sealed run that was
refused WARMUP_TIMEOUT should show why without a reproduction.

Each instance's state stamps the host time it reached each phase (PHASES). The runner log then gets one
plain-language `Warm-up phases` line when every instance's warm-up is over and one when the first instance times out
(summary, described by `text`): per phase, how many contracts reached it and the min / median / p90 / max of when
(seconds after T); how many are in each phase now (`now`, WHERE); and the lag of a one-second timer on the node's
clock while the warm-up ran (how busy its event loop was). A second `Warm-up event-loop lag` line gives that lag for
the LAG_AFTER_NS after it. Runner evidence only: nothing here reaches the ledger.
"""
from __future__ import annotations

import collections
import statistics
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta

PHASES = ("prime_read", "prime_requested", "prime_answered", "read_at_t", "requested", "complete")
# How the log names each phase.
NAMES = {"prime_read": "prime read", "prime_requested": "prime requested", "prime_answered": "prime answered",
         "read_at_t": "read at T", "requested": "requested from the engine", "complete": "complete"}
TICK = timedelta(seconds=1)
LAG_AFTER_NS = 60 * 1_000_000_000
LAGS: dict[str, list[int]] = {"warm-up": [], "after": []}
REPORTED: set[str] = set()
SETTLED: list[int] = []  # the host time every warm-up was over


def clear() -> None:
    for lags in LAGS.values():
        lags.clear()
    REPORTED.clear()
    SETTLED.clear()


def mark(state: dict, phase: str) -> None:
    """Stamp the first time `state` reached `phase`; a pool thread may call it."""
    state.setdefault("phases", {}).setdefault(phase, time.time_ns())


def where(state: Mapping) -> str:
    """The phase an instance's warm-up is in now."""
    if state["done"]:
        return "complete" if "complete" in state.get("phases", {}) else "refused"
    if state["requested"]:
        return "waiting for answers"
    if state["thread"] is not None:
        return "reading at T"
    if state["priming"] is not None and not state["priming"].done():
        return "reading the prime"
    return "waiting for T"


def _quantiles(values: list[float]) -> list[float] | None:
    """[min, median, p90, max], rounded to milliseconds; None without values."""
    if not values:
        return None
    ordered = sorted(values)
    return [round(value, 3) for value in (ordered[0], statistics.median(ordered),
                                          ordered[min(len(ordered) - 1, int(0.9 * len(ordered)))], ordered[-1])]


def summary(states: Mapping[str, Mapping]) -> dict:
    found: dict = {"contracts": len(states), "at": min(state["at"] for state in states.values()), "phases": {}}
    for phase in PHASES:
        seconds = [(state["phases"][phase] - state["at"]) / 1e9 for state in states.values()
                   if phase in state.get("phases", {})]
        found["phases"][phase] = {"contracts": len(seconds), "seconds_after_t": _quantiles(seconds)}
    found["now"] = dict(collections.Counter(where(state) for state in states.values()))
    found["timer_lag_ms"] = _lag("warm-up")
    return found


def _lag(part: str) -> dict:
    return {"ticks": len(LAGS[part]), "quantiles": _quantiles([lag / 1e6 for lag in LAGS[part]])}


def _spread(quantiles: list[float], unit: str) -> str:
    return ", ".join(f"{label} {value:g} {unit}" for label, value in zip(("min", "median", "p90", "max"), quantiles, strict=True))


def _timer(lag: dict) -> str:
    if not lag["quantiles"]:
        return "the event-loop timer did not tick"
    return f"the event-loop timer ran late by {_spread(lag['quantiles'], 'ms')} over {lag['ticks']} one-second ticks"


def utc(ns: int) -> str:
    return datetime.fromtimestamp(ns // 1_000_000_000, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def text(found: Mapping, reason: str) -> str:
    """The summary as one plain sentence."""
    why = "every contract's warm-up is over" if reason == "settled" else "the first contract timed out"
    now = ", ".join(f"{count} {phase}" for phase, count in sorted(found["now"].items()))
    reached = [f"{NAMES[phase]} by {item['contracts']} ({_spread(item['seconds_after_t'], 's')})"
               for phase, item in found["phases"].items() if item["contracts"]]
    missed = [NAMES[phase] for phase, item in found["phases"].items() if not item["contracts"]]
    return (f"Warm-up phases ({reason}: {why}) for {found['contracts']} contracts, T = {utc(found['at'])}; now {now}. "
            f"Seconds after T (negative is before T): {'; '.join(reached) or 'no phase reached'}"
            f"{'; no contract reached ' + ', '.join(missed) if missed else ''}. While warming up, "
            f"{_timer(found['timer_lag_ms'])}.")


def report(states: Mapping[str, Mapping], reason: str) -> None:
    """Print the summary once per `reason` (`settled`: every warm-up is over; `timeout`: the first WARMUP_TIMEOUT)."""
    if reason in REPORTED or not states:
        return
    REPORTED.add(reason)
    if reason == "settled":
        SETTLED.append(time.time_ns())
    print(text(summary(states), reason), flush=True)


def settled(states: Mapping[str, Mapping]) -> None:
    """Report `settled` once every Paper or Live instance's warm-up is over (a replay's reads nothing: no report)."""
    if states and all(state["done"] and state["fetch"] is not None for state in states.values()):
        report(states, "settled")


def watch(clock, settled: Callable[[], bool]) -> None:
    """Measure the node's event loop: a one-second timer's lag behind its due time, while the warm-up runs and for
    LAG_AFTER_NS after `settled()`, then print the latter and stop."""

    def tick(event) -> None:
        now = time.time_ns()
        if not SETTLED or not settled():
            LAGS["warm-up"].append(now - event.ts_event)
        elif now < SETTLED[0] + LAG_AFTER_NS:
            LAGS["after"].append(now - event.ts_event)
        else:
            clock.cancel_timer("runner-warmup-lag")
            print(f"Warm-up event-loop lag in the minute after the warm-up: {_timer(_lag('after'))}.", flush=True)

    clock.set_timer("runner-warmup-lag", TICK, callback=tick)
