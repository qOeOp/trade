"""Gate B (docs/plans/paper-parity-gates-20261207.zh.md): a running Paper run compared with its replay after the UTC day
boundaries of its run days 1, 2, 4, 8, 16, … (due).

`paper serve` runs `paper compare --preliminary --until D + CUT_NS` (paper.compare) for each running run's latest due
boundary D after its input start, once WAIT_NS has passed it: one at a time, while the Paper memory a new run could
take is free. The result stays a working copy in the temporary directory (`root`, `<paper_id>-<boundary ns>`: written,
replaced and removed by paper.comparisons.Keeper), read back after a restart; the listing, the IDE and the release
host's notices (deploy.notices) show a divergence. Nothing is stored and nothing stops the run.
"""

from __future__ import annotations

from contextlib import suppress
import json
from pathlib import Path
import threading
import time

from engine.config import utc_text
from paper import compare, runs
from paper.comparisons import compare_root
from crosscheck import rerun
from ledger import db, paper as records
from registration import seams
from runtime import container
from shared.files import atomic_write

DAY_NS = 86_400 * 10**9
# The bar the boundary closes reaches the source 5 s after it and its orders after that: the cut is ten minutes on, and
# the comparison starts from fifteen (its REST reads must see the cut's minutes); a failed one is tried again after
# RETRY_SECONDS.
CUT_NS = 600 * 10**9
WAIT_NS = 900 * 10**9
RETRY_SECONDS = 3600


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


def need_mib(run: dict, boundary: int, periods: int) -> int:
    """The Paper memory (paper.runs.memory_state) a running run's comparison for `boundary` waits for: its replay
    stages' limit (paper.compare.in_run_stage_mib, with the fills the run has so far and the `periods` its source declares) and its own process's
    (runtime.container.compare_child_mib of the days it replays). The process runs in the controller's container, whose
    limit holds it, but takes that memory from the host, which Paper's accounting otherwise does not see (#5241)."""
    readings = run.get("readings") or {}
    start, until = readings["input_start_ns"], boundary + CUT_NS
    return (compare.in_run_stage_mib(len(run.get("symbols") or ()), int(readings.get("fills") or 0), periods)
            + container.compare_child_mib((until - start) // DAY_NS))


# A run whose last boundary is not judged (failed or waiting): <paper_id>-UNJUDGED holds that boundary, its state,
# reason and failures in a row, so a restart does not forget them (latest).
UNJUDGED = "unjudged.json"


def root(key: str) -> Path:
    """Where the running runs' comparisons of the Paper database `key` are kept."""
    return compare_root(key) / "in-run"


def result(output: Path, boundary: int) -> dict | None:
    """A comparison's verdict from its comparison.json: agrees, diverged (crosscheck.rerun.divergence) or failed (its
    replay did not pass: nothing could be judged); None without one of this format."""
    if (found := compare.read_result(output / "comparison.json")) is None:
        return None
    verdict = {"boundary_ns": boundary, "until": found.get("until"), "path": str(output / "comparison.json"),
               "summary": {key: (found.get("summary") or {}).get(key)
                           for key in ("groups", "same", "differs", "run_only", "replay_only")}}
    if (found.get("replay") or {}).get("status") != "passed":
        return verdict | {"state": "failed", "reason": "the replay did not pass"}
    reason = rerun.divergence(found)
    return verdict | {"state": "diverged" if reason else "agrees", "reason": reason}


def unjudged(kept: Path, paper_id: int) -> dict | None:
    """The run's failed or waiting boundary under `kept` (Gate.noted), or None."""
    try:
        found = json.loads((kept / f"{paper_id}-{UNJUDGED}").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(found, dict) or found.get("state") not in ("failed", "waiting") or \
            type(found.get("failures")) is not int or type(found.get("boundary_ns")) is not int:
        return None
    return {"state": found["state"], "boundary_ns": found["boundary_ns"], "failures": found["failures"],
            "reason": found.get("reason") if isinstance(found.get("reason"), str) else None}


def latest(kept: Path, paper_id: int) -> dict | None:
    """The run's latest boundary under `kept` (root): the one left unjudged, which no comparison.json outweighs, else
    the latest result; None without one."""
    if found := unjudged(kept, paper_id):
        return found
    done = [(int(named), path.parent) for path in kept.glob(f"{paper_id}-*/comparison.json")
            if (named := path.parent.name.rsplit("-", 1)[1]).isdigit()]
    if not done:
        return None
    boundary, output = max(done)
    return result(output, boundary)


def shown(found: dict | None) -> dict | None:
    """A comparison as a listing shows it: the boundary as UTC text."""
    if found is None:
        return None
    boundary = found.get("boundary_ns")
    return {key: value for key, value in found.items() if key not in ("boundary_ns", "at")} | (
        {"boundary": utc_text(boundary)} if type(boundary) is int else {})


class Gate:
    """The running runs' comparisons: `owner` is the paper daemon (its profile and its comparisons)."""

    def __init__(self, owner) -> None:
        self.owner = owner
        self.declared: dict[tuple[str, str], int | None] = {}  # (source, image) -> `periods`, None while read
        self.root = root(runs.ledger_key(owner.profile))

    def place(self, paper_id: int) -> Path:
        return self.root / str(paper_id)

    def periods(self, run: dict) -> int:
        """The kline periods over a minute the run's source declares, read on its image as its comparison reads them
        (paper.compare)."""
        with db.connect(self.owner.profile, "reader") as conn:
            source = records.read_source(conn, run["source_sha256"])
        return rerun.kline_periods(seams.current.declared_warmup(
            seams.current.resolve_runtime(run["image_ref"]), source["source"], source["entry_class"]))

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
        keeper = self.owner.comparisons
        if keeper.busy(self.root):  # one at a time
            return
        key = run["source_sha256"], run["image_ref"]

        def read() -> None:
            try:
                self.declared[key] = self.periods(run)
            except Exception as exc:  # whatever it is, the boundary's failure: tried again as any
                keeper.hold(self.place(paper_id), self.noted(paper_id, {
                    "state": "failed", "boundary_ns": boundary, "at": time.time(), "failures": failures + 1,
                    "reason": f"the source's WARMUP could not be read: {exc}"[:300]}))
                del self.declared[key]  # last: a pass meanwhile starts no second read
        if key not in self.declared:  # once, off the pass that also seals and stops runs: its probe container may be slow
            self.declared[key] = None
            try:
                threading.Thread(target=read, args=(), daemon=True).start()
            except RuntimeError:  # the host has no thread to give: read again at a later pass
                del self.declared[key]
                raise
        if (periods := self.declared.get(key)) is None:
            return  # a later pass
        present = runs.containers(self.owner.profile)  # a paused run takes its memory back on resume, as admission counts
        state = runs.memory_state(present, runs.paused_runs(self.owner.profile, present))
        need, free = need_mib(run, boundary, periods), state["free"]
        if need > state["room"]:
            keeper.hold(self.place(paper_id), self.noted(paper_id, {
                "state": "failed", "boundary_ns": boundary, "at": time.time(), "failures": failures + 1,
                "reason": f"the comparison needs {need} MiB of Paper memory; Paper has {state['room']} MiB with every "
                          "run stopped"}))
            return
        if free < need:
            keeper.hold(self.place(paper_id), self.noted(paper_id, {
                "state": "waiting", "boundary_ns": boundary, "day_ns": day, "at": time.time(), "failures": failures,
                "reason": f"{free} MiB of Paper memory is free; the comparison waits for {need} MiB"}))
            return

        def ended(output: Path, error: dict | None) -> dict:
            """What the comparison says of the boundary, whether or not the run resumed meanwhile: a resume only appends
            to the journal, with lines the comparison's cut (paper.compare.Cut) leaves out."""
            found: dict = {"state": "failed", "boundary_ns": boundary}
            if error:  # a later pass tries again
                found |= {"reason": f"{error['code']}: {error['message']}"[:300]}
            else:
                found = result(output, boundary) or found | {"reason": "the comparison wrote no result"}
            return self.noted(paper_id, found | {"at": time.time(),
                                                 "failures": failures + 1 if found["state"] == "failed" else 0})

        # below the runners' CPU priority: paper.compare
        keeper.start(self.place(paper_id), str(boundary),
                     {"boundary_ns": boundary, "at": time.time(), "failures": failures},
                     ["--preliminary", "--until", utc_text(boundary + CUT_NS)], ended)

    def noted(self, paper_id: int, found: dict) -> dict:
        """`found`, a boundary's state, after writing it for a restart when it is not judged (UNJUDGED)."""
        note = self.root / f"{paper_id}-{UNJUDGED}"
        with suppress(OSError):  # an unwritable temporary root keeps it in this process only
            if found["state"] in ("failed", "waiting"):
                self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
                atomic_write(note, json.dumps({key: found.get(key) for key in ("state", "boundary_ns", "failures",
                                                                               "reason")}).encode())
            else:
                note.unlink(missing_ok=True)
        return found

    def of(self, paper_id: int) -> dict:
        """A run's latest comparison: this process's (waiting, comparing, failed or a result), else the latest kept
        (a restart), else {state: none}."""
        return self.owner.comparisons.of(self.place(paper_id)) or latest(self.root, paper_id) or {"state": "none"}
