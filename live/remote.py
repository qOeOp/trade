"""The daily comparison of an execution-only host's Live runs, made on the workstation (docs/plans/remote-machines-20261226.zh.md §5).

On the host, the Live control answers `GET /api/live/runs/<id>/records` with the run's state and the files a comparison
reads (FILES), each with its size, and `GET .../records/<offset>/<file>` with that file's bytes from `offset`, compressed,
inside the execution interface's 4 MiB. The key's fingerprint (`credential_binding`) never leaves the host.

Here, the research-only control looks once an hour as a host's own control does (live.daily.due) and starts one child for
each registered machine (`live compare-remote`, `run`); one whose control does not only execute compares its runs itself. For each run whose latest day is not compared yet, it reads what
the run wrote since the last look into <root>/remote/<host key>/runs/<run>/, compares the day as live.daily does, and keeps
the record there; `read_record` gives it, or why the run could not be read, to the page. The copy of a run that is over goes once its last day is compared.
An execution record: nothing reaches a ledger, and nothing is written on the host.
"""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterator
from contextlib import suppress
from datetime import date
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
from typing import Any
from urllib.parse import quote
import zlib

from ledger import native_reports
from live import admission, compare, daily, runs, state
from shared import clock, exec_ssh


COPIES, LOCK, TMP = "remote", "remote-compare.lock", "remote-compare-tmp"
GROWING = ("out/events.jsonl", "out/evidence/market.jsonl")  # a runner only appends to them: read on from where the copy ends
WHOLE = ("inputs/manifest.json", "inputs/strategy.py", "inputs/universe.json")
REPORTS = re.compile(r"out/evidence/reports-[0-9]{1,20}/order_events\.jsonl\.gz\Z")
OBSERVATION = re.compile(r"out/(?:connected|settlement)-account-[0-9]{1,20}\.json\Z")  # the account reads _observed names
RAW = 8 * 1024 * 1024  # of a file in one answer at most, less where it compresses badly
PACKED = 2 * 1024 * 1024  # 2.7 MiB in base64
TAIL = 4096  # of a copy's end, checked against the host's file before it is read on
LARGEST = 64 * 1024 * 1024  # of a file read whole, and of a line of one that grows: a machine's answers are not trusted
SPARE = 20 * 1024**3  # left free on this computer's disk
CGROUP, CONTROL_MIB = Path("/sys/fs/cgroup"), 256  # this container's memory, and what the control itself keeps of it
UNREAD: dict[tuple[str, str | None], tuple[str, int]] = {}  # of the last look: (machine, run or all its runs): (why, since)
HOST_KEY = re.compile(r"[0-9a-f]{12}\Z")  # shared.exec_ssh.host_key
TIMES = {"seconds": 120, "connect": 10}
BINDING = "credential_binding"


def _served(name: str) -> bool:
    return name in GROWING or name in WHOLE or bool(REPORTS.fullmatch(name) or OBSERVATION.fullmatch(name))


# On the host

def _files(directory: Path) -> dict[str, Path]:
    """The run's files that are served, by name: a request chooses among them and never makes a path."""
    found = [*(directory / name for name in (*WHOLE, *GROWING)), *directory.glob("out/*.json"), *directory.glob("out/evidence/reports-*/*.gz")]
    own = directory.resolve()
    return {name: path for path in found if _served(name := str(path.relative_to(directory))) and path.is_file()
            and path.resolve() == own / name}  # no link, nor below one


def listing(root: Path, run_id: str) -> dict:
    """{state, mode, files: {name: size}}: the run as its host sees it, and what a comparison reads of it."""
    status = runs.observe(root, run_id)
    return {"state": status["state"], "mode": status["mode"],
            "files": {name: path.stat().st_size for name, path in _files(state.directory(root, run_id)).items()}}


def part(root: Path, run_id: str, name: str, offset: int) -> dict:
    """{offset, size, data}: the file's bytes from `offset`, as many as fit, and the size of them unpacked."""
    path = _files(runs.identified(root, run_id)[0]).get(name)
    if path is None:
        raise state.fail("LIVE_RECORD_UNAVAILABLE", "a comparison reads no such file of the run")
    if name == WHOLE[0] or OBSERVATION.fullmatch(name):  # every other file as it is: the manifest holds their digests
        value = state.read(path)
        value.pop(BINDING, None)
        data = state.encode(value)[offset:offset + RAW]
    else:
        try:
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError as exc:
            raise state.fail("LIVE_RECORD_UNAVAILABLE", "the run's file cannot be read") from exc
        with os.fdopen(descriptor, "rb") as stream:
            stream.seek(offset)
            data = stream.read(RAW)
    while len(packed := gzip.compress(data, 6)) > PACKED:
        data = data[:len(data) // 2]
    return {"offset": offset, "size": len(data), "data": base64.b64encode(packed).decode()}


# On the workstation

Send = Callable[[str], tuple[int, dict]]


def _data(answer: tuple[int, dict]) -> dict:
    status, value = answer
    if status == 200 and value.get("ok") is True and isinstance(value.get("data"), dict):
        return value["data"]
    error: Any = value.get("error")
    said = f"{error.get('code')} {error.get('message')}" if isinstance(error, dict) else f"HTTP {status}"
    raise state.fail("LIVE_RECORD_UNAVAILABLE", f"the machine answered {said}")


def _bytes(send: Send, base: str, name: str, offset: int) -> bytes:
    found = _data(send(f"{base}/{offset}/{quote(name)}"))
    try:
        unpacking = zlib.decompressobj(wbits=31)  # gzip
        data = unpacking.decompress(base64.b64decode(found["data"], validate=True), RAW)
        if not unpacking.eof or len(data) != found["size"] or found["offset"] != offset:
            raise ValueError
    except (KeyError, TypeError, ValueError, zlib.error):
        raise state.fail("LIVE_RECORD_UNAVAILABLE", "a part of the run did not arrive whole") from None
    return data


def _grow(send: Send, base: str, name: str, path: Path, size: int) -> None:
    """Append the host's whole lines past the copy's end: a line still being written is read at the next look, and one a
    killed runner left cut, which its next start removes, is never copied. A host that lost power can lose the last rows
    it wrote and then write others: a file that no longer holds the copy's end is read from its start."""
    with path.open("ab+") as stream:
        held = stream.tell()
        if held == size:
            return
        stream.seek(max(0, held - TAIL))
        tail = stream.read()
        data = _bytes(send, base, name, held - len(tail)) if held < size else b""
        if held > size or data[:len(tail)] != tail[:len(data)]:
            stream.seek(0)
            stream.truncate()
            data = b""
        rest = data[len(tail):]
        while True:
            whole, newline, rest = rest.rpartition(b"\n")
            stream.write(whole + newline)
            if len(rest) > LARGEST:
                raise state.fail("LIVE_RECORD_UNAVAILABLE", "a line of the run's file is longer than any a run writes")
            if stream.tell() + len(rest) >= size or not (data := _bytes(send, base, name, stream.tell() + len(rest))):
                return
            rest += data


def _observed(directory: Path) -> Iterator[str]:
    """The account reads the journal says a comparison needs (live.compare.wallet, delisted)."""
    for row in state.journal(directory / GROWING[0], ("started", "contract_settled"))[0]:
        if isinstance(row.get("observation"), str):
            yield "out/" + row["observation"]


def _fetch(send: Send, base: str, name: str) -> bytes:
    data = b""
    while more := _bytes(send, base, name, len(data)):
        data += more
        if len(data) > LARGEST:
            raise state.fail("LIVE_RECORD_UNAVAILABLE", "a file of the run is larger than any a run writes")
    return data


def _renewed(send: Send, run_id: str, directory: Path) -> None:
    """Drop the copy of another run that had this name: the machine's Live root was set up again."""
    manifest, known = _fetch(send, f"/api/live/runs/{run_id}/records", WHOLE[0]), directory / WHOLE[0]
    try:
        named = json.loads(manifest)["run_id"]
    except (ValueError, KeyError, TypeError):
        named = None
    if named != run_id:
        raise state.fail("LIVE_RECORD_UNAVAILABLE", "the host's manifest is not one of this run")
    if known.exists() and known.read_bytes() != manifest:
        shutil.rmtree(directory)


def copy(send: Send, run_id: str, directory: Path, files: dict, wanted: Callable[[], bool]) -> None:
    """Bring the copy of the run up to the host's `files`: its inputs and journal, then, where the journal shows a day
    to compare (`wanted`), the rest."""
    base = f"/api/live/runs/{run_id}/records"

    def fetch(name: str) -> None:
        if not (directory / name).exists():
            (directory / name).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            state.replace(directory / name, _fetch(send, base, name))
    if not all(type(size) is int and _served(name) for name, size in files.items()):
        raise state.fail("LIVE_RECORD_UNAVAILABLE", "the host's list of the run's files is malformed")
    _renewed(send, run_id, directory)
    (directory / "out" / "evidence").mkdir(mode=0o700, parents=True, exist_ok=True)  # before the inputs: see `finished`
    for name in WHOLE:
        fetch(name)
    for name in GROWING:
        if name in files:
            held = (directory / name).stat().st_size if (directory / name).exists() else 0
            if shutil.disk_usage(directory).free - (files[name] - held) < SPARE:
                raise state.fail("LIVE_RECORD_UNAVAILABLE", "this computer's disk has no room for a copy of the run")
            _grow(send, base, name, directory / name, files[name])
        if not wanted():
            return
    reports = [name for name in files if REPORTS.fullmatch(name)]
    if reports:  # a comparison reads the newest
        fetch(max(reports, key=lambda name: int(name.split("/")[2].removeprefix("reports-"))))
    for name in sorted(set(_observed(directory))):
        if name in files:
            fetch(name)


def finished(directory: Path) -> bool:
    """Whether the run was over and its last day compared: its copy is gone but for its inputs."""
    return (directory / "inputs").is_dir() and not (directory / "out").exists()


def _private(path: Path) -> Path:
    """`path` as a Live root of its own (live.state.existing)."""
    root = state.private_directory(path)
    with suppress(FileExistsError):
        state.write_new(root / "account.lock", b"")
    return root


def copies(root: Path, remote: exec_ssh.Remote) -> Path:
    """Where the machine's runs are kept: by its host key, whatever it is named now."""
    return root / COPIES / exec_ssh.host_key(remote.fingerprint)


def _latest_day(journal: Path) -> str:
    """The UTC day of the journal's latest row with a time, from its last lines; empty without one."""
    try:
        with journal.open("rb") as stream:
            stream.seek(max(0, journal.stat().st_size - (1 << 20)))
            lines = stream.read().split(b"\n")
    except OSError:
        return ""
    for raw in reversed(lines):
        with suppress(ValueError, KeyError, TypeError):
            return native_reports.utc_day(json.loads(raw)["observed_ns"])
    return ""


def read_record(root: Path, machines: Path | None, machine: str, run_id: str) -> dict | None:
    """The run's latest comparison (live.daily), as the page shows a host's own; when the last look could not read the run
    and it has a day that is not compared yet, as far as was read of it, why, as yesterday's failure."""
    try:
        found = copies(root, exec_ssh.Remote.load(machines, machine))
    except exec_ssh.RemoteRefusal:
        return None
    directory, now = state.directory(found, run_id), time.time_ns()
    record, yesterday = daily.read_record(directory), native_reports.utc_day(now - daily.DAY_NS)
    unread = UNREAD.get((machine, run_id)) or UNREAD.get((machine, None))
    if record and record["state"] in daily.FINAL:
        open_day = (directory / "out").exists() and _latest_day(directory / GROWING[0]) > record["day"] < yesterday
    else:
        open_day = bool(record) or directory.exists() or (machine, run_id) in UNREAD  # else it may never have traded
    if unread is None or not open_day:
        return record
    code, since = unread
    return {"day": yesterday, "state": "failed", "code": code, "failures": now // daily.DAY_NS - since // daily.DAY_NS + 1}


def _memory(need: int) -> str | None:
    """Refuse for now a comparison the container has no room for beside what runs in it; the code its day fails with
    when it never will (a run's replay grows with its age: runtime.container.compare_child_mib)."""
    try:
        limit = int((CGROUP / "memory.max").read_text()) >> 20
        used = int(re.search(r"^anon ([0-9]+)$", (CGROUP / "memory.stat").read_text(), re.M)[1]) >> 20  # type: ignore[index]
    except (OSError, ValueError, TypeError):
        return None  # no limit of its own
    if need > limit - CONTROL_MIB:
        return "LIVE_COMPARE_MEMORY"
    if need > limit - used:
        raise state.fail("LIVE_MEMORY", "another replay of this control holds the memory the comparison needs")
    return None


def _failed(record: dict | None, today: int) -> bool:
    """Whether the day `record` names failed and is still one to compare (live.daily.pending)."""
    return bool(record and record["state"] == "failed" and record["day"] >= native_reports.utc_day(today - daily.WEEK * daily.DAY_NS))


def _compared(send: Send, root: Path, stages: str, market: dict, run_id: str, today: int, output: Path) -> str | None:
    """Compare the run's latest day when it is not yet: the record's new state, None with nothing new."""
    from runtime.container import compare_child_mib
    directory = state.directory(root, run_id)
    status = _data(send(f"/api/live/runs/{run_id}/records"))
    files, over = status.get("files"), status.get("state") in runs.ENDED
    if not isinstance(files, dict) or not daily.comparable(status):
        return None
    if over and finished(directory):
        _renewed(send, run_id, directory)
        if directory.exists():
            return None
    record = daily.read_record(directory)
    if record and record["state"] in daily.FINAL and record["day"] == native_reports.utc_day(today - daily.DAY_NS) and not over:
        return None  # yesterday: no run has a later day
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if over and record and _failed(record, today) and native_reports.utc_day(record["attempted_ns"]) < native_reports.utc_day(time.time_ns()):
        daily.write_record(root, run_id, {**record, "state": "waiting"})  # no later day covers a run's last: once a day again

    def waiting(on: int = today) -> tuple[dict, tuple[int, dict] | None]:
        events = {"events": compare.starts(directory / GROWING[0])}
        return events, daily.pending(directory, events, status, on)
    copy(send, run_id, directory, files, lambda: waiting()[1] is not None)
    events, day = waiting()
    record = None
    if day is not None:
        start = compare.replayed_from(events["events"], day[0] - (daily.WEEK - 1) * daily.DAY_NS, day[0] + daily.DAY_NS)
        blocked = _memory(compare_child_mib((day[0] - start) // daily.DAY_NS + 2)) if start is not None else None
        runs.read_manifest(root, run_id)  # inputs that did not arrive whole are said, where the daily comparison passes over them
        record = daily.compare_run(root, market, run_id, today, output, blocked, observed=status, stages=stages)
        if record is not None:
            daily.write_record(root, run_id, record)
    if over and not _failed(daily.read_record(directory), today) and waiting()[1] is None and waiting(today + daily.DAY_NS)[1] is None:  # one that ended today has a day to come
        shutil.rmtree(directory / "out")
    return record["state"] if record else None


def _tidy(root: Path, machines: Path, machine: str) -> None:
    """Remove the copies of the machines no longer registered. Nothing goes unless the registrations were read: a
    directory that cannot be read lists none."""
    try:
        names = exec_ssh.names(machines)
        kept = {copies(root, exec_ssh.Remote.load(machines, name)).name for name in names}
    except exec_ssh.RemoteRefusal:
        return  # a registration that cannot be read: whose copies these are is not known
    if machine in names:
        for path in (root / COPIES).glob("*"):
            if HOST_KEY.fullmatch(path.name) and path.name not in kept:
                shutil.rmtree(path)


def run(root: Path, market_root: Path, machines: Path, machine: str, today: str) -> dict:
    """live compare-remote: one pass over a registered machine's runs; {state, compared: {run_id: the record's state},
    unread: {run_id: why it was not read}}. What cannot be read is asked again at the next look, and keeps no other run
    from its comparison."""
    root, day = Path(root).expanduser().absolute(), clock.day_ns(date.fromisoformat(today))
    found: dict[str, Any] = {"state": "done", "compared": {}, "unread": {}}
    stages = f"trade-paper-live-day-{state.root_key(root)}-"  # named as its docker-api admits (deploy/compose.yaml docker-api-live)
    with state.lock(root / LOCK, blocking=False) as held:
        if not held:
            return {**found, "state": "busy"}
        daily.clean(stages)
        _tidy(root, machines, machine)
        market, remote = admission.market(market_root), exec_ssh.Remote.load(machines, machine)

        def send(path: str) -> tuple[int, dict]:
            return exec_ssh.send(remote, "GET", path, None, **TIMES)
        answered = _data(send("/api/live"))
        if answered.get("execution_only") is not True:
            return found
        rows = answered.get("runs")
        listed = [str(row.get("run_id")) if isinstance(row, dict) else "" for row in rows] if isinstance(rows, list) else [""]
        if not all(state.RUN_ID.fullmatch(run_id) for run_id in listed):
            raise state.fail("LIVE_RECORD_UNAVAILABLE", "the machine's list of its runs is malformed")
        own = copies(root, remote)
        for path in (own / "runs").glob("*"):
            if listed and state.RUN_ID.fullmatch(path.name) and path.name not in listed:
                shutil.rmtree(path)  # removed on the machine; one whose Live root is not there lists none
        for run_id in listed:
            _private(own)
            try:
                with daily.working(root, TMP, "day-") as output:
                    if compared := _compared(send, own, stages, market, run_id, day, output):
                        found["compared"][run_id] = compared
            except Exception as exc:  # never a reason to skip the others
                found["unread"][run_id] = f"{getattr(exc, 'code', 'error')}: {getattr(exc, 'message', None) or repr(exc)}"
    return found


def _look(root: Path, market_root: Path, machines: Path, machine: str, now: int) -> dict[str | None, str]:
    """One machine's pass in its own process, so that none that hangs, or fills its memory, takes another's comparison
    with it: {run_id, None for the machine's every run: why it was not read}."""
    try:
        done = daily.local_child(["live", "compare-remote", "--root", str(root), "--market-root", str(market_root), "--machines",
                                  str(machines), "--machine", machine, "--today", native_reports.utc_day(now)])
        if done.returncode == 0:
            print(f"remote Live comparison of {machine}: {done.stdout.strip()}", file=sys.stderr, flush=True)
            found = json.loads(done.stdout)
            if found.get("state") == "busy":  # one started by hand is at it: what the last look said stays
                return {run_id: code for (name, run_id), (code, _) in UNREAD.items() if name == machine}
            return found["unread"]
        said = (done.stderr.strip() or done.stdout.strip())[-2000:]
        why = code[0] if (code := re.search(r"\b(?:LIVE|EXEC)_[A-Z_]+", said)) else "stopped"  # killed: it says nothing
    except Exception as exc:
        said, why = str(exc), "stopped"
    print(f"remote Live comparison of {machine} failed: {said}", file=sys.stderr, flush=True)
    return {None: why}


def tick(root: Path, market_root: Path, machines: Path | None, now: int, last: int | None) -> int | None:
    """One look of the research-only control's comparer: as live.daily.tick, for each registered machine."""
    if not daily.due(now, last):
        return last
    unread = {(name, run_id): why.split(":")[0] for name in (exec_ssh.names(machines) if machines else ())
              for run_id, why in _look(root, market_root, machines, name, now).items()}  # type: ignore[arg-type]
    since = {key: UNREAD[key][1] if key in UNREAD else now for key in unread}
    for key in UNREAD.keys() - unread.keys():
        del UNREAD[key]
    UNREAD.update({key: (code, since[key]) for key, code in unread.items()})
    return now
