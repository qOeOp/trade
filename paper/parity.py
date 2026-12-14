"""Gate B (docs/plans/paper-parity-gates-20261207.zh.md): a running Paper run compared with its replay after the UTC day
boundaries of its run days 1, 2, 4, 8, 16, … (due).

`paper serve` runs `paper compare --preliminary --until D + CUT_NS` (paper.compare) for each running run's latest due
boundary D after its input start, once WAIT_NS has passed it: one at a time, while
the Paper memory a new run could take is free. The result stays a working copy in the temporary directory
(`root`, `<paper_id>-<boundary ns>`, only the latest kept), read back after a restart; the listing, the IDE and the
release host's notices (deploy.notices) show a divergence. Nothing is stored and nothing stops the run.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import threading
import time

from engine.config import utc_text
from paper import compare, runs
from crosscheck import comparison, rerun
from runtime import container

DAY_NS = 86_400 * 10**9
# The bar the boundary closes reaches the source 5 s after it and its orders after that: the cut is ten minutes on, and
# the comparison starts from fifteen (its REST reads must see the cut's minutes); a failed one is tried again after
# RETRY_SECONDS.
CUT_NS = 600 * 10**9
WAIT_NS = 900 * 10**9
RETRY_SECONDS = 3600
COMPARE_SECONDS = 3600  # an uncalibrated example value: a comparison's replay is stopped after this long


def due(start: int, now: int) -> int | None:
    """The boundary a run from `start` is compared up to at `now`: of the UTC day boundaries after its input start
    (run day 1 the first), the latest WAIT_NS has passed whose run day is a power of two, or None before the first.
    Every comparison replays from the run's start, so it covers the days since the last; the owner chose this
    cadence over every day (2026-12-13, #5367): a divergence is found up to that many days later."""
    first = start // DAY_NS * DAY_NS + DAY_NS
    latest = (now - WAIT_NS) // DAY_NS * DAY_NS
    if latest < first:
        return None
    day = (latest - first) // DAY_NS + 1
    return first + ((1 << (day.bit_length() - 1)) - 1) * DAY_NS


def need_mib(run: dict, boundary: int) -> int:
    """The Paper memory (paper.runs.memory_state) a running run's comparison for `boundary` waits for: its replay
    stages' limit (paper.compare.in_run_stage_mib, with the fills the run has so far) and its own process's
    (runtime.container.compare_child_mib of the days it replays). The process runs in the controller's container, whose
    limit holds it, but takes that memory from the host, which Paper's accounting otherwise does not see (#5241)."""
    readings = run.get("readings") or {}
    start, until = readings["input_start_ns"], boundary + CUT_NS
    return (compare.in_run_stage_mib(len(run.get("symbols") or ()), start, until, int(readings.get("fills") or 0))
            + container.compare_child_mib((until - start) // DAY_NS))


# A boundary not judged (failed or waiting): its state, reason and failures in a row, beside where its comparison.json
# would be, so a restart does not forget them (latest).
KEPT = "unjudged.json"


def compare_root(key: str) -> Path:
    """Where the comparisons of the Paper database `key` (paper.runs.ledger_key) are kept: a sealed run's (paper.serve)
    beside the running runs' (root). The temporary directory outlives the controller."""
    return Path(tempfile.gettempdir()) / f"trade-paper-compare-{key}"


def root(key: str) -> Path:
    """Where the running runs' comparisons of the Paper database `key` are kept."""
    return compare_root(key) / "in-run"


def result(output: Path, boundary: int) -> dict | None:
    """A comparison's verdict from its comparison.json: agrees, diverged (crosscheck.rerun.divergence) or failed (its
    replay did not pass: nothing could be judged); None without one of this format."""
    try:
        found = json.loads((output / "comparison.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(found, dict) or found.get("format") != comparison.FORMAT:
        return None
    verdict = {"boundary_ns": boundary, "until": found.get("until"), "path": str(output / "comparison.json"),
               "summary": {key: (found.get("summary") or {}).get(key)
                           for key in ("groups", "same", "differs", "run_only", "replay_only")}}
    if (found.get("replay") or {}).get("status") != "passed":
        return verdict | {"state": "failed", "reason": "the replay did not pass"}
    reason = rerun.divergence(found)
    return verdict | {"state": "diverged" if reason else "agrees", "reason": reason}


def unjudged(output: Path, boundary: int) -> dict | None:
    """A boundary's failed or waiting state from its KEPT file (Gate.keep), or None."""
    try:
        found = json.loads((output / KEPT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(found, dict) or found.get("state") not in ("failed", "waiting") or \
            type(found.get("failures")) is not int:
        return None
    return {"state": found["state"], "boundary_ns": boundary, "failures": found["failures"],
            "reason": found.get("reason") if isinstance(found.get("reason"), str) else None}


def latest(kept: Path, paper_id: int) -> dict | None:
    """The run's latest boundary kept under `kept` (root): failed or waiting when it was left so (a later try's
    comparison.json cannot outweigh its failure), else its result; None without one."""
    found = []
    for name in ("comparison.json", KEPT):
        for path in kept.glob(f"{paper_id}-*/{name}"):
            named = path.parent.name.rsplit("-", 1)[1]
            if named.isdigit():
                found.append((int(named), path.parent))
    if not found:
        return None
    boundary, output = max(found)
    return unjudged(output, boundary) or result(output, boundary)


def shown(found: dict | None) -> dict | None:
    """A comparison as a listing shows it: the boundary as UTC text."""
    if found is None:
        return None
    boundary = found.get("boundary_ns")
    return {key: value for key, value in found.items() if key not in ("boundary_ns", "at")} | (
        {"boundary": utc_text(boundary)} if type(boundary) is int else {})


class Gate:
    """The daemon's comparisons: `owner` is the paper daemon (its profile, `cli` and `market_args`)."""

    def __init__(self, owner) -> None:
        self.owner = owner
        self.root = root(runs.ledger_key(owner.profile))
        self.lock = threading.Lock()
        self.known: dict[int, dict] = {}  # each running run's latest comparison while this process knows it
        self.busy = False  # one at a time
        self.forgotten: set[int] = set()  # deleted runs: a comparison still running for one keeps nothing (forget)

    def check(self, run: dict, now: int | None = None) -> None:
        """Start a running run's comparison for its due boundary, unless one ran for it (a failure: within RETRY_SECONDS), another runs or the run already diverged (a later
        comparison starts from the same beginning: it stays diverged). It waits while the Paper memory a new run
        could take is below need_mib, and fails at once when even Paper's room with every run stopped is (a failure:
        tried again within RETRY_SECONDS); a boundary still waiting at each later UTC day boundary counts as a failure,
        as it did when every day was compared (a restart's read-back counts from its due boundary)."""
        now = time.time_ns() if now is None else now
        start = (run.get("readings") or {}).get("input_start_ns")
        if type(start) is not int:
            return
        boundary = due(start, now)
        if boundary is None:
            return
        paper_id = run["paper_id"]
        known = self.of(paper_id)
        day = (now - WAIT_NS) // DAY_NS * DAY_NS  # a wait counts once for each UTC day boundary it passes
        failures = known.get("failures", 0) + (known["state"] == "waiting" and
                                               known.get("day_ns", known["boundary_ns"]) < day)
        if known["state"] == "diverged" or known.get("boundary_ns") == boundary and (
                known["state"] in ("comparing", "agrees") or known["state"] == "failed" and
                time.time() - known.get("at", 0) < RETRY_SECONDS):
            return  # a failure read back after a restart has no `at`: tried again at once
        if self.busy:
            return
        present = runs.containers(self.owner.profile)  # a paused run takes its memory back on resume, as admission counts
        state = runs.memory_state(present, runs.paused_runs(self.owner.profile, present))
        need, free = need_mib(run, boundary), state["free"]
        with self.lock:
            if need > state["room"]:
                self.keep(paper_id, {"state": "failed", "boundary_ns": boundary, "at": time.time(),
                                     "failures": failures + 1,
                                     "reason": f"the comparison needs {need} MiB of Paper memory; Paper has "
                                               f"{state['room']} MiB with every run stopped"})
                return
            if free < need:
                self.keep(paper_id, {"state": "waiting", "boundary_ns": boundary, "day_ns": day, "at": time.time(),
                                     "failures": failures,
                                     "reason": f"{free} MiB of Paper memory is free; the comparison waits for {need} MiB"})
                return
            if self.busy:
                return
            self.busy = True
            self.keep(paper_id, {"state": "comparing", "boundary_ns": boundary, "at": time.time(),
                                 "failures": failures})
        threading.Thread(target=self.compare, args=(paper_id, boundary), daemon=True).start()

    def compare(self, paper_id: int, boundary: int) -> None:
        """`paper compare --preliminary --until` of a running run (below the runners' CPU priority: paper.compare); a result
        is taken only when the run did not resume meanwhile (a resume may cut its journal back:
        engine.paper_checkpoint)."""
        output = self.root / f"{paper_id}-{boundary}"
        found: dict = {"state": "failed", "boundary_ns": boundary}
        launched = runs.run_dir(self.owner.profile, paper_id) / "out" / "launches.jsonl"
        try:
            before = len(runs.launches(launched))
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            for path in output.glob("*"):  # a failed try of the same boundary; its KEPT state stays until this ends
                if path.name != KEPT:
                    shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)
            self.owner.cli("compare", "--paper-id", str(paper_id), "--output", str(output), *self.owner.market_args(),
                           "--preliminary", "--until", utc_text(boundary + CUT_NS),
                           "--timeout-seconds", str(COMPARE_SECONDS - 60), timeout=COMPARE_SECONDS)
            if len(runs.launches(launched)) != before:
                (output / "comparison.json").unlink(missing_ok=True)
                found |= {"reason": "the run resumed during the comparison"}
            else:
                found = result(output, boundary) or found | {"reason": "the comparison wrote no result"}
        except Exception as exc:  # the next pass tries again
            body = getattr(exc, "body", None)  # paper.serve.Failure: a refusal's code and message
            found |= {"reason": f"{body.get('code')}: {body.get('message')}"[:300] if isinstance(body, dict)
                      else type(exc).__name__}
        with self.lock:
            self.busy = False
            if paper_id in self.forgotten:
                shutil.rmtree(output, ignore_errors=True)
                return
            failures = (self.known.get(paper_id) or {}).get("failures", 0) + 1 if found["state"] == "failed" else 0
            self.keep(paper_id, found | {"at": time.time(), "failures": failures})

    def keep(self, paper_id: int, found: dict) -> None:
        """Hold `found` as the run's latest (the caller holds the lock). A failed or waiting boundary is also written
        (KEPT) for a restart and a judged one clears it; but while comparing, only the latest boundary stays (of)."""
        self.known[paper_id] = found
        output = self.root / f"{paper_id}-{found['boundary_ns']}"
        if found["state"] == "comparing":
            return
        try:
            if found["state"] in ("failed", "waiting"):
                output.mkdir(mode=0o700, parents=True, exist_ok=True)
                written = output / f".{KEPT}"  # whole or not at all for a reader in another process (paper list)
                written.write_text(json.dumps({key: found.get(key) for key in ("state", "failures", "reason")}),
                                   encoding="utf-8")
                written.replace(output / KEPT)
            else:
                (output / KEPT).unlink(missing_ok=True)
        except OSError:  # an unwritable temporary root keeps it in this process only
            pass
        for path in self.root.glob(f"{paper_id}-*"):
            if path != output:
                shutil.rmtree(path, ignore_errors=True)

    def forget(self, paper_id: int) -> None:
        """Drop a deleted run's comparisons, kept and known, and any its running comparison would keep."""
        with self.lock:
            self.known.pop(paper_id, None)
            self.forgotten.add(paper_id)
        for path in self.root.glob(f"{paper_id}-*"):
            shutil.rmtree(path, ignore_errors=True)

    def of(self, paper_id: int) -> dict:
        """A run's latest comparison: this process's (waiting, comparing, failed or a result), else the latest kept
        (a restart), else {state: none}."""
        with self.lock:
            known = self.known.get(paper_id)
        if known:
            return dict(known)
        return latest(self.root, paper_id) or {"state": "none"}
