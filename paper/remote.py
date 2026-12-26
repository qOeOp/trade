"""A sealed Paper run's records read back from a remote machine, so it is compared on this workstation
(docs/plans/remote-execution-ssh-20261220.zh.md §5): what `paper compare` reads of a run in the Paper database, and
nothing else.

On the host, the Paper controller answers `GET /api/paper/runs/<id>/records` with the run's row, its seal and the
list of what a comparison reads (its source, its journal under events/ and its native order events), each with its
size and SHA-256, and `GET /api/paper/runs/<id>/records/<n>/<k>` with the k-th CHUNK of the n-th of them, base64 in
JSON: each answer fits the execution interface's 4 MiB. Here, `fetch` reads them over SSH (shared.exec_ssh), checks
every size and hash, and holds them in memory for one comparison, as a comparison of a local run holds them: nothing is
written to a ledger, and nothing is kept once the comparison ends.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import re

from engine.config import SYMBOL
from ledger import db, paper as records
from runtime.image import REPOSITORY
from shared.refusals import refuse

CHUNK = 2 * 1024 * 1024  # 2.7 MiB in base64: inside the execution interface's 4 MiB answer
# What a comparison reads of a sealed run besides its row, seal and source (paper.compare.compare, live.reconcile).
READ = ("events/", "reports/order_events.jsonl.gz")
SOURCE = "source"  # the source's entry in the list: no file of a run is named so
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
# The workstation pulls and runs the image the host names: only this repository's, pinned by digest.
IMAGE = re.compile(re.escape(REPOSITORY) + r"@sha256:[0-9a-f]{64}\Z")
MAX_TOTAL = 1024 * 1024 * 1024  # what one comparison holds in memory of a remote run, declared before any is read


def host_key(fingerprint: str) -> str:
    """A machine's part of a lock, container or working-copy name, from its host key (shared.exec_ssh.fingerprint)."""
    return hashlib.sha256(fingerprint.encode()).hexdigest()[:12]


def _wanted(path: str) -> bool:
    return path == READ[1] or path.startswith(READ[0])


def _sealed(conn: db.LedgerConnection, paper_id: int) -> tuple[dict, dict]:
    row = records.read_paper_run(conn, paper_id)
    seal = records.seal_of(conn, paper_id)
    if seal is None:
        raise refuse("PAPER_RUN_ACTIVE", f"paper run {paper_id} is not sealed; only a sealed run is read back")
    return row, seal


def listing(profile: db.LedgerProfile, paper_id: int) -> dict:
    """The host's answer to GET .../records: the source first, then the run's files a comparison reads."""
    with db.connect(profile, "reader") as conn:
        row, seal = _sealed(conn, paper_id)
        source = records.read_source(conn, row["source_sha256"])
        files = records.paper_files(conn, paper_id, *READ)
        # in chunk()'s order: its index is a position in paper_paths
        entries = [(SOURCE, source["source"]), *((path, files[path]) for path in records.paper_paths(conn, paper_id, *READ))]
    return {"paper_run": row, "seal": seal, "entry_class": source["entry_class"],
            "files": [{"path": path, "size": len(content), "sha256": hashlib.sha256(content).hexdigest()}
                      for path, content in entries]}


def chunk(profile: db.LedgerProfile, paper_id: int, index: int, part: int) -> dict:
    """The host's answer to GET .../records/<index>/<part>: only that record is read."""
    with db.connect(profile, "reader") as conn:
        row, _ = _sealed(conn, paper_id)
        paths = [SOURCE, *records.paper_paths(conn, paper_id, *READ)]
        if not 0 <= index < len(paths):
            raise refuse("USAGE_ERROR", f"paper run {paper_id} has no record {index}")
        path = paths[index]
        if part < 0:
            raise refuse("USAGE_ERROR", f"record {index} of paper run {paper_id} has no part {part}")
        if path == SOURCE:  # a strategy's source is small: read whole
            source = records.read_source(conn, row["source_sha256"])["source"]
            data, size = source[part * CHUNK:(part + 1) * CHUNK], len(source)
        else:
            data, size = records.paper_file_part(conn, paper_id, path, part * CHUNK, CHUNK)
    if part * CHUNK >= max(size, 1):
        raise refuse("USAGE_ERROR", f"record {index} of paper run {paper_id} has no part {part}")
    return {"path": path, "offset": part * CHUNK, "data": base64.b64encode(data).decode()}


@dataclass(frozen=True)
class Fetched:
    """A remote sealed run's records, as paper.compare reads a local one's."""
    machine: str  # its registered name
    key: str  # host_key of it
    paper_id: int
    row: dict
    seal: dict
    source: dict  # {source_sha256, source, entry_class}, as ledger.paper.read_source
    files: dict[str, bytes]

    def wanted(self, *names: str) -> dict[str, bytes]:
        """As ledger.paper.paper_files: exact paths, or every path under a name ending in "/"."""
        return {path: content for path, content in self.files.items()
                if any(path == name or name.endswith("/") and path.startswith(name) for name in names)}


Send = Callable[[str, str, dict | None], tuple[int, dict]]


def _answer(send: Send, machine: str, path: str) -> dict:
    status, body = send("GET", path, None)
    if status != 200:
        error = body.get("error") if isinstance(body.get("error"), dict) else body
        code = error.get("code") if isinstance(error, dict) and isinstance(error.get("code"), str) else "PAPER_UNAVAILABLE"
        raise refuse("PAPER_REMOTE_UNREAD", f"{machine} answered {status} {code} for {path}")
    return body


def fetch(send: Send, machine: str, fingerprint: str, paper_id: int) -> Fetched:
    """The run's records on `machine` (its host key's `fingerprint`), every part checked against the listing's size and hash; PAPER_REMOTE_UNREAD when
    any does not arrive whole or does not match."""
    base = f"/api/paper/runs/{paper_id}/records"
    listed = _answer(send, machine, base)
    entries = listed.get("files")
    row, seal = listed.get("paper_run"), listed.get("seal")
    if (not isinstance(entries, list) or not entries or not isinstance(row, dict) or not isinstance(seal, dict)
            or row.get("paper_id") != paper_id or not isinstance(listed.get("entry_class"), str)
            or any(not isinstance(item, dict) or not isinstance(item.get("path"), str)
                   or type(item.get("size")) is not int or item["size"] < 0
                   or not isinstance(item.get("sha256"), str) or not SHA256.fullmatch(item["sha256"])
                   for item in entries)
            or entries[0]["path"] != SOURCE or len({item["path"] for item in entries}) != len(entries)
            or not all(_wanted(item["path"]) for item in entries[1:])
            or sum(item["size"] for item in entries) > MAX_TOTAL
            or not isinstance(row.get("image_ref"), str) or not IMAGE.fullmatch(row["image_ref"])
            or not isinstance(row.get("symbols"), list) or not row["symbols"]
            or not all(isinstance(symbol, str) and SYMBOL.fullmatch(symbol) for symbol in row["symbols"])):
        raise refuse("PAPER_REMOTE_UNREAD", f"{machine}'s records of paper run {paper_id} are malformed")
    found: dict[str, bytes] = {}
    for index, item in enumerate(entries):
        parts = []
        for part in range(max(1, -(-item["size"] // CHUNK))):
            body = _answer(send, machine, f"{base}/{index}/{part}")
            try:
                data = base64.b64decode(body["data"], validate=True)
            except (KeyError, TypeError, ValueError):
                raise refuse("PAPER_REMOTE_UNREAD", f"record {index} of paper run {paper_id} is malformed") from None
            if body.get("path") != item["path"] or body.get("offset") != part * CHUNK:
                raise refuse("PAPER_REMOTE_UNREAD", f"record {index} of paper run {paper_id} changed while read")
            parts.append(data)
        content = b"".join(parts)
        if len(content) != item["size"] or hashlib.sha256(content).hexdigest() != item["sha256"]:
            raise refuse("PAPER_REMOTE_UNREAD", f"record {item['path']} of paper run {paper_id} did not arrive whole")
        found[item["path"]] = content
    source = found.pop(SOURCE)
    if hashlib.sha256(source).hexdigest() != row.get("source_sha256"):
        raise refuse("PAPER_REMOTE_UNREAD", f"the source of paper run {paper_id} is not the one its run declares")
    return Fetched(machine, host_key(fingerprint), paper_id, row, seal, {"source_sha256": row["source_sha256"], "source": source,
                                               "entry_class": listed["entry_class"]}, found)
