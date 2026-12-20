"""Live admission's Paper reconciliation (doctor 20261120-06; decided 2026-11-21 in
docs/plans/stored-fields.zh.md).

Live starts a run only for a candidate with a reconciled Paper run (#3894 moved the check from preparation to start): a
sealed, complete run (crosscheck.run_journal.verdict) of the same source on the same contracts, whose image runs Live's replay code (live.admission.replay_code), not held after an
interruption (paper.compare.held_since), whose `paper compare` on the archive (never the preliminary REST overlay) has
at least one order group that agrees with its replay, no group whose difference is `unexplained`, no look-ahead suspect
and no unexplained equity minute, and whose compared window crosses at least BOUNDARIES UTC day boundaries with
BOUNDARY_SETTLED_NS after the last (`unreconciled`, crosscheck.rerun.divergence; Gate A, docs/plans/paper-parity-gates-20261207.zh.md: a decision
on a daily bar is made after its boundary, the first on state the warm-up built and the second on state built live).
Leverage need not match.

Nothing is stored. The serving control derives it in the background (`Reconciliation`): it lists the matching runs in
the Paper database through its reader profile and compares each in a child container of its own image (`live
paper-compare`, `compare_one`, under the root's paper-compare.lock in paper-compare-tmp/), whose standard output returns
the result to the control's memory. A restart, each release included, derives it again. A run's first start, which runs
in `live web-command`, asks the serving control over its socket (`require`) and refuses LIVE_PAPER_UNRECONCILED, saying
why, until the answer is reconciled.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any
import http.client
import json
from pathlib import Path
import subprocess
import threading
import time
from urllib.parse import quote

from deploy.release_host import printed_refusal
from engine.live_errors import LiveRefusal
from ledger import db
from shared import clock
from crosscheck import rerun
from shared.errors import Refusal
from shared.http import UnixConnection
from live import admission, configuration, daily, state


TMP = "paper-compare-tmp"
LOCK = "paper-compare.lock"
UNCOVERED = "the market does not cover the run's minutes yet"
NOT_READ = "the serving Live control has not finished comparing this candidate's Paper runs"
DAY_NS = 86_400 * 10**9
BOUNDARIES = 2
BOUNDARY_SETTLED_NS = 600 * 10**9  # the daily bar reaches the source 5 s after its boundary, its orders after it


def boundaries(window: object) -> int | None:
    """How many UTC day boundaries a comparison's window ({start, end} UTC text) crosses with BOUNDARY_SETTLED_NS of
    it left after each; None for a window it cannot read."""
    if not isinstance(window, dict):
        return None
    try:
        start, end = clock.utc_ns(window["start"]), clock.utc_ns(window["end"])
    except (KeyError, TypeError, ValueError):
        return None
    first = start // DAY_NS * DAY_NS + DAY_NS
    return max(0, (end - BOUNDARY_SETTLED_NS - first) // DAY_NS + 1)


class ComparisonFailed(Exception):
    """A comparison container that ended without a result; the message says why (_failure)."""


def unreconciled(result: Mapping) -> str | None:
    """Why a `paper compare` result (its comparison.json) does not reconcile the run, or None when it does."""
    summary = result.get("summary") or {}
    if result.get("data_source") != "archive" or result.get("preliminary"):
        return "the comparison read the preliminary REST minutes, not the archive"
    if (result.get("replay") or {}).get("status") != "passed" or summary.get("groups") is None:
        return "the replay did not pass or wrote no order events"
    if summary["groups"] < 1:
        return "the run and its replay have no order group"
    if diverged := rerun.divergence(result):
        return diverged
    if not any((group or {}).get("class") == "same" for group in result.get("groups") or []):
        # An explained first difference makes every later one its consequence, whatever its size (#3625): a run that
        # never agrees shows nothing about how it trades.
        return "no order group agrees with the replay's"
    crossed = boundaries(result.get("window"))
    if crossed is None or crossed < BOUNDARIES:
        return (f"the run's compared window crosses {crossed if crossed is not None else 'no readable'} UTC day "
                f"boundaries; Live needs a Paper run over {BOUNDARIES}, each followed by "
                f"{BOUNDARY_SETTLED_NS // 60 // 10**9} minutes (a source deciding less often than daily needs as many "
                "of its own boundaries)")
    return None


def _paper(paper_ledger: Path) -> db.LedgerProfile:
    return db.LedgerProfile.from_json(state.read(paper_ledger))


def matching(paper_ledger: Path, source_sha256: str, symbols: list[str]) -> list[dict]:
    """The sealed, complete Paper runs of this source on exactly these contracts, newest first, as
    {paper_id, image_ref}."""
    from ledger import paper as records
    from crosscheck import run_journal
    with db.connect(_paper(paper_ledger), "reader") as conn:
        found = [row for row in records.paper_runs(conn)
                 if row["source_sha256"] == source_sha256 and set(row["symbols"]) == set(symbols)
                 and row.get("seal") is not None and run_journal.verdict(row["seal"].get("reasons")) == "complete"]
    return [{"paper_id": row["paper_id"], "image_ref": row["image_ref"]}
            for row in sorted(found, key=lambda row: -row["paper_id"])]


def compare_one(root: Path, paper_ledger: Path, market_root: Path, paper_id: int, *,
                compare: Callable[..., dict], held_since: Callable[[Iterable[dict]], int | None]) -> dict:
    """live paper-compare: {paper_id, market_day, reason (None: reconciled), retry (the comparison was not done, such
    as when the market does not cover the run yet)} of one sealed Paper run, compared in a new working directory under
    paper-compare-tmp/ (daily.working), one comparison at a time. `compare` and `held_since` are paper.compare's
    (Paper sits beside Live in the package layers, so the command line passes them)."""
    from ledger import paper as records
    from crosscheck import run_journal
    profile = _paper(paper_ledger)
    with state.existing(Path(root).expanduser().absolute()) as root:
        pass  # the account lock is never held through a comparison, which a STOP would wait behind (#3915)
    with state.lock(root / LOCK), daily.working(root, TMP, "paper-") as attempt:
        with db.connect(profile, "reader") as conn:
            lines = run_journal.JournalFile(records.paper_files(conn, paper_id, "events/"))
        if held_since(lines) is not None:
            return {"paper_id": paper_id, "market_day": None, "retry": False,
                    "reason": "the run was held after an interruption"}
        try:
            found = compare(profile, admission.market(market_root), None, paper_id,
                            attempt / "compare")
        except Refusal as exc:  # the comparison was not done: compared again after RETRY_NS, unless the sealed
            # run holds no interval to compare, which no later comparison changes
            return {"paper_id": paper_id, "market_day": None, "retry": exc.code != "PAPER_COMPARE_EMPTY",
                    "reason": UNCOVERED if exc.code == "COMPARE_UNCOVERED" else f"{exc.code}: {exc.message}"}
        result = json.loads(Path(found["path"]).read_text(encoding="utf-8"))
        return {"paper_id": paper_id, "market_day": result["market_day"], "retry": False,
                "reason": unreconciled(result)}


def in_process(config: configuration.Configuration, paper_id: int, *, compare: Callable[..., dict],
               held_since: Callable[[Iterable[dict]], int | None]) -> dict:
    """launch's comparison in this process, for a workstation's research-only control, whose docker-api admits no
    child container of its own image (live.serve); `compare` and `held_since` are paper.compare's."""
    try:
        return compare_one(config.root, config.paper_ledger, config.market_root, paper_id, compare=compare,
                           held_since=held_since)
    except Exception as exc:  # compared again after RETRY_NS, as a child container that failed is
        raise ComparisonFailed(f"{type(exc).__name__}: {exc}"[:300]) from None


def failure(done: subprocess.CompletedProcess) -> str:
    """Why a child container (daily.child) ended without a result: the refusal cli.main printed last on its standard error
    ("CODE: message", at most 300 characters), else its exit status."""
    if refusal := printed_refusal(done.stderr or ""):
        return f"{refusal['code']}: {refusal.get('message')}"[:300]
    return f"the container exited with status {done.returncode}"


def launch(config: configuration.Configuration, paper_id: int) -> dict:
    """Run `live paper-compare` of one run in a comparison container (daily.child) and read its result; outside a
    container (the control run by hand) it compares nothing. ComparisonFailed when the container ends without one."""
    try:
        done = daily.child("trade-live-paper", [
            "live", "paper-compare", "--root", str(config.root), "--paper-ledger", str(config.paper_ledger),
            "--market-root", str(config.market_root), "--paper-id", str(paper_id)])
    except subprocess.TimeoutExpired:
        raise ComparisonFailed(f"the comparison container ran longer than {daily.CONTAINER_SECONDS // 3600} hours") \
            from None
    if done is None:
        return {"paper_id": paper_id, "market_day": None, "retry": False,
                "reason": "the Live control runs outside a container and compares no Paper run"}
    if done.returncode != 0:
        raise ComparisonFailed(failure(done))
    try:
        value = json.loads(done.stdout)
    except ValueError:
        value = None
    if not isinstance(value, dict) or value.get("paper_id") != paper_id:
        raise ComparisonFailed("the comparison container returned no result for its run")
    return value


class Asked:
    """Answers to the keys the page asked about, derived in the background by one reader at a time and held in memory
    only: `answer(config, key)` derives one, `again(found, age_ns)` says whether an answer is derived again, and
    `waiting` is the answer until then. A key asked while a read runs is answered by that read, before every key
    answered already. The LIMIT most recently asked keys are kept."""

    LIMIT = 32

    def __init__(self, answer: Callable[[configuration.Configuration, Any], dict],
                 again: Callable[[dict, int], bool], waiting: dict) -> None:
        self._answer, self._again, self._waiting = answer, again, waiting
        self._found: dict[Any, tuple[dict, int] | None] = {}  # (answer, when), or None: asked, not read yet
        self._lock = threading.Lock()
        self._reading = False

    def view(self, key) -> dict:
        """The answer for `key`; the key is now the most recently asked."""
        with self._lock:
            found = self._found.pop(key, None)
            self._found[key] = found
            while len(self._found) > self.LIMIT:
                del self._found[next(iter(self._found))]
        return dict(found[0] if found else self._waiting)

    def request(self, config: configuration.Configuration, key) -> dict:
        """view(), and a read started now unless one is under way (check)."""
        result = self.view(key)
        with self._lock:
            idle = not self._reading
        if idle:
            threading.Thread(target=self.check, args=(config,), daemon=True).start()
        return result

    def check(self, config: configuration.Configuration) -> None:
        """Answer each asked key that is unanswered or due again, once; one reader at a time."""
        with self._lock:
            if self._reading:
                return
            self._reading = True
        done: set = set()
        try:
            while True:
                with self._lock:
                    now = time.monotonic_ns()
                    # Unanswered keys first, then those due again, each most recently asked first: a key the page
                    # asks for now never waits behind ones asked before it.
                    asked = [(key, found) for key, found in reversed(self._found.items()) if key not in done]
                    key = next((key for key, found in asked if found is None), None)
                    if key is None:
                        key = next((key for key, found in asked
                                    if found is not None and self._again(found[0], now - found[1])), None)
                    if key is None:
                        self._reading = False  # under the lock: a key asked after this starts its own read
                        return
                done.add(key)
                answer = self._answer(config, key)
                with self._lock:
                    if key in self._found:
                        self._found[key] = (answer, time.monotonic_ns())
        except BaseException:
            with self._lock:
                self._reading = False
            raise


Key = tuple[str, tuple[str, ...]]  # a source hash and the contracts, in the run's order


class Reconciliation(Asked):
    """The Paper reconciliation of each (source, contracts) asked about (Asked): every read answers every asked key
    again, listing the runs matching it again, so a run sealed later counts. Each run's comparison is kept for the
    control's life, except one that was not done (the market did not cover the run yet, a refusal a later comparison
    can pass), which is compared again after RETRY_NS. A comparison that failed (ComparisonFailed) is also compared
    again after RETRY_NS; until then, and when the runs or Live's own replay code cannot be read at all, the key is `failed` with the reason,
    not `checking`."""

    RETRY_NS = 3600 * 1_000_000_000

    def __init__(self, compare: Callable[[configuration.Configuration, int], dict] = launch,
                 replay_code: Callable[[str, list[str]], dict | None] = admission.replay_code) -> None:
        super().__init__(self._answered, lambda found, age: True,
                         {"state": "checking", "paper_id": None, "reasons": [NOT_READ]})
        self._compare, self._replay_code = compare, replay_code
        self._compared: dict[int, dict] = {}
        # A digest-pinned image's replay code never changes, nor depends on the contracts its probe is asked about
        # (engine.config.runtime_source_metadata): one probe per image.
        self._codes: dict[str, dict] = {}

    def _answered(self, config: configuration.Configuration, key: Key) -> dict:
        try:
            return self.answer(config, key)
        except Exception as exc:  # asked again at the next read
            return {"state": "failed", "paper_id": None,
                    "reasons": [f"the Paper runs could not be read now ({type(exc).__name__})"]}

    def _code(self, image_ref: str, symbols: tuple[str, ...]) -> dict | None:
        found = self._codes.get(image_ref)
        if found is None:
            found = self._replay_code(image_ref, admission.describe(list(symbols)))
            if found is not None:  # an image that cannot be read now is asked again next time
                self._codes[image_ref] = found
        return found

    def answer(self, config: configuration.Configuration, key: Key) -> dict:
        source_sha256, symbols = key
        live = self._code(config.runtime, symbols)
        if live is None:  # no Paper run can be held against it: Live's image is at fault, read again next time
            return {"state": "failed", "paper_id": None,
                    "reasons": [f"the replay code of Live's runtime image {config.runtime} could not be read now"]}
        found = [row for row in matching(config.paper_ledger, source_sha256, list(symbols))
                 if self._code(row["image_ref"], symbols) == live]
        if not found:
            return {"state": "unreconciled", "paper_id": None,
                    "reasons": ["no sealed, complete Paper run of this source on these contracts runs Live's replay "
                                "code"]}
        reasons, waiting, failed = [], False, False
        for row in found:
            result = self._compared.get(row["paper_id"])
            if result is None or (result["retry"] and time.monotonic_ns() - result["at"] >= self.RETRY_NS):
                try:
                    result = self._compare(config, row["paper_id"])
                except ComparisonFailed as exc:
                    result = {"paper_id": row["paper_id"], "market_day": None, "retry": True, "failed": True,
                              "reason": f"the comparison failed: {exc}"}
                result = {**result, "at": time.monotonic_ns()}
                self._compared[row["paper_id"]] = result
            if result["reason"] is None:  # with the replay code it was held against: what an execution-only
                # control holds the run against at a first start (control._paper_reconciled)
                return {"state": "reconciled", "paper_id": row["paper_id"], "reasons": [], "replay_code": live}
            failed = failed or result.get("failed", False)
            waiting = waiting or (result["retry"] and not result.get("failed"))
            reasons.append(f"Paper run {row['paper_id']}: {result['reason']}")
        return {"state": "checking" if waiting else "failed" if failed else "unreconciled", "paper_id": None,
                "reasons": reasons}


def get(config: configuration.Configuration, path: str) -> dict:
    """The serving control's answer to GET `path` (a ValueError for none; an OSError or HTTPException for a socket
    that does not answer)."""
    connection = UnixConnection(config.socket, 30)
    try:
        connection.request("GET", path)
        body = json.loads(connection.getresponse().read())
    finally:
        connection.close()
    if not isinstance(body, dict) or body.get("ok") is not True or not isinstance(body.get("data"), dict):
        raise ValueError("the Live control gave no answer")
    return body["data"]


def ask(config: configuration.Configuration, candidate: str, symbols: list[str]) -> dict:
    """The serving control's answer for `candidate` (strategy_id@revision) on `symbols` (control.paper_view)."""
    strategy_id, revision = candidate.rsplit("@", 1)
    return get(config, f"/api/live/candidates/{quote(strategy_id)}/{revision}/paper/"
                       + ",".join(quote(symbol) for symbol in symbols))


def run_reconciled(config: configuration.Configuration, manifest: Mapping) -> None:
    """`require` for a prepared run's `manifest` (runs.launch_locked, at its first start)."""
    candidate = manifest["candidate"]
    require(config, f"{candidate['strategy_id']}@{candidate['revision']}", manifest["source"]["source_sha256"],
            list(manifest["symbols"]))


def require(config: configuration.Configuration, candidate: str, source_sha256: str, symbols: list[str]) -> None:
    """LIVE_PAPER_UNRECONCILED unless the serving control holds a reconciled Paper run of this source on `symbols`."""
    try:
        found = ask(config, candidate, symbols)
    except (OSError, ValueError, http.client.HTTPException, LiveRefusal):
        raise state.fail("LIVE_PAPER_UNRECONCILED", NOT_READ) from None
    if found.get("source_sha256") != source_sha256:
        raise state.fail("LIVE_PAPER_UNRECONCILED", "the candidate's source changed since the control compared it; "
                                                    + NOT_READ)
    if found.get("state") != "reconciled":
        raise state.fail("LIVE_PAPER_UNRECONCILED", "; ".join(found.get("reasons") or [NOT_READ]))
