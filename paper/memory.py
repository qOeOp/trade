"""Paper's memory sizes and what the host has for them (docs/plans/paper-admission-by-memory.zh.md,
docs/plans/derived-host-limits-20261208.zh.md): the manual cap, the host's memory, what a
Live daily comparison takes, and why a run does not fit. paper.runs reads Docker and admits."""

from __future__ import annotations

import os
import re

from runtime import container
from shared.refusals import refuse


EGRESS_MEMORY = "64m"
BUDGET_ENV = "TRADE_PAPER_MEMORY"
BUDGET_DEFAULT = "3584m"  # where the host cannot be read (a macOS shell, whose Docker runs in a VM)
# A Live daily comparison (live/daily.py) runs while a Live run runs: a child container of the control's image, which
# replays the run in a stage container, both from each trading start's warm-up (#5082). The child counts at the limit
# the Live control gives it, runtime.container.compare_child_mib of the days since the earliest warm-up it replays,
# which the runner's trade.live.since label carries until COMPARE_CARRY_DAYS after its trade.live.created (later only
# the runner's own starts count; live/host.py); a runner without readable labels counts LIVE_UNKNOWN_DAYS
# (docs/plans/derived-host-limits-20261208.zh.md). The stage as runtime.container.stage_peak measured, times SAFETY,
# for as many contracts as the Live runner's limit holds by runtime.container.runner_mib's model.
LIVE_UNKNOWN_DAYS = 365
SAFETY = 1.5
DAY_NS = 86_400 * 10**9


def mib(size: str) -> int:
    """A Docker size such as 512m or 3g, in MiB."""
    if not re.fullmatch(r"[1-9][0-9]{0,5}[mg]", size):
        raise refuse("USAGE_ERROR", f"{size!r} is not a size such as 512m or 3g")
    return int(size[:-1]) * (1024 if size[-1] == "g" else 1)


def budget() -> int | None:
    """The deployment's manual cap on this ledger's paper reservations in MiB (TRADE_PAPER_MEMORY), or None."""
    value = os.environ.get(BUDGET_ENV)
    return mib(value) if value else None


def live_age(since: str | None, created: str | None, now_ns: int) -> int | None:
    """The days a Live runner's daily comparison replays, from its trade.live.since and trade.live.created labels
    (live/host.py); None when they cannot be read."""
    if since is None or created is None or not since.isdigit() or not created.isdigit():
        return None
    start = int(since) if now_ns - int(created) < container.COMPARE_CARRY_DAYS * DAY_NS else int(created)
    return max(0, now_ns - start) // DAY_NS + 1


def live_reserve(live_runners: list[tuple[int, dict]], now_ns: int) -> tuple[int, bool]:
    """(what a Live daily comparison takes in MiB while any of these Live runners (limit, Docker labels) runs: its
    child for the longest replay and its stage; whether a runner's labels could not be read, counting
    LIVE_UNKNOWN_DAYS)."""
    if not live_runners:
        return 0, False
    largest = max(limit for limit, _ in live_runners)
    contracts = max(0, largest - container.RUNNER_BASE_MIB) // container.RUNNER_PER_CONTRACT_MIB
    ages = [live_age(labels.get("trade.live.since"), labels.get("trade.live.created"), now_ns)
            for _, labels in live_runners]
    days = max(LIVE_UNKNOWN_DAYS if age is None else age for age in ages)
    # A runner's labels do not say which kline periods its source declares: the stage is counted without them.
    stage = container.stage_peak(contracts, 0) // 2**20
    need = container.compare_child_mib(days) + int(SAFETY * stage)
    return -(-need // container.RUNNER_STEP_MIB) * container.RUNNER_STEP_MIB, None in ages


def shortfall(need: int, state: dict) -> str | None:
    """Why a run that reserves `need` MiB does not fit the memory `state` (paper.runs.memory_state), and what frees room; None
    when it fits."""
    if need <= state["free"]:
        return None
    host, cap = state["host_available"], state["budget"]
    left = None if host is None else host - state["headroom"] - state["live"] - state["growth"]
    if left is not None and (cap is None or left < cap - state["reserved"]):
        live = f", a Live daily comparison {state['live']} MiB" if state["live"] else ""
        if state.get("live_age_unknown"):
            live += f" (a Live runner without a readable start counts {LIVE_UNKNOWN_DAYS} days old)"
        why = (f"the host has {host} of {state['host_total']} MiB available; a release handoff keeps "
               f"{state['headroom']} MiB{live} and running Paper and Live containers may still grow "
               f"{state['growth']} MiB, which leaves {max(left, 0)} MiB")
    else:
        why = f"running and paused runs reserve {state['reserved']} of the {cap} MiB paper budget"
    if need <= state["room"]:
        then = "stop a run first"
    else:
        fix = ["name fewer contracts"] if state["smallest"] < need and state["smallest"] <= state["room"] else []
        # A run this size needs every limit it exceeds raised, not just one.
        fix.append(" and ".join([f"raise {BUDGET_ENV}"] * (cap is not None and need > cap)
                                + ["free host memory"] * (left is not None and need > left + state["reserved"])))
        then = "stopping runs cannot free that much: " + " or ".join(fix)
    return f"{why}; {then}"
