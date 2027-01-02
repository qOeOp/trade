"""The Live control's daily comparison (docs/plans/live-continuous-step7b-daily-compare-20261113.zh.md).

Once an hour from 00:30 UTC, while some run has a day its record does not hold as final (`needed`), the control
starts a comparison container of its own image (`launch`), with its own memory limit, that runs `live compare-daily` (`run`): under the root's compare.lock it compares each launched run's
latest whole day, Y = min(the day it ended, yesterday), with a replay of every trading start that reaches into the
week to Y (live.compare, the replay cut at the end of Y), and keeps one summary per run in runs/<run>/compare.json.
The views show it and Telegram reports decisions the replay does not explain, the weekly measures and repeated
failures (live.notify). An execution record: nothing reaches a ledger, and the comparison never touches a run.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

from engine.config import utc_text
from engine.live_errors import LiveRefusal
from ledger import native_reports
from live import admission, runs, state
from shared import clock
from shared.errors import Refusal


DAY_NS = 86_400 * 10**9
WEEK = 7
RECORD = "compare.json"
LOCK = "compare.lock"
TMP = "compare-tmp"
HELD = "compare-held"  # each running run's segments' held replays (replay.held): <run_id>/<segment>
FORMAT = "live-compare-day-v1"
FINAL = frozenset({"done", "failed", "empty"})
SEGMENT_SECONDS = 3600  # each trading start's replay (replay.entry stops its stage containers after it)
CONTAINER_SECONDS = 6 * 3600  # the control stops a comparison container still running after this
WAKE_NS = 30 * 60 * 10**9  # after the market's daily import round (market/follow.py WAKE)
MEMORY = "2g"  # a wallet replay's or Paper comparison's child container; a daily one's grows with its runs' age (#5028)
CPUS = "1"
LISTED = 20
CONTAINER_MARK = Path("/.dockerenv")


# Records

def read_record(directory: Path) -> dict | None:
    path = directory / RECORD
    try:
        if path.is_symlink() or not path.is_file():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and value.get("format") == FORMAT else None


def write_record(root: Path, run_id: str, value: dict) -> None:
    """Replace the run's record (a temporary file renamed), under a brief shared hold of the account lock so a
    command that removes the run's directory is not raced."""
    with state.existing(root) as root:
        directory = state.directory(root, run_id)
        if directory.is_symlink() or not directory.is_dir():
            return
        state.replace(directory / RECORD, json.dumps({"format": FORMAT, **value}, sort_keys=True, default=str).encode())


# Measures of several trading starts

def combine(found: list[dict]) -> dict:
    """The measures (live.compare.measures) of several trading starts in one window as one."""
    from live import compare
    from crosscheck import comparison as shared
    def total(get) -> Decimal | None:
        values = [get(item) for item in found if get(item) is not None]
        return sum((Decimal(value) for value in values), Decimal(0)) if values else None

    paired = sum(item["fills_paired"] for item in found)
    slipped = [(item["adverse_slippage_bps"], item["fills_paired"]) for item in found
               if item["adverse_slippage_bps"] is not None]
    held = sorted(ns for item in found for ns in item["holds"]["held_ns"])
    text = shared.text

    def difference(side: str) -> str | None:
        return text(total(lambda item: item[side]["difference"]))

    def change(side: str) -> str | None:  # of every start or none, so run - replay stays the difference
        values = [item["equity_change"][side] for item in found]
        return None if None in values else text(sum((Decimal(value) for value in values), Decimal(0)))

    return {"groups": sum(item["groups"] for item in found),
            "unclear": sum(item["unclear"] for item in found), "entries_unfilled": sum(item["entries_unfilled"] for item in found),
            "partial_fills": sum(item["partial_fills"] for item in found), "fills_paired": paired,
            "fills_apart": sum(item["fills_apart"] for item in found),
            "adverse_slippage_bps": (sum(value * count for value, count in slipped) / sum(count for _, count in slipped)
                                     if slipped and sum(count for _, count in slipped) else None),
            "fees": {side: text(total(lambda item, side=side: item["fees"][side])) for side in ("run", "replay")}
            | {"difference": difference("fees")},
            "equity_change": {side: change(side) for side in ("run", "replay", "difference")},
            "holds": {"held": sum(item["holds"]["held"] for item in found), "held_ns": held,
                      "held_ns_median": compare._percentile(held, 0.5), "held_ns_p90": compare._percentile(held, 0.9),
                      "ended_runs": sum(item["holds"]["ended_runs"] for item in found)}}


# One run

def _target(pack: Mapping, status: dict, today: int) -> int | None:
    """Y (as its day's start) for a run: yesterday while it runs or is to start again, else the day it ended, whether or
    when it was reconciled after that."""
    from live import compare
    yesterday = today - DAY_NS
    if status.get("state") in ("running", "interrupted"):
        return yesterday
    ended = compare.ended_ns(pack["events"])
    return None if ended is None else min(ended // DAY_NS * DAY_NS, yesterday)


def comparable(status: dict) -> bool:
    """Whether a run's latest launch leaves it to be compared: a trading one, or a reconciliation that is over."""
    return status.get("mode") == "run" or status.get("mode") == "reconcile" and status.get("state") != "running"


def _week(root: Path, market: dict, run_id: str, pack: dict, since: int, bound: int, fresh: int,
          output: Path, stages: str | None = None) -> tuple[list[dict], list[dict], str | None, int, str | None]:
    """Replay every trading start that reaches into [since, bound), cut at `bound`: (segments, decisions not explained
    since `fresh`, market day, decisions not explained in the week, the first problem of a replay that did not pass)."""
    from live import compare
    from replay import held
    segments, unexplained, market_day, week, problem = [], [], None, 0, None
    kept = None if stages else root / HELD / run_id  # no replay of another host's run stays up between days: this computer's memory is its user's
    if kept is not None:
        (root / HELD).mkdir(mode=0o700, exist_ok=True)
        kept.mkdir(mode=0o700, exist_ok=True)
    replayed: set[str] = set()
    for number, item in enumerate(compare.segments(pack), 1):
        if item["start"] >= bound or (item["until"] is not None and item["until"] <= since):
            continue
        replayed.add(str(number))
        try:
            result = compare.compare(root, run_id, market, None, output / f"{run_id}-{number}", SEGMENT_SECONDS,
                                     number, since, bound, kept and kept / str(number), stages)
        except Refusal as exc:
            if exc.code == "LIVE_COMPARE_EMPTY":
                continue  # no whole minute before the cut
            raise
        market_day = result["market_day"]
        if result["replay"]["status"] != "passed" and problem is None:
            problem = next((item["code"] for item in result["replay"].get("problems") or ()), "replay")
        segments.append({"number": number, "of": result["segment"]["of"], "window": result["window"],
                         "summary": {key: value for key, value in result["summary"].items() if key != "by_hand"}, "replay": {"status": result["replay"]["status"]},
                         "measures": result["measures"]})
        week += sum(since <= row["at_ns"] < bound for row in result["unexplained"])
        unexplained += [row for row in result["unexplained"] if fresh <= row["at_ns"] < bound]
    if kept is not None:
        held.release(kept, lambda name: name.split("-")[0] in replayed)  # its replay with an asked flag too (crosscheck.rerun.replay)
    return segments, unexplained, market_day, week, problem


def pending(directory: Path, pack: Mapping, status: dict, today: int) -> tuple[int, dict] | None:
    """(Y as its day's start, the run's record) when a run has a day to compare; None when it has nothing new."""
    from live import compare
    if not compare.segments(pack):
        return None  # never warmed: it never traded
    target = _target(pack, status, today)
    if target is None:
        return None
    day = native_reports.utc_day(target)
    previous = read_record(directory) or {}
    if previous.get("day", "") > day or (previous.get("day") == day and previous.get("state") in FINAL):
        return None
    if target < today - WEEK * DAY_NS:
        return None  # ended over a week ago: nothing to report any more
    return target, previous


def compare_run(root: Path, market: dict, run_id: str, today: int, output: Path, blocked: str | None = None, *,
                observed: dict | None = None, stages: str | None = None) -> dict | None:
    """Compare one run's day Y and return its new record, or None when it has nothing new to compare; `blocked`: the
    code the day fails with instead. Of another host's run (live.remote): `observed`, its status there, and `stages`,
    what its replays' containers are named."""
    from live import compare
    try:
        runs.read_manifest(root, run_id)  # a run with damaged inputs is not compared
        status = observed or runs.observe(root, run_id)
    except LiveRefusal:
        return None
    if not comparable(status):
        return None
    directory = state.directory(root, run_id)
    try:
        # A blocked day replays nothing, so the control holds no long run's journal for it (compare.starts, #6950).
        pack = compare.read_pack(directory) if blocked is None else {"events": compare.starts(directory / "out" / "events.jsonl")}
    except LiveRefusal as exc:
        if exc.code != "LIVE_JOURNAL_UNAVAILABLE":
            raise
        # A damaged line refuses the comparison, not the day: the rows around it say which day failed.
        pack, blocked = {"events": compare._lines(directory / "out" / "events.jsonl")}, exc.code
    found = pending(directory, pack, status, today)
    if found is None:
        return None
    target, previous = found
    day = native_reports.utc_day(target)
    streak = previous.get("failures", 0) if previous.get("state") in ("failed", "running", "waiting") else 0
    if previous.get("state") == "running":  # the last attempt died: its container was stopped or out of memory
        streak += 1
        if previous.get("day") == day:
            return {**previous, "state": "failed", "code": "stopped", "failures": streak}
    done_day = previous.get("done") if isinstance(previous.get("done"), str) else None
    bound = target + DAY_NS
    since = target - (WEEK - 1) * DAY_NS
    fresh = max(clock.day_ns(date.fromisoformat(done_day)) + DAY_NS, since) if done_day else since  # decisions not reported before
    base = {"day": day, "attempted_ns": time.time_ns(), "done": done_day,
            "window": {"from": utc_text(since), "to": utc_text(bound)}}
    if blocked is not None:
        return {**base, "state": "failed", "code": blocked, "failures": streak + 1}
    write_record(root, run_id, {**base, "state": "running", "failures": streak})
    try:
        segments, unexplained, market_day, week, problem = _week(root, market, run_id, pack, since, bound, fresh, output, stages)
    except Refusal as exc:
        code = exc.code
        if code == "COMPARE_UNCOVERED":
            return {**base, "state": "waiting", "code": code, "failures": streak}
        return {**base, "state": "failed", "code": code, "failures": streak + 1}
    except LiveRefusal as exc:
        return {**base, "state": "failed", "code": exc.code, "failures": streak + 1}
    except Exception:
        return {**base, "state": "failed", "code": "error", "failures": streak + 1}
    if not segments:
        return {**base, "state": "empty", "code": None, "failures": 0}
    unexplained.sort(key=lambda row: row["at_ns"])
    # A replay that did not pass agrees with nothing it did not reach: its day failed, and is compared again with the next (#6908).
    outcome = {"state": "done", "failures": 0, "done": day} if problem is None else {"state": "failed", "failures": streak + 1}
    return {**base, **outcome, "code": problem, "market_day": market_day,
            "segments": [{key: value for key, value in item.items() if key != "measures"} for item in segments],
            "measures": combine([item["measures"] for item in segments]),
            "unexplained": unexplained[:LISTED], "unexplained_count": len(unexplained), "unexplained_week": week,
            "look_ahead_suspects": sum(item["summary"].get("look_ahead_suspects") or 0 for item in segments)}


# The comparison container

def clean(prefix: str) -> None:
    """Under the lock: the stage containers named `prefix`... that a stopped comparison left."""
    try:
        names = subprocess.run(["docker", "ps", "--all", "--filter", f"name=^{prefix}", "--filter",
                                "status=exited", "--filter", "status=created", "--format", "{{.Names}}"],
                               capture_output=True, text=True, timeout=60, check=True).stdout.split()
        for name in names:
            if name.startswith(prefix):
                subprocess.run(["docker", "rm", name], capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


@contextmanager
def working(root: Path, name: str, prefix: str):
    """A new directory under <root>/<name>, the process's TMPDIR meanwhile; what lies there goes before, left by a stopped
    comparison, and after. The caller holds its comparison's lock. <root>/<name> is a host directory
    mounted at its own path, so the stage containers the host's Docker creates can mount what the comparison writes
    there (as Paper's TMPDIR, paper.serve.shared_tmpdir); one name for every comparison, since docker-api admits the
    inputs volumes of the temporary roots it is given (deploy/compose.yaml docker-api-live)."""
    scratch = root / name
    if scratch.is_symlink():
        raise state.fail("LIVE_DIRECTORY", "the comparison's working directory is a symbolic link")
    scratch.mkdir(mode=0o700, exist_ok=True)

    def clear() -> None:
        for path in scratch.iterdir():
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
    clear()
    try:
        os.environ["TMPDIR"] = str(scratch)
        tempfile.tempdir = None
        if Path(tempfile.gettempdir()).resolve() != scratch.resolve():
            raise state.fail("LIVE_DIRECTORY", "the comparison's temporary directory is not its own")
        yield Path(tempfile.mkdtemp(prefix=prefix))
    finally:
        clear()


def needed(root: Path, today: int) -> dict[str, int | None]:
    """The runs a comparison container would compare (`today` the day's start), each with the warm-up it replays
    from (live.compare.replayed_from): those of this version that were started (a `launch_requested`) and have a day their
    compare.json does not hold as final. A host that never traded has none; a run that cannot be read is left to the
    container, which says so (None)."""
    from live import compare
    try:
        with state.existing(Path(root)) as root:
            listed = state.listed(root)
    except LiveRefusal:
        return {}  # no initialized root: no run
    found: dict[str, int | None] = {}
    for run_id in listed:
        directory = state.directory(root, run_id)
        try:
            if runs.latest_launch(directory) is None:
                continue  # prepared, never started
            try:
                runs.read_manifest(root, run_id)
                status = runs.observe(root, run_id)
            except LiveRefusal:
                continue  # compare_run leaves it alone
            if not comparable(status):
                continue
            events = compare.starts(directory / "out" / "events.jsonl")
            waiting = pending(directory, {"events": events}, status, today)
            if waiting is not None:
                found[run_id] = compare.replayed_from(events, waiting[0] - (WEEK - 1) * DAY_NS, waiting[0] + DAY_NS)
        except Exception:
            found[run_id] = None
    return found


def child_mib(replays: dict[str, int | None], now: int) -> int:
    """The daily comparison container's memory limit in MiB, for the earliest warm-up it replays from (`needed`)."""
    from runtime.container import compare_child_mib
    return compare_child_mib(max(((now - start) // DAY_NS + 1 for start in replays.values() if start is not None),
                                 default=0))


def room_mib() -> int | None:
    """What the host can give a comparison container now in MiB: its available memory less a release handoff's
    (RELEASE_MEMORY_MIB); None where the host cannot be read (a macOS shell, whose Docker runs in a VM)."""
    from deploy.release_host import RELEASE_MEMORY_MIB
    from runtime.container import host_memory
    host = host_memory()
    return None if host is None else host["MemAvailable"] - RELEASE_MEMORY_MIB


def run(root: Path, market_root: Path, today: str, blocked: str | None = None) -> dict:
    """live compare-daily: one pass over the account's runs; {state, runs: {run_id: record state}}. `blocked`: the
    code each run's day fails with instead, compared by no replay and with no working directory (`launch`)."""
    from live import compare
    root = Path(root).expanduser().absolute()
    with state.existing(root) as root:
        listed = state.listed(root)
    market = admission.market(market_root)
    found: dict[str, str] = {}

    def each(output: Path) -> None:
        for run_id in listed:
            try:
                record = compare_run(root, market, run_id, clock.day_ns(date.fromisoformat(today)), output, blocked)
                if record is not None:
                    write_record(root, run_id, record)
                    found[run_id] = record["state"]
            except Exception:
                found[run_id] = "unreadable"  # never a reason to skip the others
    with state.lock(root / LOCK, blocking=False) as held:
        if not held:
            return {"state": "busy", "runs": {}}
        if blocked is not None:
            each(root / TMP)  # never written: a blocked day replays nothing
        else:
            clean(compare.stage_prefix(root))
            with working(root, TMP, "day-") as attempt:
                each(attempt)
            _release(root, listed)
    return {"state": "done", "runs": found}


def _release(root: Path, listed) -> None:
    """Under the lock: the held replays of the runs that no longer run (replay.held)."""
    from replay import held

    def running(run_id: str) -> bool:
        try:
            status = runs.observe(root, run_id)
        except LiveRefusal:
            return False
        return status.get("mode") == "run" and status.get("state") not in runs.ENDED
    held.release(root / HELD, lambda run_id: run_id in listed and running(run_id))


def launch_argv(container: dict, prefix: str, command: list[str], memory: str = MEMORY) -> list[str]:
    """`docker run` of a comparison container running `python -m cli.main *command`: this control's image, user,
    groups, capabilities, security options, network and mounts (--volumes-from), with its own memory and CPU limits,
    named `prefix`-<random>, removed when it exits, labelled as an unrecorded replay's stages are
    (runtime.container.UNRECORDED)."""
    from runtime.container import ROOM, UNRECORDED
    config, host = container["Config"], container["HostConfig"]
    argv = ["docker", "run", "--rm", "--init", "--name", f"{prefix}-{secrets.token_hex(6)}",
            "--volumes-from", container["Id"], "--network", host["NetworkMode"],
            "--memory", memory, "--memory-swap", memory, "--cpus", CPUS,
            # counted at its limit by every research replay asking for room while it runs; it waits for none (#6285)
            "--label", f"{ROOM}={UNRECORDED}"]
    if config.get("User"):
        argv += ["--user", config["User"]]
    for group in host.get("GroupAdd") or []:
        argv += ["--group-add", str(group)]
    for capability in host.get("CapDrop") or []:
        argv += ["--cap-drop", capability]
    for capability in host.get("CapAdd") or []:
        argv += ["--cap-add", capability]
    for option in host.get("SecurityOpt") or []:
        argv += ["--security-opt", option]
    for name in ("HOME", "DOCKER_CONFIG", "DOCKER_HOST", "TRADE_DOLT_HOST"):
        value = next((item.split("=", 1)[1] for item in config.get("Env") or [] if item.startswith(name + "=")), None)
        if value is not None:
            argv += ["--env", f"{name}={value}"]
    return [*argv, "--entrypoint", "python", container["Image"], "-m", "cli.main", *command]


def due(now: int, last: int | None) -> bool:
    """Whether the control starts a comparison container now: from 00:30 UTC, at most once each wall-clock hour."""
    hour = now // (3600 * 10**9)
    return now % DAY_NS >= WAKE_NS and (last is None or last // (3600 * 10**9) != hour)


def tick(root: Path, market_root: Path, now: int, last: int | None) -> int | None:
    """One look of the control's comparer (live.serve): when a comparison is `due` and `needed`, start its container
    and wait for it. Returns the time of the last look that was due."""
    if not due(now, last):
        return last
    try:
        if found := needed(root, now - now % DAY_NS):
            launch(root, market_root, now, found)
    except Exception:
        pass  # the run's record says what the comparison found; the next hour tries again
    return now


def local_child(command: list[str]) -> subprocess.CompletedProcess:
    """Run `python -m cli.main *command` as a process of this container, stopped after CONTAINER_SECONDS
    (TimeoutExpired): a workstation's research-only control's child, whose docker-api admits no container of its own
    image (live.serve). The command makes itself what the kernel kills first (cli.live_commands)."""
    return subprocess.run([sys.executable, "-m", "cli.main", *command], capture_output=True, text=True,
                          timeout=CONTAINER_SECONDS, check=False)


def child(prefix: str, command: list[str], memory: str = MEMORY) -> subprocess.CompletedProcess | None:
    """Run `python -m cli.main *command` in a comparison container of this control's image (launch_argv) and wait for
    it, stopping it after CONTAINER_SECONDS (TimeoutExpired). Outside a container (the control run by hand) it runs
    nothing: None."""
    identity = os.environ.get("HOSTNAME", "")
    if not CONTAINER_MARK.exists() or not identity:
        return None
    found = json.loads(subprocess.run(["docker", "inspect", "--type", "container", identity], capture_output=True,
                                      text=True, timeout=60, check=True).stdout)[0]
    argv = launch_argv(found, prefix, command, memory)
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=CONTAINER_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "stop", argv[argv.index("--name") + 1]], capture_output=True, timeout=120,
                       check=False)
        raise


def launch(root: Path, market_root: Path, now: int, replays: dict[str, int | None]) -> None:
    """One comparison container (child), waited for, its memory limit sized by what it replays (child_mib).
    When the host cannot give it that much, no container starts: each run's day fails LIVE_COMPARE_MEMORY instead of
    the container being killed at a limit the host never had."""
    need, today = child_mib(replays, now), native_reports.utc_day(now)
    room = room_mib()
    if room is not None and need > room:
        run(root, market_root, today, blocked="LIVE_COMPARE_MEMORY")
        return
    child("trade-live-daily", ["live", "compare-daily", "--root", str(root), "--market-root", str(market_root),
                               "--today", today], f"{need}m")
