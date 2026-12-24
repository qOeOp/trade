"""A held replay stage (#5082, docs/plans/held-replay-daily-compare-20261222.zh.md): one runtime container of a run
segment that stays at each day's cut (`engine.run --held`), so its daily comparison replays one new day, not the run
from its warm-up.

`replay` gives what replay.entry.replay_unrecorded gives: a new working directory with the native reports of the
window, audited by the stage that audits a replay from the start, against the coverage receipt of that window's own
export and inspection. `directory` keeps the held container's state between calls:

- held-<random>/, the held container's (new for each container): inputs/ is mounted at /inputs, where market/ and
  membership.json are the first cut's (the paths of a replay from the start, so the execution binding of the first
  window's inspection holds) and cut-<n>/ each later cut's; in/ (/held) holds the instructions, out/ (/reports)
  each cut's reports and status (engine.held);
- held.json: the inputs it replays (`key`), its container, cut, window end, the last cut checked, and why it was
  started at cut 1.

A later window continues the held container when the inputs are the same, the container still runs, the window ends
later, and the new export gives every day already streamed byte for byte as the previous one did (`same_days`);
anything else starts it again from the window's start. At ages of 2, 4, 8, ... cuts the window is also replayed from
the start and the two must report the same (engine.compare_reports), or HELD_REPLAY_DIVERGED. An image without
engine/held.py, and a run that ended before a cut in the engine (a breach, a shutdown, a refusal), replay from the
start each time, as they did before.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import time

from registration import inputs as registration_inputs, seams as registration_seams
from replay import entry, seams
from runtime import container
from runtime.identity import LAYOUT
from shared import paths
from shared.clock import utc_ns
from shared.errors import Refusal
from shared.refusals import refuse

STATE = "held.json"
INPUTS, INSTRUCTIONS, OUT, SOURCE = "inputs", "in", "out", "source"
HELD_SOURCE = "engine/held.py"  # an image that holds it runs `engine.run --held`
INPUTS_MOUNT, INSTRUCTIONS_MOUNT = "/inputs", "/held"
POLL_SECONDS = 1.0
DOCKER_SECONDS = 120


def docker(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *argv], capture_output=True, text=True, timeout=DOCKER_SECONDS, check=False)


def read_state(directory: Path) -> dict:
    try:
        found = json.loads((directory / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _write_state(directory: Path, value: dict) -> None:
    temporary = directory / (STATE + ".tmp")
    temporary.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    temporary.replace(directory / STATE)


def stop(directory: Path) -> None:
    """Remove a held replay: its container and everything in `directory` but a note that it replays from the start."""
    state = read_state(directory)
    if state.get("container"):
        docker(["rm", "--force", state["container"]])
    if directory.is_dir():
        for path in directory.iterdir():
            if path.name != STATE:
                shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
    if directory.is_dir():
        _write_state(directory, {key: state[key] for key in ("from_start", "why") if state.get(key)}
                     if state.get("from_start") else {})


def _value(argv: list[str], option: str) -> str:
    return argv[argv.index(option) + 1]


def key(identity: Mapping, source: bytes, entry_class: str, runner_argv: list[str], terms_day: str | None) -> str:
    """What a held replay replays: everything of a call but its window's end."""
    at = runner_argv.index("--end")
    return hashlib.sha256(json.dumps([identity["image_ref"], hashlib.sha256(source).hexdigest(), entry_class,
                                      runner_argv[:at] + runner_argv[at + 2:], terms_day]).encode()).hexdigest()


TERMS = "crypto_perpetual"  # an export's instrument row: engine.held's holding() compares what the engine holds of it


def _files(root: Path) -> dict[str, dict[str, Path]]:
    """Per stream directory of an export (<symbol>/data/<kind>/<stream>), its Catalog files by name."""
    found: dict[str, dict[str, Path]] = {}
    for path in root.rglob("*.parquet"):
        if TERMS not in path.relative_to(root).parts:
            found.setdefault(str(path.parent.relative_to(root)), {})[path.name] = path
    return found


def _before(paths: list[Path], end_ns: int):
    """The rows of Catalog files (in name order, their time order) stamped before `end_ns`, with their schema's
    metadata (where Nautilus keeps a stream's precisions)."""
    import pyarrow as arrow
    import pyarrow.compute as compute
    import pyarrow.parquet as parquet
    tables = []
    for path in sorted(paths, key=lambda path: path.name):
        table = parquet.read_table(path)
        stamp = next((name for name in ("ts_init", "ts_event") if name in table.column_names), None)
        if stamp is not None:
            table = table.filter(compute.less(table[stamp], arrow.scalar(end_ns, table[stamp].type)))
        tables.append(table)
    return arrow.concat_tables(tables) if tables else None


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def same_days(previous: Path, current: Path, end_ns: int) -> str | None:
    """Why the export `current` gives a row before `end_ns` otherwise than `previous` did, or None: the precondition
    of continuing a held replay on it. Files of the same name and bytes give the same rows; the others are read."""
    old, new = _files(previous), _files(current)
    for stream in sorted(set(old) | set(new)):
        before, after = old.get(stream, {}), new.get(stream, {})
        same = {name for name in set(before) & set(after) if _digest(before[name]) == _digest(after[name])}
        left = _before([path for name, path in before.items() if name not in same], end_ns)
        right = _before([path for name, path in after.items() if name not in same], end_ns)
        if (left is None or left.num_rows == 0) and (right is None or right.num_rows == 0):
            continue
        if left is None or right is None or not left.equals(right, check_metadata=True):
            return f"{stream}: the export gives a minute already replayed otherwise"
    return None


def _wait(directory: Path, base: Path, cut: int, name: str, deadline: float | None, timeout: float | None) -> dict:
    """The status engine.held writes for `cut` in `base`, or {"ended": why} when the container ended before it
    (the run ended in the engine's parent: a breach, a shutdown, a refusal such as METRICS_NOT_SERVED); a memory
    kill or the deadline is a refusal."""
    path = base / OUT / f"cut-{cut}" / "status.json"
    while not path.is_file():
        if deadline is not None and time.monotonic() > deadline:
            stop(directory)
            raise refuse("REPLAY_TIMEOUT", f"the held replay exceeded its timeout of {timeout} s at cut {cut}",
                         write_status="not_written")
        status, killed = seams.state(name)
        if status != "running" and not path.is_file():
            stop(directory)
            if killed:  # replay.entry.replay_unrecorded replays it again from the start at the whole limit
                raise refuse("STAGE_MEMORY_LIMIT", f"the held replay {name} exceeded its memory limit at cut {cut}",
                             write_status="not_written")
            return {"ended": f"the run ended before cut {cut}"}
        time.sleep(POLL_SECONDS)
    return json.loads(path.read_text(encoding="utf-8"))


def _move(exported: Mapping, target: Path) -> None:
    """The export's root and membership into `target` (market/, membership.json), in place of what an interrupted
    move left there; cleanup removes what is left."""
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    shutil.move(str(exported["root"]), str(target / "market"))
    shutil.copy2(exported["membership_file"], target / "membership.json")


def _start(directory: Path, identity: Mapping, exported: Mapping, workdir: Path, argv: list[str], mounts: list,
           name: str, memory: int | None) -> Path:
    """A new held container, detached, on the mounts of a replay from the start but /inputs (inputs/), /held (in/)
    and /reports (out/) of a new directory in `directory` (a path Docker Desktop never saw: it may still see one
    removed there), which it returns. It carries no room label, unlike a replay from the
    start (runtime.container.UNRECORDED): it lives for days, between cuts holding only its state, so it counts at what it holds
    and what a day's cut may add (runtime.container.GROWS), not at a limit that would take that room from research
    replays for good (#6271)."""
    stop(directory)
    directory = directory / f"held-{secrets.token_hex(4)}"
    directory.mkdir()
    _move(exported, directory / INPUTS)
    for path in (INSTRUCTIONS, OUT):
        (directory / path).mkdir()
    shutil.copytree(workdir / entry.SOURCE, directory / SOURCE)
    kept = [(directory / SOURCE if host == workdir / entry.SOURCE else host, target, readonly)
            for host, target, readonly in mounts
            if not target.startswith(INPUTS_MOUNT + "/") and target != container.REPORTS]
    held_mounts = [*kept, (directory / INPUTS, INPUTS_MOUNT, True), (directory / INSTRUCTIONS, INSTRUCTIONS_MOUNT, True),
                   (directory / OUT, container.REPORTS, False)]
    command = seams.current.container_command(dict(identity), held_mounts, LAYOUT["runner_module"],
                                              [*argv, "--held", INSTRUCTIONS_MOUNT], name, memory=memory)
    grows = container.CUT_BYTES * len(exported["symbols"])  # counted beside what it holds (replay.room, #6285)
    started = docker([command[1], "--detach", "--label", f"{container.GROWS}={grows}", *command[2:]])
    if started.returncode != 0:
        raise refuse("HELD_REPLAY_FAILED", f"the held replay {name} did not start: {started.stderr[-1500:]}")
    return directory


def _place(directory: Path, cut: int, exported: Mapping, name: str, memory: int | None) -> None:
    """The next cut's export into inputs/cut-<cut>/; the cut before's export goes, but the first's, whose paths the
    runner was started on."""
    _move(exported, directory / INPUTS / f"cut-{cut}")
    shutil.rmtree(directory / INPUTS / f"cut-{cut - 1}", ignore_errors=True)
    if memory is not None:
        size = container.memory_size(memory)
        docker(["update", "--memory", size, "--memory-swap", size, name])


def _instruct(directory: Path, cut: int, exported: Mapping, end: str) -> None:
    """The instruction (engine.held) to replay to `end` on the export _place put at cut `cut`."""
    at = f"{INPUTS_MOUNT}/cut-{cut}"
    instruction = {"market_root": f"{at}/market", "market_day": exported["identity"]["market_day"], "end": end,
                   "universe": f"{at}/membership.json"}
    temporary = directory / INSTRUCTIONS / f".next-{cut}.json"
    temporary.write_text(json.dumps(instruction), encoding="utf-8")
    temporary.replace(directory / INSTRUCTIONS / f"next-{cut}.json")


def _export_of(directory: Path, cut: int) -> Path:
    return directory / INPUTS / (f"cut-{cut}" if cut > 1 else "") / "market"


def checked(cut: int) -> bool:
    """Whether the replay at `cut` is also replayed from the start: at held ages of 2, 4, 8, ... cuts."""
    return cut >= 2 and cut & (cut - 1) == 0


def replay(market, at: str | None, source: bytes, entry_class: str, runtime: str, runner_argv: list[str],
           output: Path, name: str, timeout: float | None, membership_end: int | None, memory: int | None,
           terms_day: str | None, directory: Path) -> dict:
    """replay.entry.replay_unrecorded of a window, continuing the replay held in `directory` (above)."""
    try:
        return _replay(market, at, source, entry_class, runtime, runner_argv, output, name, timeout, membership_end,
                       memory, terms_day, directory)
    except Refusal as exc:
        if exc.code != "STAGE_MEMORY_LIMIT":
            raise
    stop(directory)  # a held container or its audit killed at its limit: replayed from the start, as one is again
    return entry.replay_unrecorded(market, at, source, entry_class, runtime, runner_argv,
                                   output.with_name(output.name + "-start"), name, timeout, membership_end,
                                   memory=memory, terms_day=terms_day)


def _replay(market, at: str | None, source: bytes, entry_class: str, runtime: str, runner_argv: list[str],
            output: Path, name: str, timeout: float | None, membership_end: int | None, memory: int | None,
            terms_day: str | None, directory: Path) -> dict:
    from engine.compare_reports import compare_reports
    directory.mkdir(parents=True, exist_ok=True)
    identity = registration_seams.current.resolve_runtime(runtime)
    wanted, end = key(identity, source, entry_class, runner_argv, terms_day), utc_ns(_value(runner_argv, "--end"))
    state = read_state(directory)
    status: dict = {}
    result: dict = {}
    cut = 0

    def from_start(path: Path, stage: str) -> dict:
        return entry.replay_unrecorded(market, at, source, entry_class, runtime, runner_argv, path, stage, timeout,
                                       membership_end, memory=memory, terms_day=terms_day)
    if state.get("from_start") == wanted:
        return from_start(output, name)
    output = paths.temporary_path(output)
    deadline = None if timeout is None else time.monotonic() + timeout
    with seams.stopping():
        exported = None
        try:
            _, exported = entry._export(market, at, runner_argv, True, None, membership_end, terms_day)
            inspection = registration_seams.current.inspect_runtime(identity, list(runner_argv), exported, None,
                                                                    entry.unrecorded(memory))
            if HELD_SOURCE not in (inspection.get("source_files_sha256") or {}):
                stop(directory)
                _write_state(directory, {"from_start": wanted})
            else:
                _, argv, mounts = entry._prepare(output, source, entry_class, hashlib.sha256(source).hexdigest(),
                                                 identity, inspection, exported, runner_argv)
                cut, held_name = state.get("cut", 0), state.get("container", "")
                base = directory / state.get("base", "-")
                why = (state.get("why", "none is held") if not cut else "it replays other inputs"
                       if state.get("key") != wanted else "it ended later" if state["end"] > end
                       else "its last instruction was never written"
                       if cut > 1 and not (base / INSTRUCTIONS / f"next-{cut}.json").is_file()
                       else "its container is gone" if seams.state(held_name)[0] != "running" else None)
                placed = False
                if why is None and state["end"] < end:
                    why = same_days(_export_of(base, cut), Path(exported["root"]), state["end"])
                    if why is None:
                        cut += 1
                        _place(base, cut, exported, held_name, memory)
                        placed = True
                going = why is None
                if not going:
                    cut, held_name = 1, f"{name}-held"
                    base = _start(directory, identity, exported, output, argv, mounts, held_name, memory)
                state = {"key": wanted, "container": held_name, "base": base.name, "cut": cut, "end": end,
                         "checked": state.get("checked") if going else None,
                         "started": state.get("started") if going else why}
                _write_state(directory, state)
                if placed:  # after the state names its cut: an interrupt before it leaves no instruction behind
                    _instruct(base, cut, exported, _value(runner_argv, "--end"))
                status = _wait(directory, base, cut, held_name, deadline, timeout)
                if status.get("exit") == -signal.SIGKILL:  # the cut's forked child, not the container: as _wait reads a kill (#6282)
                    raise refuse("STAGE_MEMORY_LIMIT", f"the held replay {held_name}'s cut {cut} was killed",
                                 write_status="not_written")
                if not {"rebuild", "ended"} & set(status):
                    reports = output / entry.REPORTS
                    shutil.rmtree(reports)
                    shutil.copytree(base / OUT / f"cut-{cut}", reports)
                    (reports / "status.json").unlink()
                    result = entry.audited(identity, output, name, status["exit"], deadline, timeout, memory)
        finally:
            registration_inputs.cleanup(exported)
    if "ended" in status:  # what a replay from the start gives, refusals included (crosscheck.rerun reads them)
        _write_state(directory, {"from_start": wanted, "why": status["ended"]})
    if read_state(directory).get("from_start") == wanted:
        shutil.rmtree(output, ignore_errors=True)
        return from_start(output, name)
    if "rebuild" in status:  # the engine holds other terms than the export gives (engine.held.holding)
        stop(directory)
        _write_state(directory, {"why": f"the engine holds otherwise: {status['rebuild']}"})
        shutil.rmtree(output, ignore_errors=True)
        return _replay(market, at, source, entry_class, runtime, runner_argv, output, name, timeout, membership_end,
                       memory, terms_day, directory)
    if checked(cut) and state.get("checked") != cut:
        fresh = from_start(output.with_name(output.name + "-full"), f"{name}-full")
        verdict = compare_reports(Path(fresh["path"]) / entry.REPORTS, output / entry.REPORTS)
        if not verdict["passed"]:
            stop(directory)
            raise refuse("HELD_REPLAY_DIVERGED", f"the held replay at cut {cut} reports otherwise than the replay "
                                                 f"from the start: {json.dumps(verdict, default=str)[:1500]}")
        _write_state(directory, {**state, "checked": cut})
    return result


def release(root: Path, keep: Callable[[str], bool]) -> None:
    """Remove the directories in `root` that `keep` (by name) does not keep, each a held replay's or a directory of
    them, stopping their containers."""
    if not root.is_dir() or root.is_symlink():
        return
    for path in root.iterdir():
        if path.is_dir() and not path.is_symlink() and not keep(path.name):
            if not (path / STATE).is_file():
                release(path, lambda name: False)
            stop(path)
            shutil.rmtree(path, ignore_errors=True)
