"""The product as `ide.py serve` reaches it: its command line on one ledger and market profile (Product), each process
started only while the container's memory leaves room for its peak (`GRAPH`, `HEAVY`, `HISTORY`, `LIGHT`), the refusal a command
prints, and a research mirror's head read from its controller."""
from __future__ import annotations

from collections.abc import Callable
import contextlib
from dataclasses import dataclass, field
from datetime import date
import http.client
import json
from pathlib import Path
import os
import re
import signal
import subprocess
import threading
from urllib.parse import urlsplit

from shared import page_steps


RESEARCH = "/api/research/"
# A product read's peak memory the kernel cannot reclaim. A graph's draw 781 MiB anon and kernel (2027-01-02, #6999: the
# largest of six lines, 43 to 781; the version count does not predict it), with room for a line to grow; any other read
# of research data (multiple testing, comparison, trial, bars) 336 MiB at most that day, 430 on 2026-11-19; `research history` 767
# MiB (2026-12-06, #4821). A ledger head, status or line list: a `ledger sql` holds 78 MiB at most.
GRAPH, HEAVY, HISTORY = 900 * 2**20, 450 * 2**20, 768 * 2**20
LIGHT = 96 * 2**20
PEAKS: dict[tuple[str, ...], int] = {("research", "graph"): GRAPH, ("research", "history"): HISTORY}
LIGHT_READS = (("ledger", "sql"), ("ledger", "service"), ("line", "list"), ("market", "state"))
# Room left for this server and the overview to grow past what they held when last measured.
MARGIN = 64 * 2**20
CGROUP = Path("/sys/fs/cgroup")
# What the line menu reads of `research state`; the judgments stay with the Agent's tool.
STATE_KEYS = ("ledger_commit", "gates", "review_every", "unreviewed_trials")
COMMIT = re.compile(r"[0-9a-v]{32}")  # a Dolt commit hash in full


class ProductError(Exception):
    """A product command that refused (its refusal JSON) or did not answer."""

    def __init__(self, body: dict):
        super().__init__(body.get("message"))
        if "next_actions" in body:  # as a page words them (shared.page_steps)
            body = {**body, "next_actions": page_steps.steps(str(body.get("code")), body["next_actions"])}
        self.body = body


def _failure(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def _refusal(stderr: str) -> dict | None:
    """The refusal a product command printed on stderr: one JSON object, the stream's last output, past any lines
    written before it, such as a warning (deploy.release_host.printed_refusal, kept here as the IDE imports no product
    package but shared); None when stderr does not end in one, as after a crash."""
    text = stderr.rstrip()
    for start in reversed([match.start() for match in re.finditer(r"^\{", text, re.MULTILINE)]):
        try:
            value = json.loads(text[start:])
        except ValueError:
            continue
        return value if isinstance(value, dict) and isinstance(value.get("code"), str) else None
    return None


def container_memory(cgroup: Path = CGROUP) -> tuple[int, int]:
    """The bytes this container may use (its cgroup v2 `memory.max`) and what its processes hold now that the kernel
    cannot reclaim without swap (`anon` and `kernel` of `memory.stat`; page cache is left out). Outside a limited
    cgroup, the machine's physical memory and nothing held."""
    try:
        limit = (cgroup / "memory.max").read_text().strip()
        if limit.isdigit():
            stat = dict(line.split() for line in (cgroup / "memory.stat").read_text().splitlines())
            return int(limit), int(stat.get("anon", 0)) + int(stat.get("kernel", 0))
    except (OSError, ValueError):
        pass
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"), 0


def mirror_head(url: str) -> Callable[[], str]:
    """A research mirror's head as its controller (`ledger mirror`, already running) answers the sync status, in
    place of a product process per read; a controller that does not give one raises OSError or ValueError."""
    target = urlsplit(url)

    def read() -> str:
        connection = http.client.HTTPConnection(target.hostname or "127.0.0.1", target.port, timeout=10)
        try:
            connection.request("GET", RESEARCH + "sync", headers={"Host": target.netloc})
            commit = json.loads(connection.getresponse().read()).get("ledger_commit")
        finally:
            connection.close()
        if not isinstance(commit, str) or not COMMIT.fullmatch(commit):
            raise ValueError(f"no head from {target.netloc}")
        return commit
    return read


@dataclass
class Product:
    """The product's command line on one ledger profile and a market profile (None: the active one), run with the
    product's own environment (`.venv`, which `uv sync` makes). A product process starts while the memory it may
    reach (`PEAKS` for a graph or `research history`, `LIGHT` for a light read, else `HEAVY`) fits in what `memory` (the container's limit and what its processes
    hold) leaves after `MARGIN` and the processes already running, or when none runs; the rest wait their turn, and
    the 600 s a process is given starts when it starts, so waiting changes neither an answer nor a refusal. What the
    container holds is read when no product process runs, so it is never a running read's memory. Each process
    asks the kernel to kill it first when the container runs out of memory."""

    root: Path
    ledger: str
    market: str | None = None
    memory: Callable[[], tuple[int, int]] = container_memory
    turn: threading.Condition = field(init=False, repr=False, compare=False, default_factory=threading.Condition)
    using: int = field(init=False, repr=False, compare=False, default=0)
    room: int = field(init=False, repr=False, compare=False, default=0)

    markets = property(lambda self: [f"--market={self.market}"] if self.market else [])

    def _start(self, cost: int) -> None:
        with self.turn:
            while self.using and self.using + cost > self.room:
                self.turn.wait()
            if not self.using:
                limit, held = self.memory()
                self.room = limit - held - MARGIN
            self.using += cost

    def _end(self, cost: int) -> None:
        with self.turn:
            self.using -= cost
            self.turn.notify_all()

    def run(self, *arguments: str) -> dict:
        argv = [str(self.root / ".venv" / "bin" / "python"), "-m", "cli.main", *arguments]
        cost = LIGHT if arguments[:2] in LIGHT_READS and "--readings" not in arguments else PEAKS.get(arguments[:2], HEAVY)
        self._start(cost)
        try:
            with subprocess.Popen(argv, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
                with contextlib.suppress(OSError):  # no /proc (macOS): no OOM killer to steer
                    Path(f"/proc/{process.pid}/oom_score_adj").write_text("1000")
                try:
                    stdout, stderr = process.communicate(timeout=600)
                except subprocess.TimeoutExpired:
                    process.kill()
                    raise
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ProductError(_failure("PRODUCT_UNAVAILABLE", f"{' '.join(arguments[:2])}: {exc}")) from exc
        finally:
            self._end(cost)
        if process.returncode == -signal.SIGKILL:
            raise ProductError(_failure("OUT_OF_MEMORY", f"{' '.join(arguments[:2])}: the IDE ran out of memory on "
                                                         "this read; open it again to retry"))
        try:
            value = _refusal(stderr) if process.returncode else json.loads(stdout)
        except ValueError:
            value = None
        if process.returncode or not isinstance(value, dict):
            text = (stderr or stdout).strip()[-500:]
            raise ProductError(value if isinstance(value, dict)
                               else _failure("PRODUCT_FAILED", f"{' '.join(arguments[:2])}: {text}"))
        return value

    def commit(self, ref: str | None = None) -> str:
        """The full commit hash of `ref` (default: the research head)."""
        at = [f"--at={ref}"] if ref else []
        return self.run("ledger", "sql", f"--ledger={self.ledger}", *at, "SELECT 1")["ledger_commit"]

    def follows(self, older: str, newer: str) -> bool:
        """Whether `newer` is `older` or a commit after it (both full hashes): false when the history was replaced. The
        log at `newer` is its ancestry (`ledger sql` reads at a detached commit, where DOLT_MERGE_BASE is refused)."""
        query = f"SELECT commit_hash FROM dolt_log WHERE commit_hash = '{older}'"
        return self.run("ledger", "sql", f"--ledger={self.ledger}", f"--at={newer}", query)["rows"] == [[older]]

    def service(self) -> dict:
        return self.run("ledger", "service", "status", f"--ledger={self.ledger}")

    def lines(self, commit: str) -> dict:
        return self.run("line", "list", "--all", "--full", f"--ledger={self.ledger}", f"--at={commit}")

    def history(self, commit: str, market: bytes) -> dict:
        """Every line's closing history test (the History page's heatmap) as `research history` reads it (`market` keys it)."""
        return self.run("research", "history", "--holdout", f"--ledger={self.ledger}", f"--at={commit}", *self.markets)

    def market_state(self) -> dict:  # None without a market: `research history` refuses on its own when it needs one
        with contextlib.suppress(ProductError):
            return self.run("market", "state", *self.markets)
        return {"market_day": None}

    def readings(self, commit: str) -> dict:
        """Every line with its recommendation as its graph's summary reads it, without drawing a graph (the phone)."""
        return self.run("line", "list", "--all", "--readings", f"--ledger={self.ledger}", f"--at={commit}")

    def graph(self, commit: str, line: str | None, since: str | None) -> dict:
        options = [f"--line={line}"] if line else []
        options += [f"--since={since}"] if since else []
        # One worker: a served graph's reads run inside the container's CPU cap, where more workers add only CPU.
        return self.run("research", "graph", "--holdout", f"--ledger={self.ledger}", f"--at={commit}", "--without-comparisons", "--without-counts", "--workers=1", *options)

    def counts(self, line: str, commit: str) -> dict:
        """A line's trial counts, read for each graph served: the graph above leaves them out, so what they refuse is here."""
        return self.run("research", "counts", f"--ledger={self.ledger}", f"--line={line}", f"--at={commit}")

    def comparison(self, registration: int, trial_id: int, commit: str) -> dict:
        """One version's comparison, computed when the page opens it: the graph above leaves it out."""
        return self.run("research", "comparison", f"--ledger={self.ledger}", f"--registration={registration}",
                        f"--trial-id={trial_id}", f"--at={commit}")

    def state(self, line: str, commit: str) -> dict:
        """A line's gates and review readings, read when the page opens its menu: a due change of approach reads the
        line's latest comparisons, which the graph above leaves out."""
        found = self.run("research", "state", f"--ledger={self.ledger}", f"--line={line}", f"--at={commit}", "--without-image")
        return {key: found.get(key) for key in STATE_KEYS}

    def testing(self, line: str, commit: str) -> dict:
        """A line's multiple-testing reading with its runs' deflated Sharpe ranges, read when a page shows a backtest:
        they move with every overlapping trial until the line closes, so neither a run's report nor the graph carries them."""
        return self.run("research", "multiple-testing", f"--ledger={self.ledger}", f"--line={line}", f"--at={commit}")

    def unchanged(self, line: str, since: str, commit: str) -> dict:
        return self.run("research", "unchanged", f"--ledger={self.ledger}", f"--line={line}", f"--since={since}", f"--at={commit}")

    def trial(self, trial_id: int, commit: str) -> dict:
        """A sealed trial's report with its drill-down tables, as the product gives or refuses it."""
        return self.run("replay", "report", f"--ledger={self.ledger}", f"--trial-id={trial_id}", f"--at={commit}", "--tables")

    def bars(self, symbol: str, start: str, end: str, market_day: str) -> dict:
        """A contract's daily LAST bars from UTC day `start` to `end` (left out) at a market day, all inline."""
        days = (date.fromisoformat(end) - date.fromisoformat(start)).days
        return self.run("market", "bars", *self.markets, f"--market-day={market_day}", f"--symbol={symbol}", "--timeframe=1d", "--price-type=LAST",
                        f"--start={start}T00:00:00Z", f"--end={end}T00:00:00Z", f"--limit={days}")

    def local(self, day: str) -> dict:
        """The contracts the market directory holds bars of, for the Market page's marks: `market coverage` of the
        universe members of UTC day `day`'s month, over that day's first minute (the window only picks the members;
        each contract's first and last held LAST bar is its `listing_delisting.data_bounds_proxy`, whatever the
        window), as {market_day, contracts: [{symbol, first_open_ms, last_open_ms}]}, a contract with no bar left out."""
        found = self.run("market", "coverage", *self.markets, f"--start={day}T00:00:00Z", f"--end={day}T00:01:00Z")
        held = [(row["symbol"], row["listing_delisting"]["data_bounds_proxy"]["last"]) for row in found["coverage"]]
        return {"market_day": found["market_day"],
                "contracts": [{"symbol": symbol, **bounds} for symbol, bounds in held if bounds is not None]}


