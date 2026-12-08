"""Paper's memory sizes and what the host has for them (docs/plans/paper-admission-by-memory.zh.md,
docs/plans/derived-host-limits-20261208.zh.md): a run's reservation by its contracts, the manual cap, the host's
memory, what a Live daily comparison takes, and why a run does not fit. paper.runs reads Docker and admits."""

from __future__ import annotations

import os
from pathlib import Path
import re

from runtime import container
from shared.refusals import refuse


# A runner's limit is its reservation: BASE + PER_CONTRACT per contract, rounded up to STEP (user's choice,
# 2026-12-03; docs/plans/paper-admission-by-memory.zh.md §6). Pools of 209 and 518 contracts level at 814 and
# 1 645 MiB on macOS once the native cache holds its 10 000 one-second marks and funding updates a contract (2.8
# hours), and one-minute bars add about 1 MiB a contract within a week; a 21-contract run peaked at 596 MiB on the
# release host (THP on). 576 MiB at 1 contract, 704 at 21, 2 240 at 209, 4 672 at 518. The egress proxy holds about
# 20 MiB.
RUNNER_BASE_MIB = 512
RUNNER_PER_CONTRACT_MIB = 8
RUNNER_STEP_MIB = 64
EGRESS_MEMORY = "64m"
BUDGET_ENV = "TRADE_PAPER_MEMORY"
BUDGET_DEFAULT = "3584m"  # where the host cannot be read (a macOS shell, whose Docker runs in a VM)
MEMINFO = Path("/proc/meminfo")
# A Live daily comparison (live/daily.py) runs while a Live run runs: a child container of the control's image, which
# replays the run in a stage container, both from the run's warm-up (#5082). The child counts at the limit the Live
# control gives it, runtime.container.compare_child_mib of the run's age, which the runner's trade.live.since label
# carries (live/host.py); a runner without a readable one counts LIVE_UNKNOWN_DAYS old, and never below
# LIVE_CHILD_MIB (docs/plans/derived-host-limits-20261208.zh.md). The stage as runtime.container.stage_peak measured,
# times SAFETY, for as many contracts as the Live runner's limit holds by runner_memory's model and a month of them
# for each month of that age, at least LIVE_COMPARE_MONTHS.
LIVE_CHILD_MIB = 2048
LIVE_UNKNOWN_DAYS = 365
LIVE_COMPARE_MONTHS = 3
SAFETY = 1.5
DAY_NS = 86_400 * 10**9


def mib(size: str) -> int:
    """A Docker size such as 512m or 3g, in MiB."""
    if not re.fullmatch(r"[1-9][0-9]{0,5}[mg]", size):
        raise refuse("USAGE_ERROR", f"{size!r} is not a size such as 512m or 3g")
    return int(size[:-1]) * (1024 if size[-1] == "g" else 1)


def runner_memory(contracts: int) -> str:
    """The runner's limit for a run of `contracts` contracts."""
    need = RUNNER_BASE_MIB + RUNNER_PER_CONTRACT_MIB * contracts
    return f"{-(-need // RUNNER_STEP_MIB) * RUNNER_STEP_MIB}m"


def budget() -> int | None:
    """The deployment's manual cap on this ledger's paper reservations in MiB (TRADE_PAPER_MEMORY), or None."""
    value = os.environ.get(BUDGET_ENV)
    return mib(value) if value else None


def host_memory() -> dict[str, int] | None:
    """The host's MemTotal and MemAvailable in MiB, as the daemon's /proc shows them (a container sees its host's), or
    None where there is none (a macOS shell, whose Docker runs in a VM: BUDGET_DEFAULT alone applies)."""
    try:
        found = {line.split(":")[0]: int(line.split()[1]) // 1024 for line in MEMINFO.read_text().splitlines()
                 if line.startswith(("MemTotal:", "MemAvailable:"))}
    except (OSError, ValueError, IndexError):
        return None
    return found if len(found) == 2 else None


def live_age(since: str | None, now_ns: int) -> int | None:
    """A Live runner's run's age in days from its trade.live.since label (live/host.py), None when unreadable."""
    if since is None or not since.isdigit():
        return None
    return max(0, now_ns - int(since)) // DAY_NS + 1


def live_reserve(live_runners: list[tuple[int, str | None]], now_ns: int) -> int:
    """What a Live daily comparison takes in MiB while any of these Live runners (limit, trade.live.since label)
    runs: its child at the oldest run's limit (unknown ages counting LIVE_UNKNOWN_DAYS) and its stage."""
    if not live_runners:
        return 0
    contracts = max(0, max(limit for limit, _ in live_runners) - RUNNER_BASE_MIB) // RUNNER_PER_CONTRACT_MIB
    ages = [live_age(since, now_ns) for _, since in live_runners]
    days = max(LIVE_UNKNOWN_DAYS if age is None else age for age in ages)
    child = container.compare_child_mib(days)
    if None in ages:
        child = max(child, LIVE_CHILD_MIB)
    months = max(LIVE_COMPARE_MONTHS, -(-days // 30) + 1)
    stage = container.stage_peak(contracts, months * contracts, 0) // 2**20
    return -(-(child + int(SAFETY * stage)) // RUNNER_STEP_MIB) * RUNNER_STEP_MIB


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
