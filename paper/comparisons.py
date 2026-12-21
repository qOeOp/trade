"""The Paper controller's comparisons on request (POST /api/paper/runs/<id>/compare and, of the registered remote
execution host's sealed runs, /api/paper/remote/runs/<id>/compare): each a `paper compare` in the background, its
latest result kept in the temporary directory. paper.serve's Daemon holds them; Gate B's are paper.parity's."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import shutil
import threading
import time

from ledger import db, paper as records
from paper import compare, parity, runs
from shared import page_steps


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


class Comparisons:
    """Daemon's comparisons, on what it holds."""
    profile: db.LedgerProfile
    remote: Path | None
    lock: threading.Lock
    comparing: dict[int | str, dict]
    parity: parity.Gate
    cli: Callable[..., dict]
    market_args: Callable[[], list[str]]

    def compare_root(self) -> Path:
        return parity.compare_root(runs.ledger_key(self.profile))

    def compare_outputs(self, paper_id: int) -> list[Path]:
        """A run's comparison outputs, oldest first. The temporary directory outlives this process."""
        return sorted(self.compare_root().glob(f"{paper_id}-*"))

    def compare(self, paper_id: int, preliminary: bool = False, remote: bool = False) -> dict:
        """Start `paper compare` of a sealed run in the background (`preliminary`: --preliminary, on Binance's REST
        where the market does not reach yet; `remote`: --remote, a sealed run of the registered remote execution
        host, read back over SSH, paper.remote); its result is read with compared()."""
        if remote:
            root = self.remote_root()
        else:
            with db.connect(self.profile, "reader") as conn:
                records.read_paper_run(conn, paper_id)
                if records.seal_of(conn, paper_id) is None:
                    raise Failure(409, "PAPER_RUN_ACTIVE", f"paper run {paper_id} is not sealed")
            root = self.compare_root()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)  # a failure here leaves no comparison marked as running
        key: int | str = f"{root.name}-{paper_id}" if remote else paper_id
        with self.lock:
            if (self.comparing.get(key) or {}).get("state") == "comparing":
                return {"paper_id": paper_id, "state": "comparing"}
            self.comparing[key] = {"state": "comparing", "started": time.time()}
        output = root / f"{paper_id}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"

        def run() -> None:
            try:
                self.cli("compare", "--paper-id", str(paper_id), "--output", str(output), *self.market_args(),
                         *(["--preliminary"] if preliminary else []),
                         *(["--remote", str(self.remote)] if remote else []),
                         "--timeout-seconds", str(parity.COMPARE_SECONDS - 60), timeout=parity.COMPARE_SECONDS)
                found: dict[str, object] = {"state": "done"}
                stale = [path for path in sorted(root.glob(f"{paper_id}-*")) if path != output]  # compared() reads the latest
            except Failure as exc:
                found, stale = {"state": "failed", "error": exc.body}, [output]
            deleted = not remote and paper_id in self.parity.forgotten  # deleted meanwhile (delete): nothing is kept
            for path in [output] if deleted else stale:  # a failed one leaves nothing to read
                shutil.rmtree(path, ignore_errors=True)
            with self.lock:
                if not deleted:
                    self.comparing[key] = found

        threading.Thread(target=run, daemon=True).start()
        return {"paper_id": paper_id, "state": "comparing"}

    def remote_root(self) -> Path:
        """Where the registered remote host's comparisons are: a run's ID is that host's, so another host's of the
        same ID is apart."""
        from paper.remote import host_key
        from shared import exec_ssh
        if self.remote is None:
            raise Failure(503, "EXEC_REMOTE_UNCONFIGURED", "no remote execution host is registered")
        try:
            host = exec_ssh.Remote.load(self.remote).host
        except exec_ssh.RemoteRefusal as exc:
            raise Failure(exc.status, exc.code, exc.message) from None
        return self.compare_root() / "remote" / host_key(host)

    def compared(self, paper_id: int, remote: bool = False) -> dict:
        """A run's latest comparison: {state: none, comparing, failed (with error) or done (with result)}."""
        root = self.remote_root() if remote else self.compare_root()
        with self.lock:
            found = dict(self.comparing.get(f"{root.name}-{paper_id}" if remote else paper_id) or {})
        if found.get("state") in ("comparing", "failed"):
            return {"paper_id": paper_id, **found}
        done = sorted(root.glob(f"{paper_id}-*/comparison.json"))
        if (result := compare.read_result(done[-1]) if done else None) is None:  # it is replayed again
            return {"paper_id": paper_id, "state": "none"}
        return {"paper_id": paper_id, "state": "done", "result": result}
