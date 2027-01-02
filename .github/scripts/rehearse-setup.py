"""Rehearse installing and upgrading Atelier on a throwaway Docker host, as an Agent does it: every step goes through the
entry container's tools over standard input and output, on real Docker, with real images, a real ledger and a real
Paper run. rehearse-host.sh prepares the host; .github/workflows/rehearse-setup.yml runs one case per runner.

Usage: python3 .github/scripts/rehearse-setup.py CASE DIRECTORY   (CASE: a key of CASES)

Each check is a line of DIRECTORY/logs/checks.md, a failed one fails the run; DIRECTORY/logs keeps every call and answer.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
import selectors
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

ROOT = Path(__file__).resolve().parents[2]
DATA = Path.home() / ".local/share/trade"
OWNER = {"data": str(DATA), "uid": os.getuid(), "gid": os.getgid()}
PROJECT = "label=com.docker.compose.project=atelier"
PAGE = "http://127.0.0.1:8765"
TABLES = ("candidate", "research_line", "research_registration", "trial", "trial_capture", "run", "source_review",
          "evidence", "judgment")
CASE, DIRECTORY = sys.argv[1], Path(sys.argv[2])
LOGS = DIRECTORY / "logs"
STARTED = time.monotonic()
failed: list[str] = []


def note(kind: str, value: Any) -> None:
    with (LOGS / "transcript.jsonl").open("a") as file:
        file.write(json.dumps({"at": round(time.monotonic() - STARTED, 1), "kind": kind, "value": value},
                              ensure_ascii=False, default=str) + "\n")


def say(text: str) -> None:
    print(f"[{time.monotonic() - STARTED:6.0f} s] {text}", flush=True)


def check(what: str, passed: bool, detail: Any = "") -> bool:
    shown = str(detail).replace("|", "\\|").replace("\n", " ")[:600]
    say(f"{'ok  ' if passed else 'FAIL'} {what}: {shown}")
    with (LOGS / "checks.md").open("a") as file:
        file.write(f"| {'ok' if passed else '**FAIL**'} | {what} | {shown} |\n")
    if not passed:
        failed.append(what)
    return passed


def docker(*args: str, check: bool = True) -> str:
    done = subprocess.run(["docker", *args], check=False, capture_output=True, text=True)
    if check and done.returncode:
        raise RuntimeError(f"docker {' '.join(args)[:300]}: {done.stderr.strip()}")
    return done.stdout.strip()


def until(what: str, read: Callable[[], Any], seconds: float, every: float = 2) -> Any:
    end = time.monotonic() + seconds
    while True:
        if value := read():
            return value
        if time.monotonic() > end:
            raise RuntimeError(f"waited {seconds:.0f} s for {what}")
        time.sleep(every)


def listed(*names: str) -> None:
    """The release list the entry reads from now on."""
    releases = json.loads((DIRECTORY / "releases.json").read_text())
    (DIRECTORY / "list.json").write_text(json.dumps({"releases": [releases[name] for name in names]}))


RELEASES = json.loads((DIRECTORY / "releases.json").read_text())
OLD, NEW = RELEASES["old"]["version"], RELEASES["new"]["version"]


class Agent:
    """One Agent session: the entry container started as the plugin starts it (deploy/atelier/), and its tools. Its
    only difference is the rehearsal's certificate, for the release list."""

    def __init__(self, entry: str):
        image = (DIRECTORY / f"entry-{entry}").read_text().strip()
        self.name = f"{entry} entry"
        self.process = subprocess.Popen(
            ["docker", "run", "-i", "--rm", "--volume", "/var/run/docker.sock:/var/run/docker.sock",
             "--volume", f"{DIRECTORY}/ca.crt:/ca.crt:ro", "--env", "SSL_CERT_FILE=/ca.crt", image],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=(LOGS / "entry.stderr").open("ab"))
        self.count, self.pending = 0, b""
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "rehearsal", "version": "0"}}, 180)
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def send(self, message: dict) -> None:
        assert self.process.stdin
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        self.process.stdin.flush()

    def request(self, method: str, params: dict, seconds: float = 90) -> dict:
        self.count += 1
        self.send({"jsonrpc": "2.0", "id": self.count, "method": method, "params": params})
        assert self.process.stdout
        end = time.monotonic() + seconds
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            while True:
                while b"\n" not in self.pending:
                    if not selector.select(max(end - time.monotonic(), 0)):
                        raise RuntimeError(f"{self.name}: no answer to {method} in {seconds:.0f} s")
                    if not (data := os.read(self.process.stdout.fileno(), 1 << 16)):
                        raise RuntimeError(f"{self.name} ended")
                    self.pending += data
                line, _, self.pending = self.pending.partition(b"\n")
                message = json.loads(line)
                if message.get("id") == self.count and "method" not in message:
                    return message

    def call(self, tool: str, **arguments: Any) -> tuple[dict, bool]:
        """(the tool's answer, whether it is an error)."""
        answer = self.request("tools/call", {"name": tool, "arguments": arguments})
        if "error" in answer:
            value, error = {"code": "PROTOCOL", "message": str(answer["error"])}, True
        else:
            result = answer["result"]
            value = result.get("structuredContent") or json.loads(result["content"][0]["text"])
            error = bool(result.get("isError"))
        note(f"{self.name}: {tool} {json.dumps(arguments)[:300]}", {"error": error, "answer": value})
        return value, error

    def ok(self, tool: str, **arguments: Any) -> dict:
        value, error = self.call(tool, **arguments)
        if error or value.get("code"):
            raise RuntimeError(f"{tool} refused: {json.dumps(value)[:1500]}")
        return value

    def submit(self, tool: str, **arguments: Any) -> str:
        return self.ok(tool, **arguments)["task_id"]

    def result(self, task: str, seconds: float = 1500) -> dict:
        until(f"task {task}", lambda: self.ok("task_status", task_id=task, wait_seconds=30)["state"] == "finished",
              seconds, 0)
        return self.ok("task_result", task_id=task)

    def run(self, tool: str, **arguments: Any) -> dict:
        return self.result(self.submit(tool, **arguments))

    def close(self) -> None:
        assert self.process.stdin
        self.process.stdin.close()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.process.wait(timeout=30)
        self.process.kill()

    # -- the steps an Agent takes ---------------------------------------------------------------------------------

    def prepare(self, tool: str = "prepare", **arguments: Any) -> dict:
        """Call `prepare` until it gives its outcome (or a refusal of its own), as its answers say."""
        started = time.monotonic()
        while True:
            answer, _ = self.call(tool, **arguments)
            if answer.get("state") not in ("starting", "running"):
                say(f"{self.name}: {tool} {arguments and 'with data' or ''} -> {answer.get('state', '')} "
                    f"{answer.get('code') or ''} {answer.get('message')} ({time.monotonic() - started:.0f} s)")
                return answer
            time.sleep(3)

    def ready(self, version: str, seconds: float) -> dict:
        """`status` until the services of `version` can research; its last answer."""
        last: dict = {}

        def read() -> bool:
            nonlocal last
            last = self.call("status")[0]
            return last.get("services") == version and last.get("research") == "ready"
        with contextlib.suppress(RuntimeError):
            until("research", read, seconds, 5)
        return last

    def sql(self, query: str) -> list[list]:
        return self.ok("ledger_sql", query=query)["rows"]

    def rows(self) -> dict[str, int]:
        return {table: int(self.sql(f"SELECT COUNT(*) FROM {table}")[0][0]) for table in TABLES}


# -- the world the services work on ---------------------------------------------------------------------------------

STRATEGY = '''
    def on_start(self):
        self.subscribe_bars(BarType.from_str(f"{self.instrument_id}-1-MINUTE-LAST-EXTERNAL"))

    def on_bar(self, bar):
        """Buy once and hold: a run whose position an upgrade must not touch."""
        if bar.ts_event < self.trade_start_ns or self.cache.orders(instrument_id=self.instrument_id):
            return
        self.submit_order(self.order_factory.limit(self.instrument_id, OrderSide.BUY, self.order_quantity("0.010"),
                                                   bar.close))

    def on_position_opened(self, event):
        position = self.cache.position(event.position_id)
        trigger = self.cache.instrument(self.instrument_id).make_price(round(position.avg_px_open * 0.95))
        self.submit_order(self.order_factory.stop_market(self.instrument_id, OrderSide.SELL, position.quantity, trigger,
                                                         reduce_only=True), position_id=position.id)
'''
MARKET = '''
import datetime as dt, json, sys
import numpy as np
from tests.market.directory import seed
root, first, last, today = sys.argv[1], *map(dt.date.fromisoformat, sys.argv[2:])
MINUTE, DAY = 60_000, 86_400_000
NAMES = ("BTCUSDT", "ETHUSDT")  # the second no longer trades on the venue (rehearse-host.py)
ms = lambda day: (day - dt.date(1970, 1, 1)).days * DAY
def bars(start, end, price, every=1):
    i = np.arange(0, (ms(end) - ms(start)) // MINUTE, every)
    count = len(i)
    value = ((price + (i % 997) / 10) * 10**8).round().astype(np.int64)
    columns = {"ts_open": ms(start) + i * MINUTE, **{name: value for name in ("open", "high", "low", "close")}}
    volume = {"LAST": np.full(count, 1_500_000, np.int64), "MARK": np.zeros(count, np.int64)}
    return {(name, kind): {**columns, "volume": volume[kind]} for name in NAMES for kind in volume}
def funding(start, end):
    return {name: [(at, "0.0001") for at in range(ms(start), ms(end), 8 * 3_600_000)] for name in NAMES}
months, month = [], first
while month <= today + dt.timedelta(days=32):
    months += [(month, name) for name in NAMES]
    month = (month + dt.timedelta(days=32)).replace(day=1)
terms = [(name, {"price_increment": "0.10", "size_increment": "0.001"}) for name in NAMES]
near = today - dt.timedelta(days=4)
seed({"root": root}, month="", through=last.isoformat(), terms=terms, bars=bars(first, last, 30000), funding=funding(first, last),
     members=[item for item in months if item[0] <= today])
# An hourly minute between them: the product reads days without a trade as a contract halted and listed again.
seed({"root": root}, month="", through=near.isoformat(), terms=[], bars=bars(last, near, 30000, 60), funding=funding(last, near))
print(seed({"root": root}, month="", through=today.isoformat(), terms=[], bars=bars(near, today, 100000), funding=funding(near, today)))
'''


def quarters() -> tuple[dt.date, dt.date, dt.date]:
    """The development year a line opened today gets when its contract is covered for twelve quarters (ledger/lines.py
    development_period), and today."""
    today = dt.datetime.now(dt.UTC).date()
    end = dt.date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)
    return end.replace(year=end.year - 3), end.replace(year=end.year - 2), today


def market(release: str) -> None:
    """Fixed minutes of two contracts in the market directory, written by the installed release's own code: the development
    year and the last days, which Paper's start replays. market-import has no range, so it writes nothing."""
    first, last, today = quarters()
    say(docker("run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}", "--env", "TRADE_LOCKS=/tmp/locks", "--env", "HOME=/tmp",
               "--volume", f"{DATA}/market:{DATA}/market", "--volume", f"{ROOT}/tests:/opt/trade/tests:ro",
               "--entrypoint", "python", RELEASES[release]["TRADE_SERVICE_IMAGE"], "-c", MARKET, f"{DATA}/market",
               *(day.isoformat() for day in (first, last, today))))


def replay_runtime(release: str) -> str:
    return docker("run", "--rm", "--entrypoint", "cat", RELEASES[release]["TRADE_SERVICE_IMAGE"], "/etc/trade/replay-runtime")


def reviewed(agent: Agent, release: str, name: str, *line: str, candidate: str = "rehearsal@1") -> int:
    """The candidate's precheck on the release's runtime and its passed review: the review's id."""
    first, _, _ = quarters()
    window = ["--symbols", "BTCUSDT", "--start", f"{first + dt.timedelta(days=1)}T00:00:00Z", "--trade-start",
              f"{first + dt.timedelta(days=2)}T00:00:00Z", "--end", f"{first + dt.timedelta(days=4)}T00:00:00Z"]
    precheck = agent.run("replay_precheck", market_day="head", candidate=candidate, output=f"precheck-{name}",
                         runner=window, **({"line": line[0]} if line else {}))
    if precheck["status"] != "passed":
        raise RuntimeError(f"precheck: {json.dumps(precheck)[:1500]}")
    (DATA / "workspace/items.json").write_text(json.dumps(
        {item: {"status": "passed", "note": "the rehearsal's precheck"} for item in ("api", "causal", "activity", "readiness")}))
    brief = DATA / f"workspace/precheck-{name}/review/brief.md"  # a release before #4061 writes none and asks no code
    code = {"brief_code": re.findall(r"brief_code=([0-9a-f]+)", brief.read_text())[0]} if brief.exists() else {}
    return agent.run("source_review", candidate=candidate, runtime=replay_runtime(release), **code,
                     trial_id=precheck["trial_id"], verdict="passed", items="items.json", reviewer="rehearsal")["review_id"]


def seeded(agent: Agent, release: str) -> int:
    """A candidate, its reviewed precheck and an open line in the ledger; the review's id."""
    if not (DATA / "market" / "universe_month").exists():  # a new line's ledger keeps the market of the one before
        market(release)
    shutil.rmtree(DATA / "workspace/candidate", ignore_errors=True)
    agent.ok("candidate_new", output="candidate", strategy_id="rehearsal")
    made = DATA / "workspace/candidate/strategy.py"
    text = made.read_text().replace("<stance> | <reason> | <source label>", "default | the rehearsal's rule | implementer")
    text = text.replace("from nautilus_trader.model import BarType, Position",
                        "from nautilus_trader.model import BarType, OrderSide, Position")
    text = text.replace("\n    def on_save(self):", STRATEGY + "\n    def on_save(self):", 1)
    made.write_text(text)
    agent.ok("candidate_publish", file="candidate/strategy.py", strategy_id="rehearsal", entry_class="Strategy1",
             description="the rehearsal's strategy")
    review = reviewed(agent, release, release)
    line = agent.ok("line_select", start="rehearsal@1", slug="rehearsal")
    check("a line is open on the ledger", line["created"], line["window"])
    return review


def researched(agent: Agent, release: str) -> int:
    """A registered and sealed research replay in the ledger, its precheck, review and line; the registration."""
    registration = registered(agent, seeded(agent, release))
    ran = agent.result(replay(agent, registration))
    check(f"registration and a research replay pass on {RELEASES[release]['version']}", ran["status"] == "passed",
          {key: ran.get(key) for key in ("trial_id", "status", "image_ref")})
    (DATA / "workspace/interpretation.md").write_text("The rehearsal's rule bought once and held.")
    [takes] = [tool["inputSchema"]["properties"] for tool in agent.request("tools/list", {})["result"]["tools"]
               if tool["name"] == "judgment_add"]
    subject = "subject" if "subject" in takes else "subjects"  # 0.10.0 names it so (#7099)
    agent.ok("judgment_add", kind="interpretation", line="rehearsal", based_on=ran["ledger_commit"], body="interpretation.md",
             **{subject: [f"role=about,trial={ran['trial_id']}"]})
    return registration


def registered(agent: Agent, review: int, retry_of: int | None = None, candidate: str = "rehearsal@1") -> int:
    first, last, _ = quarters()
    outcomes = dict.fromkeys(("improved", "not_significant", "loss"), "The rehearsal goes on.")
    body = {"prediction": {"mechanism": [], "outcomes": outcomes}, "control_trial_id": None, "sources": [], "comparison": None,
            "rationale": {"external": "", "local": "", "conjecture": "None: a rehearsal of the setup."},
            "grid": [candidate], "prechecks": {candidate: review},
            **({"retry_of": retry_of} if retry_of else {})}
    (DATA / "workspace/body.json").write_text(json.dumps(body))
    return agent.run("registration_add", body="body.json", line="rehearsal", runner=[
        "--symbols", "BTCUSDT", "--start", f"{first}T00:00:00Z", "--end", f"{last}T00:00:00Z"])["registration_id"]


def replay(agent: Agent, registration: int, candidate: str = "rehearsal@1") -> str:
    first, last, _ = quarters()
    return agent.submit("replay_run", candidate=candidate, registration=registration, runner=[
        "--symbols", "BTCUSDT", "--start", f"{first}T00:00:00Z", "--end", f"{last}T00:00:00Z"])


def researches(agent: Agent, release: str, before: int) -> None:
    """Research runs on `release`, what the entry holds back while the services are behind: registration `before` is
    retried on its replay image and replayed. A release that kept the image refuses that retry, for the run passed, so
    a new candidate is registered instead."""
    what = f"registration and a research replay pass on {RELEASES[release]['version']}"
    with noted(what):
        candidate, retry_of = "rehearsal@1", before
        [[image, review]] = agent.sql("SELECT r.image_ref, g.source_review_id FROM research_registration r JOIN "
                                      f"registration_grid_point g USING (registration_id) WHERE registration_id = {before}")
        if image == replay_runtime(release):
            try:
                answer = f"registration {registered(agent, int(review), before)}"
            except RuntimeError as error:
                answer = str(error)
            check("on the same replay image a retry of the passed run is refused", '"code": "RETRY_NOT_ALLOWED"' in answer, answer)
            made = DATA / "workspace/candidate/strategy.py"
            made.write_text(made.read_text().replace("avg_px_open * 0.95", "avg_px_open * 0.94"))
            candidate, retry_of = agent.ok("candidate_publish", file="candidate/strategy.py", strategy_id="rehearsal",
                                           entry_class="Strategy1", description="the rehearsal's strategy, a wider stop")["candidate"], None
        review = reviewed(agent, release, f"after-{release}", "rehearsal", candidate=candidate)
        ran = agent.result(replay(agent, registered(agent, review, retry_of, candidate), candidate))
        check(what, ran["status"] == "passed", {"candidate": candidate, "retry_of": retry_of,
                                                **{key: ran.get(key) for key in ("trial_id", "status", "image_ref")}})


@contextlib.contextmanager
def noted(what: str):
    """A step whose failure is one failed check, not the end of the case."""
    try:
        yield
    except (RuntimeError, OSError, KeyError, ValueError) as error:
        check(what, False, f"{type(error).__name__}: {error}")


# -- Paper, as the user's page starts and stops it --------------------------------------------------------------------

def page(path: str, body: dict | None = None) -> dict:
    token = ""
    if body is not None:
        with urllib.request.urlopen(f"{PAGE}/", timeout=30) as response:
            token = re.search(r'name="trade-paper-token" content="([^"]+)"', response.read().decode()).group(1)  # type: ignore[union-attr]
    request = urllib.request.Request(f"{PAGE}{path}", None if body is None else json.dumps(body).encode(), {
        "Content-Type": "application/json", "Sec-Fetch-Site": "same-origin", "X-Trade-Paper-Token": token})
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            answer = json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"{path}: HTTP {error.code} {error.read().decode(errors='replace')[:1500]}") from error
    note(f"page {path}", answer)
    return answer


class Paper:
    """One Paper run: its containers and its journal."""

    id = 0  # 0: it did not start, a failed check already; the case goes on without it
    answer: dict = {}

    def __init__(self, agent: Agent, **scope: Any) -> None:
        try:
            self.answer = page("/api/paper/runs", {"candidate": "rehearsal@1", **(scope or {"symbols": ["BTCUSDT"]})})
            self.id = self.answer["paper_id"]
        except RuntimeError as error:
            check("a Paper run starts", False, error)
            return
        self.journal = next((DATA / "dolt/paper").glob(f"*/{self.id}")) / "out/events.jsonl"
        self.runner = docker("ps", "--filter", f"label=trade.paper.id={self.id}", "--filter", "label=trade.paper.role=runner",
                             "--format", "{{.Names}}")
        for role in ("runner", "egress"):  # followed: an ended run leaves no container
            subprocess.Popen(["docker", "logs", "--follow", "--timestamps", self.runner.removesuffix("runner") + role],
                             stdout=(LOGS / f"paper-{self.id}-{role}.log").open("w"), stderr=subprocess.STDOUT)
        until("the Paper run's position", self.holds, 300)
        self.before = self.state()
        check("a Paper run is open and holds a position", True, self.before)

    def holds(self) -> bool:
        """Whether it has a position; its journal is kept meanwhile, for an ended run leaves none."""
        with contextlib.suppress(OSError):
            (LOGS / f"paper-{self.id}-events.jsonl").write_bytes(self.journal.read_bytes())
        sealed = next((run for run in page("/api/paper/runs")["runs"] if run["paper_id"] == self.id and run["state"] == "sealed"),
                      None)
        if sealed:
            raise RuntimeError(f"the Paper run ended: {json.dumps(sealed)[:3000]}")
        return bool(self.kinds().get("position"))

    def lines(self) -> list[dict]:
        found = []
        with contextlib.suppress(FileNotFoundError):
            for line in self.journal.read_text().splitlines():
                with contextlib.suppress(ValueError):
                    found.append(json.loads(line))
        return found

    def kinds(self) -> dict[str, int]:
        count: dict[str, int] = {}
        for line in self.lines():
            count[line["kind"]] = count.get(line["kind"], 0) + 1
        return count

    def state(self) -> dict:
        identity = docker("inspect", "--format", "{{.Id}} {{.State.StartedAt}} {{.State.Status}}", self.runner, check=False)
        kinds = self.kinds()
        return {"container": identity[:12], "started": " ".join(identity.split()[1:]), "bars": kinds.get("bar", 0),
                "resumed": kinds.get("resumed", 0), "gaps": kinds.get("data_gap", 0)}

    def went_on(self, moment: str) -> None:
        """The same container ran throughout, its journal has no gap and grows, and the page lists it as running."""
        if not self.id:
            return
        bars = self.state()["bars"]
        with contextlib.suppress(RuntimeError):
            until("another bar", lambda: self.state()["bars"] > bars, 130, 5)
        now, before = self.state(), self.before
        listed = next((run for run in page("/api/paper/runs")["runs"] if run["paper_id"] == self.id), {})
        same = all(now[key] == before[key] for key in ("container", "started", "resumed", "gaps"))
        check(f"the Paper run went on {moment}", same and now["bars"] > bars and listed.get("state") == "running",
              {**now, "listed": listed.get("state")})

    def stops(self) -> None:
        if not self.id:
            return
        with noted("the Paper run stops and is sealed on request"):
            page(f"/api/paper/runs/{self.id}/stop", {})
            sealed = until("the seal", lambda: next((run for run in page("/api/paper/runs")["runs"]
                                                     if run["paper_id"] == self.id and run["state"] == "sealed"), None), 300)
            check("the Paper run stops and is sealed on request", (sealed.get("seal") or {}).get("status") == "complete",
                  sealed.get("seal"))


# -- the installation -------------------------------------------------------------------------------------------------

def installed() -> str:
    return json.loads((DATA / "deploy/current/release.json").read_text())["version"]


def services(states: bool = False) -> dict[str, str]:
    shown = docker("ps", "-a", "--filter", PROJECT, "--format",
                   '{{.Label "com.docker.compose.service"}} ' + ("{{.State}}" if states else "{{.Image}}"))
    return dict(line.split(" ", 1) for line in shown.splitlines())


def install(agent: Agent, version: str) -> None:
    DATA.mkdir(parents=True)
    started = time.monotonic()
    answer, _ = agent.call("status")
    check("before an install `status` says what to call", answer["services"] is None and "check_environment" in
          json.dumps(answer.get("services_refusal")), answer.get("services_refusal", {}).get("message"))
    answer = agent.prepare("check_environment", **OWNER)
    check("`check_environment` plans a first install", (answer.get("state"), answer.get("message")) == ("done", "first"),
          answer.get("message"))
    check("`check_environment` changed nothing", not any(DATA.iterdir()) and not services(), list(DATA.iterdir()))
    answer = agent.prepare(**OWNER)
    if not check(f"`prepare` installs {version}", (answer.get("state"), answer.get("message"), installed() if answer.get(
            "state") == "done" else None) == ("done", "first", version), answer.get("message")):
        raise RuntimeError("not installed")
    status = agent.ready(version, 120)
    check("after it research is ready", status.get("research") == "ready",
          f"services {status.get('services')}, {time.monotonic() - started:.0f} s from an empty host")


def upgraded(agent: Agent, rows: dict[str, int], paper: Paper, before: int, how: str) -> None:
    """What an upgrade must leave: the new version in use, every ledger row, the Paper run, research allowed."""
    status = agent.ready(NEW, 180)
    with contextlib.suppress(RuntimeError):  # the services answer before the move's last step records the release
        until(f"{NEW} to be recorded", lambda: installed() == NEW, 180)
    recorded = installed()
    check(f"research is ready on {NEW} after {how}", status.get("research") == "ready" and recorded == NEW,
          {"recorded": recorded, **{key: status.get(key) for key in ("services", "research", "upgrade_refusal",
                                                                     "services_refusal")}})
    states = services(states=True)
    check("every service runs", set(states.values()) == {"running"}, states)
    now = agent.rows()
    check("the ledger kept its rows", now == rows, now)
    paper.went_on(f"through {how}")
    researches(agent, "new", before)


class Availability:
    """How long the IDE's page did not answer while something moved it."""

    def __enter__(self) -> Self:
        self.ended, self.down, self.answered = threading.Event(), 0.0, True
        self.thread = threading.Thread(target=self._watch, daemon=True)
        self.thread.start()
        return self

    def _watch(self) -> None:
        while not self.ended.is_set():
            at = time.monotonic()
            try:
                urllib.request.urlopen(f"{PAGE}/api/about", timeout=5).close()
            except OSError:
                self.ended.wait(0.5)
                self.down += time.monotonic() - at
            else:
                self.ended.wait(0.5)

    def __exit__(self, *_: object) -> None:
        self.ended.set()
        self.thread.join()


# -- the cases ----------------------------------------------------------------------------------------------------------

def begun() -> tuple[int, Paper, dict[str, int]]:
    """The released version installed, with research in its ledger and an open Paper run, and the new one listed: the
    registration, the run and the ledger's rows."""
    listed("old")
    agent = Agent("old")
    install(agent, OLD)
    before = researched(agent, "old")
    paper = Paper(agent)
    rows = agent.rows()
    agent.close()
    listed("old", "new")
    return before, paper, rows


def upgrade() -> None:
    """1 and 2: install the released version, then an open session moves it by itself, a Paper run open."""
    before, paper, rows = begun()
    # A session with the plugin the user has: the released entry, whose status reads the list and whose watch upgrades.
    agent, started = Agent("old"), time.monotonic()
    status, _ = agent.call("status")
    while "release_refusal" in status and time.monotonic() - started < 30:
        status, _ = agent.call("status")
    check("`status` says a newer release is out", (status.get("services"), status.get("newest_in_line")) == (OLD, NEW), status)
    refused, _ = agent.call("replay_run", candidate="rehearsal@1", registration=1)
    check("research writes wait for the upgrade", refused.get("code") in ("UPGRADE_REQUIRED", "UPGRADING"), refused.get("code"))
    with Availability() as page_:
        status = agent.ready(NEW, 900)
    say(f"upgraded in {time.monotonic() - started:.0f} s; the page did not answer for about {page_.down:.0f} s")
    upgraded(agent, rows, paper, before, f"the session's own upgrade ({time.monotonic() - started:.0f} s, page away {page_.down:.0f} s)")
    agent.close()
    agent = Agent("new")  # the plugin updated later
    again = agent.prepare()
    check("`prepare` again changes nothing", (again.get("state"), again.get("message")) == ("done", "same"), again.get("message"))
    agent.close()
    paper.stops()
    with noted("a new Paper run starts on the new release"):
        agent = Agent("new")
        paper = Paper(agent, universe="pool")
        check("a pool start leaves out the contract Binance no longer trades",
              (paper.answer.get("symbols"), paper.answer.get("not_trading")) == (["BTCUSDT"], {"ETHUSDT": "SETTLING"}), paper.answer)
        paper.stops()
        agent.close()


def cutover() -> None:
    """1, for a version of a later line: nothing moves until the user confirms on the page, then the services and the
    ledger move, the open Paper run is ended and sealed in the archive, and research starts on the new ledger."""
    _, paper, _ = begun()
    agent = Agent("new")
    answer = agent.prepare()
    waits = (agent.call("status")[0].get("upgrade_refusal") or {}).get("code")
    check("a later line waits for the user", (answer.get("message"), waits, installed()) == ("same", "CONFIRM_IN_IDE", OLD),
          [answer.get("message"), waits])
    paper.went_on("until the user confirms")
    page("/api/setup/cutover", {"version": NEW})
    started = time.monotonic()
    answer = agent.prepare()
    check(f"`prepare` moves the confirmed deployment to {NEW}", (answer.get("state"), installed()) == ("done", NEW), answer)
    status = agent.ready(NEW, 180)
    check(f"research is ready on {NEW} ({time.monotonic() - started:.0f} s)", status.get("research") == "ready", status)
    states = services(states=True)
    check("every service runs", set(states.values()) == {"running"}, states)
    left = [docker(*kind, "--format", "{{.Name}}" if kind[0] != "ps" else "{{.Names}}").split()
            for kind in (("ps", "-a"), ("volume", "ls"), ("network", "ls"))]
    earlier = [name for names in left for name in names if name.startswith("trade-ide")]
    check("nothing of the name before 0.10 is left", not earlier, earlier)
    check("the Paper run has no container", not docker("ps", "-aq", "--filter", "label=trade.paper.role"))
    archived = subprocess.run(["sudo", "find", str(DATA / "archive"), "-mindepth", "1", "-maxdepth", "2", "-printf", "%P\n"],
                              check=True, capture_output=True, text=True).stdout.split()  # it is root's alone
    check("the earlier ledger is archived once", [Path(name).name for name in archived].count("trade-dolt-data.tgz") == 1 and
          sum("/" not in name for name in archived) == 1, archived)
    check("the new ledger is empty", not any(agent.rows().values()), agent.rows())
    with noted(f"research and Paper start on {NEW}"):
        researched(agent, "new")
        Paper(agent).stops()
    agent.close()


def killed(agent: Agent, moment: str, reached: Callable[[str], bool]) -> bool:
    """Start `prepare` and kill the setup container once `reached` its log; whether that happened before it ended."""
    answer, _ = agent.call("prepare")
    if answer.get("code") == "SETUP_FAILED":  # the outcome of the one killed before is said once
        answer, _ = agent.call("prepare")
    while answer.get("state") in ("starting", "running"):
        if reached(docker("logs", "trade-setup", check=False)):
            hit = subprocess.run(["docker", "kill", "trade-setup"], check=False, capture_output=True).returncode == 0
            (LOGS / f"killed-{moment}.log").write_text(docker("logs", "trade-setup", check=False) + "\n" + json.dumps(services()))
            say(f"killed {moment}: {services(states=True)}")
            return hit
        time.sleep(0.2)
        if docker("inspect", "--format", "{{.State.Status}}", "trade-setup", check=False) == "exited":
            break
    return False


def interrupted() -> None:
    """3: the upgrade killed at three moments, `prepare` again after each."""
    before, paper, rows = begun()
    moments: dict[str, Callable[[str], bool]] = {
        "while it pulls": lambda log: '"step": "pull"' in log,
        "as it starts the services": lambda log: '"step": "start"' in log,
        "once the ledger is replaced": lambda log: docker("inspect", "--format", "{{.Config.Image}}", "atelier-ledger",
                                                          check=False) == RELEASES["new"]["TRADE_SERVICE_IMAGE"]}
    for moment, reached in moments.items():
        agent = Agent("new")
        with noted(f"the upgrade is killed {moment}"):
            hit = killed(agent, moment.replace(" ", "-"), reached)
            check(f"the upgrade is killed {moment}", hit, services(states=True))
            said, _ = agent.call("status")
            say(f"status then: {json.dumps(said)[:900]}")
        agent.close()
    agent = Agent("new")
    answer = agent.prepare()
    if answer.get("state") != "done":  # the outcome of the killed one is said once, and the next call starts again
        check("a killed upgrade's outcome is said once", answer.get("code") == "SETUP_FAILED", answer.get("message"))
        answer = agent.prepare()
    if answer.get("code") == "USAGE_ERROR":  # the services do not answer: it asks for the directory it names
        check("with the services down `prepare` names the directory", str(DATA) in json.dumps(answer), answer.get("next_actions"))
        answer = agent.prepare(**OWNER)
    check("`prepare` finishes the upgrade", (answer.get("state"), installed()) == ("done", NEW), answer)
    upgraded(agent, rows, paper, before, "the finished upgrade")
    agent.close()


def stopped(what: str) -> None:
    ids = docker("ps", "-q", "--filter", PROJECT).split()
    docker("stop", *ids)
    say(f"stopped {len(ids)} services {what}")


def down() -> None:
    """4: `prepare` with the services stopped: an update of the line listed, nothing listed, a later line listed."""
    before, paper, rows = begun()
    for what, lines in (("with an update of their line listed", ("old", "new")), ("with nothing newer listed", ("old", "new")),
                        ("with a later line listed", ("old", "new", "later"))):
        listed(*lines)
        stopped(what)
        agent = Agent("new")
        with noted(f"`prepare` starts them {what}"):
            answer = agent.prepare()
            check(f"without arguments `prepare` names the directory, {what}", answer.get("code") == "USAGE_ERROR" and
                  str(DATA) in json.dumps(answer), answer.get("next_actions"))
            answer = agent.prepare(**OWNER)
            if lines[-1] == "later":
                check("the later line is refused, and the installed one named", answer.get("code") == "CONFIRM_IN_IDE" and
                      answer.get("line") == RELEASES["new"]["line"], [answer.get("message"), answer.get("next_actions")])
                answer = agent.prepare(**OWNER)
            check(f"`prepare` starts them {what}", (answer.get("state"), installed()) == ("done", NEW), answer.get("message"))
            status = agent.call("status")[0]
            if lines[-1] == "later":
                check("the later line waits for the user in the IDE, and research runs meanwhile", status.get("research") == "ready"
                      and (status.get("upgrade_refusal") or {}).get("code") == "CONFIRM_IN_IDE", status.get("upgrade_refusal"))
            paper.went_on(f"through the services stopped and started {what}")
        agent.close()
    agent = Agent("new")
    upgraded(agent, rows, paper, before, "three stops and starts")
    agent.close()


def restart() -> None:
    """5: everything stopped and started with a research replay running, then Docker itself restarted, a Paper run open."""
    listed("old", "new")
    agent = Agent("new")
    install(agent, NEW)
    review = seeded(agent, "new")
    paper = Paper(agent)
    registration = registered(agent, review)

    def hit(what: str, act: Callable[[], None]) -> None:
        nonlocal registration, agent
        replay(agent, registration)
        until("the replay's stage", lambda: docker("ps", "-q", "--filter", "name=replay-"), 300, 0.5)
        time.sleep(3)
        trial = agent.sql("SELECT MAX(trial_id) FROM trial")[0][0]
        act()
        agent.close()
        agent = Agent("new")
        status = agent.ready(NEW, 300)
        check(f"research is ready again after {what}", status.get("research") == "ready", status.get("services_refusal"))
        query = f"SELECT outcome_kind, outcome_detail FROM trial_capture WHERE trial_id = {trial}"
        with contextlib.suppress(RuntimeError):
            until("the seal", lambda: agent.sql(query), 120, 5)
        sealed = agent.sql(query)
        check(f"the replay is sealed as interrupted after {what}", bool(sealed) and sealed[0][0] == "interrupted", sealed)
        left = docker("ps", "-a", "--filter", "name=replay-", "--format", "{{.Names}} {{.State}}")
        check(f"no replay container is left after {what}", not left, left)
        registration = registered(agent, review, registration)
        check(f"it can be registered again after {what}", True, f"registration {registration}")

    def services_stopped() -> None:
        ids = docker("ps", "-aq", "--filter", PROJECT).split()
        docker("stop", *ids, *docker("ps", "-q", "--filter", "name=replay-").split())
        docker("start", *ids)

    def docker_restarted() -> None:
        subprocess.run(["sudo", "systemctl", "restart", "docker"], check=True)
        until("Docker", lambda: docker("ps", "-q", check=False), 120)

    with noted("a replay survives every service stopped and started"):
        hit("every service stopped and started", services_stopped)
        paper.went_on("through it")
    with noted("a replay survives a restart of Docker"):
        hit("a restart of Docker", docker_restarted)
    with noted("the retry passes"):
        ran = agent.result(replay(agent, registration))
        check("the retry passes", ran["status"] == "passed", {key: ran.get(key) for key in ("trial_id", "status")})
    with noted("the Paper run is resumed after a restart of Docker"):
        found = until("the run's state", lambda: next((run for run in page("/api/paper/runs")["runs"] if run["paper_id"] == paper.id
                                                       and run["state"] in ("running", "sealed")), None), 300)
        check("the Paper run is resumed after a restart of Docker", found["state"] == "running" and
              until("the resumed line", lambda: paper.kinds().get("resumed"), 240, 5) > 0, {**paper.state(), "listed": found["state"]})
    agent.close()


CASES = {"upgrade": upgrade, "cutover": cutover, "interrupted": interrupted, "down": down, "restart": restart}


def collect() -> None:
    """Every container's log and state, and the deployment's files but its secrets."""
    for line in docker("ps", "-a", "--format", "{{.Names}}", check=False).splitlines():
        if line != "rehearsal-registry":
            with (LOGS / f"container-{line}.log").open("w") as file:
                subprocess.run(["docker", "logs", "--timestamps", line], check=False, stdout=file, stderr=subprocess.STDOUT)
    (LOGS / "ps.txt").write_text(docker("ps", "-a", "--no-trunc", check=False) + "\n" + docker("system", "df", "-v", check=False))
    subprocess.run(f"cp -r '{DATA}/deploy' '{LOGS}/deploy'; rm -f '{LOGS}/deploy/.env'; for run in '{DATA}'/dolt/paper/*/*; do "
                   f"mkdir -p '{LOGS}/paper/'$(basename $run) && cp -r $run/out/events.jsonl $run/egress $run/out/summary.json "
                   f"'{LOGS}/paper/'$(basename $run)/; done; cp '{DIRECTORY}/releases.json' '{LOGS}/'",
                   check=False, shell=True, capture_output=True)
    passwords = {found for path in DATA.glob("dolt/**/service.json") for found in
                 re.findall(r'password"\s*:\s*"([^"]+)"', path.read_text())}
    for path in (path for path in LOGS.rglob("*") if path.is_file()):
        text = path.read_bytes()
        for secret in passwords:
            if secret.encode() in text:
                failed.append(f"{path.name} holds a password")
                text = text.replace(secret.encode(), b"[password]")
                path.write_bytes(text)


def main() -> int:
    LOGS.mkdir(parents=True)
    (LOGS / "checks.md").write_text(f"### {CASE} ({os.uname().machine}): {OLD} to {NEW}\n\n| | check | seen |\n|---|---|---|\n")
    try:
        CASES[CASE]()
    except Exception as error:  # noqa: BLE001 - the case ends here; what it saw is kept
        check("the case ran to its end", False, f"{type(error).__name__}: {error}")
    finally:
        with (LOGS / "checks.md").open("a") as file:
            file.write(f"\n{(time.monotonic() - STARTED) / 60:.1f} minutes\n")
        collect()
    print("\nfailed: " + "; ".join(failed) if failed else "\nevery check passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
