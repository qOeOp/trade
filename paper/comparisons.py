"""The Paper controller's `paper compare` runs. `Keeper` runs each in the background and holds its state; two callers
say when one runs and what its end means: `Requested` here (a sealed run, or one of a registered remote
machine's, when the page asks: POST /api/paper/runs/<id>/compare and /api/paper/remote/<machine>/runs/<id>/compare) and Gate B
(paper.parity: a running run after its due day boundaries)."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time

from crosscheck import rerun
from ledger import db, paper as records
from paper import compare, runs
from shared import page_steps
from shared.errors import Refusal

# A comparison that says nothing on its stderr for this long is stopped, however long one that goes on takes: a pool's needs
# over an hour, and more with each day (#6416). Its longest silence is an hourly run's 22 minutes of metrics
# (crosscheck.preliminary); its REST reads and its replay (engine.run) say one line a minute. So is a start, whose recovery
# check takes longer beside replays (#6902).
SILENT_SECONDS = 3600
STOP_SECONDS = 120  # for a stopped one to remove its replay's container (replay.seams.stopping), then it is killed
# A caller's reading of a comparison that ended, from its output directory or its refusal (code, message): its state.
Ended = Callable[[Path, dict | None], dict]


class Failure(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.body = status, {"code": code, "message": message}

    @classmethod
    def refused(cls, found: dict) -> Failure:
        """A product refusal (what a command prints: Refusal.as_dict() with its next_actions) as HTTP: the caller's mistake 400, a
        service it needs not answering (the ledger, Docker) 503, the command's own unreadable failure 500, any other
        refusal (the ledger's or the runs' state) 409. The body keeps what the refusal says it wrote and names, and
        its next steps as the page words them (shared.page_steps)."""
        code = found.get("code", "PAPER_FAILED")
        status = 400 if code == "USAGE_ERROR" \
            else 503 if code in ("LEDGER_UNAVAILABLE", "RUNTIME_UNAVAILABLE") else 500 if code == "PAPER_FAILED" else 409
        failure = cls(status, code, found.get("message", ""))
        failure.body |= {key: found[key] for key in ("missing", "write_status") if key in found}
        if "next_actions" in found:
            failure.body["next_actions"] = page_steps.steps(code, found["next_actions"])
        return failure


def compare_root(key: str) -> Path:
    """Where the comparisons of the Paper database `key` (paper.runs.ledger_key) are kept: the requested ones here and
    under remote/<host key>, Gate B's under in-run (paper.parity.root). The temporary directory outlives the controller."""
    return Path(tempfile.gettempdir()) / f"trade-paper-compare-{key}"


def sweep(root: Path) -> None:
    """Remove the market copies comparisons left in their outputs under `root` (compare_root): an earlier version kept
    each, a killed one leaves it where TRADE_LOCKS is unset (rerun.market_place). None of an output changed
    within a day: another controller may still run its comparison. The copy's own time is no sign of that, for a sweep
    cut short changes it. The outputs and their results stay."""
    for pattern in ("*/market", "in-run/*/market", "remote/*/*/market"):
        for copy in root.glob(pattern):
            with suppress(OSError):
                if time.time() - copy.parent.stat().st_mtime > 86_400:
                    shutil.rmtree(copy)


def watched(command: list[str], *, timeout: float, cwd: Path, **_) -> subprocess.CompletedProcess:
    """subprocess.run of a comparison or a start (`paper <name> ...`), its output captured, whose `timeout` counts from the
    last it said on stderr."""
    with tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as err:
        child, said, since = subprocess.Popen(command, stdout=out, stderr=err, cwd=cwd), 0, time.monotonic()
        while True:
            with suppress(subprocess.TimeoutExpired):
                child.wait(min(timeout, 5))
                break
            if (size := os.fstat(err.fileno()).st_size) != said:
                said, since = size, time.monotonic()
            elif time.monotonic() - since >= timeout:
                child.terminate()
                try:
                    child.wait(STOP_SECONDS)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                raise Failure(500, "PAPER_FAILED", f"paper {command[4]} said nothing for {timeout / 60:g} minutes and was stopped")
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(command, child.returncode, out.read(), err.read())


class Keeper:
    """Every comparison of one controller. A caller's comparisons of a run have a `place`, <directory>/<paper_id>: their
    latest state is held here, and each writes its own new <place>-<name>/. One that ends removes the earlier ones; one
    that fails removes only what it wrote itself, so an earlier result stays readable."""

    def __init__(self, owner) -> None:
        self.owner = owner  # the paper daemon: its `cli` and `market_args`
        self.lock = threading.Lock()
        self.states: dict[Path, dict] = {}
        self.deleted: set[Path] = set()  # places of deleted runs: a comparison still running for one keeps nothing

    def of(self, place: Path) -> dict | None:
        """The state this process holds of `place`."""
        with self.lock:
            return dict(self.states[place]) if place in self.states and place not in self.deleted else None

    def busy(self, directory: Path) -> bool:
        """Whether a comparison of a place in `directory` runs, a deleted run's included."""
        with self.lock:
            return any(found["state"] == "comparing" and place.parent == directory
                       for place, found in self.states.items())

    def start(self, place: Path, name: str, comparing: dict, options: list[str], ended: Ended) -> None:
        """Compare into <place>-<name>/ in the background, unless one of `place` runs: `comparing` is its state
        meanwhile, `ended`'s answer its state then."""
        with self.lock:
            if self.states.get(place, {}).get("state") == "comparing":
                return
            self.states[place] = {"state": "comparing", **comparing}
        output = place.with_name(f"{place.name}-{name}")
        threading.Thread(target=self._run, args=(place, output, options, ended), daemon=True).start()

    def _run(self, place: Path, output: Path, options: list[str], ended: Ended) -> None:
        error = None
        try:
            place.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.rmtree(output, ignore_errors=True)  # only a new path is taken; an ended controller leaves one
            self.owner.cli("compare", "--paper-id", place.name, "--output", str(output), *self.owner.market_args(),
                           *options, timeout=SILENT_SECONDS, run=watched)
            found = ended(output, None)
        except Exception as exc:
            error = (exc if isinstance(exc, Failure) else Failure(500, "PAPER_FAILED", type(exc).__name__)).body
            found = ended(output, error)
        with suppress(Refusal):  # no place for a lock, so none for a market either
            shutil.rmtree(rerun.market_place(output), ignore_errors=True)  # a killed comparison's
        for path in place.parent.glob(f"{place.name}-*/"):
            if (path == output) == (error is not None):
                shutil.rmtree(path, ignore_errors=True)
        self.hold(place, found)

    def hold(self, place: Path, found: dict) -> None:
        """Hold `found` as the state of `place`; what was written for a run deleted meanwhile goes."""
        with self.lock:
            self.states[place] = found
            deleted = place in self.deleted
        if deleted:
            self.forget(place)

    def forget(self, place: Path) -> None:
        """Drop a deleted run's comparisons, held and written, and whatever one still running would keep."""
        with self.lock:
            self.deleted.add(place)
        for path in place.parent.glob(f"{place.name}-*"):
            shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)


class Requested:
    """The comparisons the page asks for. A failure is held by this process only: after a restart the earlier result
    shows again."""

    def __init__(self, owner) -> None:
        self.owner = owner  # the paper daemon: its profile, its comparisons and where remote machines are registered
        self.root = compare_root(runs.ledger_key(owner.profile))

    def _registered(self, machine: str):
        from shared import exec_ssh
        try:
            return exec_ssh.Remote.load(self.owner.remote, machine)
        except exec_ssh.RemoteRefusal as exc:
            raise Failure(exc.status, exc.code, exc.message) from None

    def place(self, paper_id: int, machine: str | None = None) -> Path:
        """A run's place. A remote run's ID is its machine's, so another machine's of the same ID is apart, and so is
        one registered later under the same name."""
        if machine is None:
            return self.root / str(paper_id)
        from shared.exec_ssh import host_key
        return self.root / "remote" / host_key(self._registered(machine).fingerprint) / str(paper_id)

    def compare(self, paper_id: int, preliminary: bool = False, machine: str | None = None) -> dict:
        """Start `paper compare` of a sealed run in the background (`preliminary`: --preliminary, on Binance's REST
        where the market does not reach yet; `machine`: --remote, a sealed run of that registered machine, read back
        over SSH, paper.remote); its result is read with compared()."""
        place = self.place(paper_id, machine)
        if machine is None:
            with db.connect(self.owner.profile, "reader") as conn:
                records.read_paper_run(conn, paper_id)
                if records.seal_of(conn, paper_id) is None:
                    raise Failure(409, "PAPER_RUN_ACTIVE", f"paper run {paper_id} is not sealed")
        self.owner.comparisons.start(
            place, time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), {"started": time.time()},
            [*(["--preliminary"] if preliminary else []), *(["--remote", str(self.owner.remote / machine)] if machine else [])],
            lambda _, error: {"state": "failed", "error": error} if error else {"state": "done"})
        return {"paper_id": paper_id, "state": "comparing"}

    def compared(self, paper_id: int, machine: str | None = None) -> dict:
        """A run's latest comparison: {state: none, comparing, failed (with error) or done (with result)}."""
        place = self.place(paper_id, machine)
        found = self.owner.comparisons.of(place)
        if found and found["state"] in ("comparing", "failed"):
            return {"paper_id": paper_id, **found}
        done = sorted(place.parent.glob(f"{place.name}-*/comparison.json"))
        if (result := compare.read_result(done[-1]) if done else None) is None:  # it is replayed again
            return {"paper_id": paper_id, "state": "none"}
        return {"paper_id": paper_id, "state": "done", "result": result}
