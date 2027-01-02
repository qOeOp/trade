"""A new data generation, started by the version whose line needs it (docs/plans/data-generation-in-release-20261123.zh.md,
docs/plans/main-is-the-ledger-in-use-20261123.zh.md).

The research repository's (TRADE_RESEARCH_ORIGIN) `main` holds the ledger in use; a line (`v0.<minor>` before 1.0,
`v<major>` from 1.0; ledger/publish.py LINE) is one ledger, named by the tag `line/<line>` on its first commit. A
version of a later line than the host's ledger starts a new generation where it is deployed, even when its schema did
not change: the ledger's data is archived and the ledger starts empty. On a workstation its first start pushes the
repository's `main` to the branch named after the old line, checks it, and puts the new line's ledger on `main` in its
place; the release host waits until `main` holds the new line's ledger and the old line's branch its mirror's head,
then mirrors `main`. A schema change within a line is refused (the release workflow never lets one be released).

A workstation's ledger may have no repository at all (TRADE_RESEARCH_ORIGIN=local, LOCAL; ledger/service.py): the owner
lets research stay on the user's computer (docs/plans/product-distribution-20261208.zh.md §4.5, §12 row 12). Its line
is its line tag as for any ledger; a new generation publishes nothing, and its archives are its only copy of the
earlier lines, so they are never removed but for their market directory, which Binance gives back.

What both deployments share lives here: the version's own line and generations (`version`), where the host's ledger
publishes and which line it is on (`WHERE`, read in a container of the version's image), what to do about it
(`place`), which ledger a branch of the repository holds and whether it holds a commit (`probe`, `contains`, through
DoltHub's public SQL API, no credential), and the archive, run in a container of the version's service image
(`archiver`, `pruner`; `python -m deploy.generation`), since the release service may not write the data directory
itself. Archiving renames within `$TRADE_DATA` (one file system: `os.rename` only, never a copy) into
`$TRADE_DATA/archive/<UTC time>-<revision>/`. Both keep the volume of Dolt's data as a tgz before they remove it: a
workstation all of it (its writer ledger lives there), the release host all but the research mirror, which a fetch of
the old line's branch gives back; the Paper database in that volume has no other copy but its backup. Only the newest
archive stays whole: the others go once the new generation runs, but for a local ledger's (prune `keep_ledgers`). The market directory (`$TRADE_DATA/market`) goes into
the same archive, but its lock, only when its members were recorded under another universe rule than the version's
(market/universe.py RULE, raised only with a new line) or the version's line is the one whose import stores held months
differently (market/directory.py REBUILT_LINE): market import builds it anew from the deployment's range
(`TRADE_MARKET_ARGS`). Otherwise it stays, but for what the version no longer stores in it (market/directory.py retired:
a table of an earlier version, or one it stored otherwise, which market import builds anew), which goes into the archive's `market-retired/`.

`Generation` is the release host's part (deploy/release.py Release.apply); deploy/update.py is the setup container's.
"""

from collections.abc import Callable, Iterable
from datetime import datetime, UTC
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tomllib
import urllib.error
import urllib.parse
import urllib.request

from .durable import durable_json, sync_directory
from .names import volume
from .release_host import (FOLLOW_WAIT_SECONDS, JOURNAL_FORMAT, JOURNAL_REFUSED, LEDGER, MARKET_IMPORT, NOTICE_TEXT,
                           SERVICE_REF, VERSION, WEB, read_journal, revision)
from .refusals import ReleaseRefusal
from .paper_host import read_only, runner_names
from .services import Follow, images

ARCHIVE = "archive"  # $TRADE_DATA/archive/
ARCHIVE_NAME = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}\Z")  # only these are ever pruned
VOLUME = volume("dolt-data")  # Dolt's data directory (deploy/compose.yaml trade-dolt-data)
VOLUME_TGZ = "trade-dolt-data.tgz"
# What the ledger service leaves in $TRADE_DATA, each into its own archive folder. `dolt/paper` itself stays (Paper's
# containers bind mount it), and so do the other folders: only what they hold moves.
MOVED = (("dolt", "dolt"), ("dolt/paper", "dolt-paper"), ("ledgers", "ledgers"), ("dolt-backups", "dolt-backups"))
MARKET = "market"  # $TRADE_DATA/market, the market directory (deploy/compose.yaml); its archive folder too
MARKET_KEPT = "lock"  # the market directory's import lock stays: an import without TRADE_LOCKS opens it
RETIRED = "market-retired"  # the archive folder of what a kept market directory holds that the version no longer stores
JOURNAL = "generation.json"
# What earlier lines' ledgers counted (looks), for the new ledger's first start: in $TRADE_DATA/dolt-backups, which the
# ledger service mounts and a reset of a failed first start leaves alone (README.md here), and where it stays, so that a
# first start made again by hand finds it too; the next cutover archives it with the rest. It names the `line` it is for.
EARLIER_LOOKS = "earlier-looks.json"
# A cutover's steps: the data is being archived; it is archived and the ledger is being started; the new generation
# runs and older archives are being removed; done (kept until a version that reads it is routed, deploy/release.py).
# The release host takes one step per tick, so a tick stays within trade-release.service's TimeoutStartSec.
PHASES = ("archiving", "archived", "started", "done")
# DoltHub's answers (2026-11-23, read from public repositories): no such branch holds no ledger yet; a branch without
# the table holds something else; any other error is not an answer about the ledger.
NO_BRANCH = "query error: branch not found"
NO_TABLE = "query error: table not found: ledger_schema"
ARCHIVE_SECONDS = 600  # the release host's archive renames and packs the Paper database
API = "https://www.dolthub.com/api/v1alpha1/"
HOST = "https://doltremoteapi.dolthub.com/"
REPOSITORY = re.compile(re.escape(HOST) + r"[A-Za-z0-9_-]+/[A-Za-z0-9_-]+\Z")
LINE = re.compile(r"v(?:0\.([0-9]+)|([1-9][0-9]*))\Z")  # a version line: v0.<minor> before 1.0, v<major> from 1.0
TAG = "line/"  # a ledger's line tag, on its first commit
LINE_TAGS = f"SELECT tag_name, tag_hash FROM dolt_tags WHERE LEFT(tag_name, {len(TAG)}) = '{TAG}'"
COMMIT = re.compile(r"[0-9a-v]{32}\Z")
MAIN = "main"  # the repository's branch of the ledger in use
# Run in the version's service image: the line and generations of that version's code.
ORIGIN = ("import json\nfrom ledger import db, publish\nprint(json.dumps({'line': getattr(publish, 'LINE', None), "
          "'research': db.SCHEMA_VERSION, 'paper': db.PAPER_SCHEMA_VERSION}))")
# Run in the version's service image with the reader's profile: where the host's ledger publishes (publish.where).
WHERE = ("import json\nfrom ledger import db, publish\nprint(json.dumps(publish.where(db.load_profile('research'))))")
# Run in the version's service image by archiver: the archive, told by the version's own market code whether its
# cutover builds the market directory anew (market/directory.py stale) and what in it the version no longer stores (retired).
ARCHIVER_SCRIPT = ("import sys\nfrom deploy import generation\nfrom ledger import publish\nfrom market import directory, "
                   "universe\ngeneration.main(sys.argv[1:], lambda root: directory.stale(root, universe.RULE, publish.LINE), "
                   "directory.retired, directory.restored)")
MOUNTED = "/run/trade/dolt-data"  # where the archive container mounts the volume of Dolt's data
MIRROR = "research"  # the release host's mirror in VOLUME, left out of its tgz
LOCAL = "local"  # TRADE_RESEARCH_ORIGIN of a ledger kept on the user's computer, with no repository (ledger/service.py)


class OriginUnreadable(RuntimeError):
    """DoltHub's API did not answer about a repository."""


def parse(version: str) -> tuple[int, int, int]:
    """Product version `version`'s major, minor and patch: a later version compares greater."""
    found = VERSION.fullmatch(version)
    if found is None:
        raise ValueError(f"{version!r} is not X.Y.Z")
    return int(found[1]), int(found[2]), int(found[3])


def line(version: str) -> str:
    """The line of product version `version`: `v0.<minor>` before 1.0, `v<major>` from 1.0."""
    major, minor, _ = parse(version)
    return f"v0.{minor}" if major == 0 else f"v{major}"


def order(line: str) -> tuple[int, int]:
    """Where `line` comes among lines: a later line sorts after an earlier one."""
    found = LINE.fullmatch(line)
    if found is None:
        raise ValueError(f"{line!r} is not a version line")
    return (0, int(found[1])) if found[1] is not None else (int(found[2]), 0)


def _instant(value: object) -> datetime:
    """`value`, a time as `ledger looks` prints one (naive UTC); ValueError for any other spelling, so that equal
    windows are equal text."""
    found = datetime.fromisoformat(value) if isinstance(value, str) else None
    if found is None or found.tzinfo is not None or found.isoformat() != value:
        raise ValueError(f"{value!r} is not a time as `ledger looks` prints one")
    return found


def looks(value: object, before: str) -> list[dict]:
    """The rows of `value`, the looks earlier version lines' ledgers counted ({"looks": [{line, trade_start, trade_end,
    symbols, trials}]}, as `ledger looks` prints them), all of lines before `before`; ValueError when it is anything else:
    a count lost here would lower the holdout gate without a word."""
    rows = value.get("looks") if isinstance(value, dict) else None
    if not isinstance(rows, list):
        raise ValueError("it holds no looks")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"line", "trade_start", "trade_end", "symbols", "trials"}:
            raise ValueError("a row is not {line, trade_start, trade_end, symbols, trials}")
        symbols = row["symbols"]
        if not isinstance(symbols, list) or not all(isinstance(symbol, str) and re.fullmatch(r"[^,\s]+", symbol)
                                                    for symbol in symbols):
            raise ValueError("a row's symbols are not a list of contracts")
        if (not isinstance(row["line"], str) or not LINE.fullmatch(row["line"]) or not order(row["line"]) < order(before)
                or not symbols or symbols != sorted(set(symbols))
                or type(row["trials"]) is not int or not 0 < row["trials"] < 2 ** 31  # the column's INT
                or not _instant(row["trade_start"]) < _instant(row["trade_end"])):
            raise ValueError(f"a row of {row['line']} is not a count of an earlier line's looks")
        seen.add((row["line"], row["trade_start"], row["trade_end"], tuple(symbols)))
    if len(seen) != len(rows):
        raise ValueError("a window and its contracts are counted twice for one line")
    return rows


FIRST_COUNTED = 4  # v0.4, the first line whose ledger can still be counted


def uncounted(line: str, counted: Iterable[str]) -> str | None:
    """What a ledger of `line` that holds looks of the lines `counted` has to say of the earlier lines it holds none of,
    None when there is none. A count lost at any cutover shows here from then on. From 1.0 the v0 lines are named
    together, when it holds none of any: how many there were is not in a line's name."""
    major, minor, held = *order(line), set(counted)
    before = [f"v0.{n}" for n in range(FIRST_COUNTED, minor)] if major == 0 else [f"v{n}" for n in range(1, major)]
    lacking = [name for name in before if name not in held]
    if major and not any(name.startswith("v0.") for name in held):
        lacking.insert(0, "every v0 line")
    return (f"no looks at the market of {', '.join(lacking)} are counted here: right only for a line whose ledger never held "
            "this research, or counted none; else the holdout gate is lower than it should be") if lacking else None


def archive_name(sha: str, now: datetime | None = None) -> str:
    return f"{(now or datetime.now(UTC)):%Y%m%dT%H%M%SZ}-{sha[:12]}"


def version(docker, service: str, base: str) -> dict:
    """The research repository `base` (TRADE_RESEARCH_ORIGIN), the line of the ledger the version of service image
    `service` publishes and its two schema generations, from its own code (`docker(*args)` returns what the command
    printed)."""
    if base != LOCAL and not REPOSITORY.fullmatch(base):
        raise RuntimeError(f"TRADE_RESEARCH_ORIGIN does not name a DoltHub repository, or {LOCAL}")
    value = json.loads(docker("run", "--rm", "--network", "none", "--read-only", "--entrypoint", "python", service,
                              "-c", ORIGIN))
    if not isinstance(value.get("line"), str) or not LINE.fullmatch(value["line"]):
        raise RuntimeError("the version names no version line; this deployment does not move to it")
    return {**value, "origin": base}


def place(where: dict, wanted: dict) -> str:
    """What the version `wanted` (version()) does with the host's ledger, which publishes as `where` says
    (publish.where): "same" (its line: nothing), "cutover" (an earlier line: a new generation) or "unpublished" (it
    has not published or fetched yet: ask again after it has). Any other origin, a ledger without a line or of a later line raises: moving a ledger's
    public copy, or going back a line, is the user's."""
    remote, tracked, base, line = where.get("remote"), where.get("tracked"), wanted["origin"], wanted["line"]
    if not isinstance(tracked, list) or not all(isinstance(item, str) for item in tracked):
        raise RuntimeError("the ledger did not say which branches it tracks")
    if base == LOCAL and remote is not None:
        raise RuntimeError(f"the ledger publishes to {remote}, but TRADE_RESEARCH_ORIGIN is {LOCAL}; name that "
                           "repository there and prepare again; nothing was changed")
    if base == LOCAL:
        tracked = [MAIN]  # nothing to fetch: its line tag is its own
    elif remote != base:
        raise RuntimeError(f"the ledger publishes to {remote}, not to {base} (TRADE_RESEARCH_ORIGIN); nothing was "
                           "changed. Report it: moving a ledger's public copy is the user's decision")
    if other := [branch for branch in tracked if branch != MAIN]:
        raise RuntimeError(f"the ledger tracks {', '.join(other)} of {base}, not only {MAIN}; nothing was changed")
    if not tracked:
        return "unpublished"
    held = where.get("line")
    if not isinstance(held, str) or not LINE.fullmatch(held):
        raise RuntimeError("the ledger names no version line (no line tag); nothing was changed")
    if held == line:
        return "same"
    if order(held) < order(line):
        return "cutover"
    raise RuntimeError(f"the ledger is of line {held}, later than the version's {line}; a deployment does not go back "
                       "a line")


def _query(origin: str, ref: str, sql: str, opener) -> dict:
    """DoltHub's public SQL API's answer about branch or commit `ref` of repository `origin`."""
    request = urllib.request.Request(f"{API}{origin.removeprefix(HOST)}/{ref}?q={urllib.parse.quote(sql)}",
                                     headers={"User-Agent": "trade-deploy"})
    try:
        with opener(request, timeout=30) as response:
            value = json.load(response)
    except urllib.error.HTTPError as error:
        try:
            value = json.load(error)
        except ValueError:
            raise OriginUnreadable(f"DoltHub answered HTTP {error.code}") from None
        finally:
            error.close()
    except (OSError, ValueError) as error:
        raise OriginUnreadable(f"DoltHub did not answer ({type(error).__name__})") from None
    if not isinstance(value, dict):
        raise OriginUnreadable("DoltHub's answer is not an object")
    return value


def _unread(value: dict) -> OriginUnreadable:
    return OriginUnreadable(f"DoltHub answered {str(value.get('query_execution_status'))[:40]}: "
                            f"{str(value.get('query_execution_message'))[:200]}")


def probe(origin: str, branch: str = MAIN, opener=urllib.request.urlopen) -> tuple[str, str | None, str | None]:
    """Which research ledger DoltHub repository `origin`'s `branch` (main) holds: ("data", its schema version, its line
    or None without a line tag), ("empty", None, None) when the repository exists without that branch, ("other", None,
    None) when the branch holds no ledger, or ("absent", None, None) without the repository. Public repositories
    answer without a credential. Only those explicit answers count: OriginUnreadable for any other (a wrong "empty"
    would make a second ledger)."""
    value = _query(origin, branch, "SELECT version FROM ledger_schema WHERE singleton = 1", opener)
    status, message, rows = (value.get("query_execution_status"), value.get("query_execution_message"),
                             value.get("rows"))
    if (status == "Success" and isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict)
            and isinstance(rows[0].get("version"), (str, int))):
        return "data", str(rows[0]["version"]), line_of(origin, branch, opener)
    if status == "Error" and message == "no such repository":
        return "absent", None, None
    if status == "Error" and message == NO_BRANCH:
        return "empty", None, None
    if status == "Error" and message == NO_TABLE:
        return "other", None, None
    raise _unread(value)


def line_of(origin: str, branch: str, opener=urllib.request.urlopen) -> str | None:
    """The line tag on `branch`'s history (publish.ledger_line), None without one: every line tag of the repository,
    each looked up by hash in the branch's log (walking the log times out on DoltHub, measured)."""
    value = _query(origin, branch, LINE_TAGS, opener)
    rows = value.get("rows")
    if value.get("query_execution_status") != "Success" or not isinstance(rows, list):
        raise _unread(value)
    found = []
    for row in rows:
        name, commit = (row.get("tag_name"), row.get("tag_hash")) if isinstance(row, dict) else (None, None)
        if not isinstance(name, str) or not isinstance(commit, str) or not LINE.fullmatch(name.removeprefix(TAG)):
            raise OriginUnreadable(f"DoltHub listed a tag it should not: {str(row)[:100]}")
        if COMMIT.fullmatch(commit) and contains(origin, branch, commit, opener):
            found.append(name.removeprefix(TAG))
    if len(found) > 1:
        raise OriginUnreadable(f"{branch} of {origin} carries several line tags ({', '.join(sorted(found))})")
    return found[0] if found else None


def contains(origin: str, line: str, head: str, opener=urllib.request.urlopen) -> bool:
    """Whether DoltHub repository `origin`'s branch `line` holds commit `head` (False without that branch)."""
    if not COMMIT.fullmatch(head):
        raise RuntimeError(f"{head!r} is not a Dolt commit")
    value = _query(origin, line, f"SELECT COUNT(*) AS n FROM dolt_log WHERE commit_hash = '{head}'", opener)
    status, message, rows = (value.get("query_execution_status"), value.get("query_execution_message"),
                             value.get("rows"))
    if status == "Success" and isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict) \
            and str(rows[0].get("n")) in ("0", "1"):
        return str(rows[0]["n"]) == "1"
    if status == "Error" and message == NO_BRANCH:
        return False
    raise _unread(value)


def archiver(data: Path, name: str, service: str, source: str | None, skip: str | None = None) -> list[str]:
    """`docker` arguments that archive the ledger service's data under `data` into archive `name`, with root's read
    and write of any owner's files and nothing else, no network, from the version's own code. `source`: that volume's
    files too, but its database `skip`."""
    return ["run", "--rm", "--network", "none", "--user", "0:0", "--cap-drop", "ALL", "--cap-add", "DAC_OVERRIDE",
            "--security-opt", "no-new-privileges:true", "--mount", f"type=bind,src={data},dst={data}",
            *(("--mount", f"type=volume,src={source},dst={MOUNTED},readonly") if source else ()),
            "--workdir", "/opt/trade", "--entrypoint", "python", service, "-c", ARCHIVER_SCRIPT, "archive",
            str(data), name, *((MOUNTED, *((skip,) if skip else ())) if source else ())]


def archive_data(docker, data: Path, name: str, service: str, skip: str | None = None, source: str = VOLUME,
                 **options) -> str:
    """Archive the ledger service's data under `data` into archive `name` (archiver, with the files of volume
    `source` when it exists), then remove it, which the archive's tgz holds; what the archive printed (MARKET when it took the market
    directory). `docker(*args, **options)` returns what the command printed."""
    exists = source in docker("volume", "ls", "--format", "{{.Name}}").split()
    printed = docker(*archiver(data, name, service, source if exists else None, skip), **options)
    if exists:
        docker("volume", "rm", source)
    return printed


def pruner(data: Path, name: str, service: str, keep_ledgers: bool = False) -> list[str]:
    """`docker` arguments that remove every archive but `name` (with `keep_ledgers`, only their market directories)."""
    return ["run", "--rm", "--network", "none", "--user", "0:0", "--cap-drop", "ALL", "--cap-add", "DAC_OVERRIDE",
            "--security-opt", "no-new-privileges:true", "--mount", f"type=bind,src={data / ARCHIVE},dst={data / ARCHIVE}",
            "--workdir", "/opt/trade", "--entrypoint", "python", service, "-m", "deploy.generation", "prune", str(data),
            name, *(["ledgers"] if keep_ledgers else [])]


def archive(data: Path, name: str, volume: Path | None = None, skip: str | None = None,
            stale: Callable[[Path], bool] | None = None, retired: Callable[[Path], list[Path]] | None = None,
            restored: Callable[[Path], bool] | None = None) -> bool:
    """Move what MOVED names, and the market directory's contents (but its lock) when `stale` says this version builds
    it anew, else what `retired` says the version no longer stores in it (ARCHIVER_SCRIPT), into `data/archive/name`,
    by rename only; first the volume's files, but its top directory
    `skip`, as one tgz (written under a partial name, synced to disk, then renamed: the caller removes the volume after
    it). Every step can run again after an interruption; a source that is a link, on another file system or already
    archived is refused before anything moves. Whether market data went into the archive that market import builds
    anew: the market directory, or a table `restored` names."""
    target = data / ARCHIVE / name
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    for _, folder in MOVED:
        (target / folder).mkdir(mode=0o700, exist_ok=True)
    if volume is not None and not (target / VOLUME_TGZ).exists():
        partial = target / (VOLUME_TGZ + ".partial")
        with tarfile.open(partial, "w:gz") as out:
            out.add(volume, arcname=".", filter=lambda item: None if skip and item.name == f"./{skip}" else item)
        with partial.open("rb") as written:
            os.fsync(written.fileno())
        os.replace(partial, target / VOLUME_TGZ)
        sync_directory(target)
    for source in (*(source for source, _ in MOVED), MARKET):  # only $TRADE_DATA is mounted: a link dangles
        if (data / source).is_symlink():
            raise SystemExit(f"{data / source} is a symbolic link the archive cannot follow; nothing more was moved")
    market, moved = data / MARKET, target / MARKET
    if not moved.is_dir() and market.is_dir() and stale is not None and stale(market):
        moved.mkdir(mode=0o700)  # decided once: a resumed archive moves the rest
    moves = [(child, target / folder / child.name) for source, folder in MOVED if (data / source).is_dir()
             for child in sorted((data / source).iterdir()) if not (source == "dolt" and child.name == "paper")]
    if moved.is_dir() and market.is_dir():
        moves += [(child, moved / child.name) for child in sorted(market.iterdir()) if child.name != MARKET_KEPT]
    elif market.is_dir() and retired is not None and (old := retired(market)):
        (target / RETIRED).mkdir(mode=0o700, exist_ok=True)
        moves += [(child, target / RETIRED / child.name) for child in old]
    device = target.stat().st_dev
    for child, place in moves:  # all checked before the first rename, which would replace an archived file
        if child.lstat().st_dev != device:
            raise SystemExit(f"{child} is on another file system than {target}; nothing more was moved")
        if os.path.lexists(place):
            raise SystemExit(f"{place} is already archived and {child} would replace it; nothing more was moved")
    for child, place in moves:
        os.rename(child, place)
    return moved.is_dir() or restored is not None and (target / RETIRED).is_dir() and any(map(restored, (target / RETIRED).iterdir()))


def prune(data: Path, name: str, keep_ledgers: bool = False) -> list[str]:
    """Remove every archive this code named (ARCHIVE_NAME) but `name`; the names removed. With `keep_ledgers` (a
    ledger with no repository, whose archives are the only copy of its earlier lines) only their market directories
    go, which market import builds again from Binance, named `<archive>/<directory>`."""
    removed: list[str] = []
    if not (data / ARCHIVE).is_dir():
        return removed
    for path in sorted((data / ARCHIVE).iterdir()):
        if path.name != name and ARCHIVE_NAME.fullmatch(path.name) and path.is_dir() and not path.is_symlink():
            if not keep_ledgers:
                shutil.rmtree(path)
                removed.append(path.name)
                continue
            for part in (MARKET, RETIRED):
                if (path / part).is_dir() and not (path / part).is_symlink():
                    shutil.rmtree(path / part)
                    removed.append(f"{path.name}/{part}")
    return removed


class Generation:
    """The release host's cutover (deploy/release.py Release.apply). It waits, with one notice, until the public
    repository's `main` holds the new line's ledger of that version's schema (a workstation put it there) and the
    branch named after the mirror's line holds the mirror's head (the workstation archived the old line there); then
    it ends the old generation's Paper runs itself (`sealing`) and waits until each is sealed, no Paper runner runs,
    no Paper operation is in progress and Live is idle inside its account lock; then, with Paper's writes paused, it
    stops the ledger and market import and archives. Each later tick takes the next step from its
    journal (JOURNAL in the release state) before anything else: start both from the version's own definition, whose
    first start mirrors `main` afresh (nothing is merged into the old history), and check that the version reads the
    new ledger; then remove older archives. The release itself follows on the tick after."""

    def __init__(self, release):
        self.release, self.host = release, release.host
        self.journal = self.host.state / JOURNAL

    def read(self) -> dict | None:
        if not self.journal.exists():
            return None
        value = read_journal(self.journal, frozenset({"line", "revision", "service", "archive", "phase", "market"}))
        if (value["phase"] not in PHASES or not LINE.fullmatch(value["line"])
                or not ARCHIVE_NAME.fullmatch(value["archive"]) or value["market"] not in ("running", "stopped")):
            raise ReleaseRefusal(JOURNAL_FORMAT, JOURNAL_REFUSED)
        return value

    def write(self, value: dict) -> dict:
        durable_json(self.journal, value)
        return value

    def done(self) -> bool:
        """The host holds a new generation that the routed version may not read."""
        try:
            value = self.read()
        except RuntimeError:
            return False
        return value is not None and value["phase"] in ("started", "done")

    def finish(self, routed: str) -> None:
        """Every tick, once a version that reads the new generation is routed: its own or a later one."""
        value = self.read() if self.done() else None
        if value is not None and self.release.github.ancestor(value["revision"], routed):
            self.journal.unlink()
            sync_directory(self.host.state)

    def runners(self) -> list[str]:
        return runner_names(self.host.docker)

    def wait(self, sha: str, reason: str, text: str) -> None:
        print(f"Version {sha} waits for its new data generation: {text}", flush=True)
        self.release.waits[f"wait:generation:{sha}:{reason}"] = (
            f"Version {sha[:12]} starts a new data generation on this host and waits: {text} Nothing was changed or "
            "marked failed; every tick checks again (deploy/remote/README.md, A version that starts a new data "
            "generation).")

    def where(self, service: str) -> dict:
        """Where the host's ledger publishes (publish.where), read by the version's own code with the research
        reader's profile, in the container shape of its schema check (paper_host generations)."""
        paper = self.release.paper().host
        return json.loads(self.host.docker(*read_only(paper.common()), "--entrypoint", "python", service, "-c", WHERE,
                                           timeout=180))

    def due(self, target: dict, owner: str, ready: Callable[[], bool]) -> bool:
        """Whether version `target` is of another line than the host's ledger; if so it cuts over when it may, and the release waits for the next tick either way. It needs only the version's service image
        until it may act; `ready` then pulls the rest and says whether the version can be released (it printed why not)."""
        sha, service = target["revision"], target["service"]
        found = self.release.paper().host.generations(service)
        base = self.host.config.research_origin
        if not base or base == LOCAL:  # a mirror copies a repository; only a workstation keeps its ledger local
            if not found:
                return False
            self.wait(sha, "origin", "/etc/trade/remote.env names no TRADE_RESEARCH_ORIGIN, the DoltHub repository "
                                     "this host mirrors.")
            return True
        wanted = version(self.host.docker, service, base)
        where = self.where(service)
        how = place(where, wanted)
        if how == "unpublished":  # its line, so whether a schema change is a new line's, is known once it has
            self.wait(sha, "mirror", "the mirror has not fetched main yet.")
            return True
        if found and how != "cutover":
            named = " and ".join(sorted(found))
            self.wait(sha, "schema", f"it reads another schema generation of {named} within the host's line "
                                     f"{wanted['line']}; a schema change needs a new line (a new minor version before "
                                     "1.0), so this version cannot be deployed here.")
            return True
        if how == "same":
            return False
        print(f"Version {target['revision']} publishes a ledger of line {wanted['line']} on main of {base}; the host's "
              f"ledger is of line {where.get('line') or '?'} and tracks {', '.join(where['tracked'])}: {how}",
              flush=True)
        self.cut(target, owner, ready, wanted, where)
        return True

    def held(self, sha: str, wanted: dict, branch: str, head: str) -> bool:
        """Whether `main` of the research repository holds the ledger of the version's line (and schema generation)
        and its `branch` the mirror's `head`; otherwise wait."""
        try:
            state, schema, line = probe(wanted["origin"])
            published = state == "data" and line == wanted["line"] and schema == str(wanted["research"])
            kept = published and contains(wanted["origin"], branch, head)
        except OriginUnreadable as error:
            self.wait(sha, "dolthub", f"{error} about {wanted['origin']}.")
            return False
        if not published:
            self.wait(sha, "published", f"main of its public repository {wanted['origin']} holds no ledger of line "
                                        f"{wanted['line']} and schema generation {wanted['research']} yet. A "
                                        "workstation's update puts it there.")
        elif not kept:
            self.wait(sha, "held", f"{branch} of {wanted['origin']} does not hold the mirror's head {head} yet. A "
                                       "workstation's update keeps the old line there.")
        return kept

    def cut(self, target: dict, owner: str, ready: Callable[[], bool], wanted: dict, where: dict) -> None:
        sha, service = target["revision"], target["service"]
        if not self.held(sha, wanted, where["line"], where["head"]) or not ready() or self.sealing(sha):
            return
        self.release.github.ensure(target)
        self.release.live.prepare(owner, target)

        def start(held_lock) -> None:
            market ="running" if self.host.follower(MARKET_IMPORT) is not None else "stopped"
            journal = self.write({"line": wanted["line"], "revision": sha, "service": service,
                                  "archive": archive_name(sha), "phase": "archiving", "market": market})
            print(f"Starting line {wanted['line']} from {wanted['origin']}; archiving into "
                  f"{self.host.config.data / ARCHIVE / journal['archive']}", flush=True)
            self.step(journal, held_lock)

        self.hold(sha, WEB + sha, service, start)

    def sealing(self, sha: str) -> bool:
        """End the old generation's Paper runs once nothing else holds the cutover back (the owner, 2026-12-01,
        「要改的」): each run the routed controller has not sealed is asked to stop (paper_host.open_runs), which
        cancels its working orders and seals it with its journal and runner log into the Paper database the archive
        keeps. True, with one notice per run, until none is open and no runner runs; the hold then checks Paper and
        Live again."""
        try:
            runs = self.release.paper().host.stop_runs()
        except RuntimeError as error:
            self.wait(sha, "paper", f"{error}.")
            return True
        for run in runs:
            candidate = run.get("candidate")
            named = f" ({candidate})" if isinstance(candidate, str) and NOTICE_TEXT.fullmatch(candidate) else ""
            refused = (f" Its stop answered HTTP {run['stop']}; the next tick asks again."
                       if run.get("stop") not in (None, 202) else "")
            print(f"Version {sha} ends Paper run {run['id']}{named} of the old data generation", flush=True)
            self.release.waits[f"wait:generation:{sha}:sealed:{run['id']}"] = (
                f"Version {sha[:12]} starts a new data generation on this host and ends the old generation's Paper "
                f"run {run['id']}{named}: its stop cancels the run's working orders and seals it with its journal and "
                f"runner log, which the archive keeps with the old ledger.{refused} The cutover goes on once every "
                "run is sealed (deploy/remote/README.md, A version that starts a new data generation).")
        if not runs and (busy := self.runners()):
            self.wait(sha, "paper", f"{len(busy)} Paper runner(s) still run ({', '.join(busy)}) though the routed "
                                    "controller holds no open run; their containers mount the Paper directory the "
                                    "cutover archives.")
            return True
        return bool(runs)

    def hold(self, sha: str, live: str, service: str | None, body, resumed: bool = False) -> None:
        """Run `body(held)` in Follow.hold, otherwise wait with a notice. A `resumed` archive stopped the ledger itself,
        after it read that no Paper operation was in progress: with the ledger down Paper's lock and listing cannot be
        read and no operation can begin, so it goes on without them (the user, 2026-11-23, qOeOp/trade#3493)."""
        Follow(self.release, None).hold(
            live, service, lambda held, _: body(held),
            lambda busy: self.wait(sha, "live", f"{busy}.") if busy else
            self.wait(sha, "paper", "a Paper operation is in progress, or the execution interface it is read through "
                                    "(compose service exec) is not running."),
            lambda: resumed and self.host.follower(LEDGER) is None, self.runners)

    def resume(self, control: str) -> bool:
        """Take the next step of a cutover a tick left (its journal), before the tick recovers or releases anything:
        the ledger may be stopped and its data half moved. One step per tick; True when it took one or waited."""
        journal = self.read()
        if journal is None or journal["phase"] == "done":
            return False
        if journal["revision"] != control:  # a newer control took over: it starts its own version's ledger
            target = self.release.github.approved()
            if target["revision"] != control or target["service"] is None:
                raise ReleaseRefusal("a data generation cutover is pending for another version; left for the operator",
                                     "data generation cutover pending for another version")
            if version(self.host.docker, target["service"], self.host.config.research_origin)["line"] \
                    != journal["line"]:
                raise ReleaseRefusal("a data generation cutover is pending for another line; left for the operator",
                                     "data generation cutover pending for another line")
            if journal["phase"] == "archiving":  # the hold below reads its control's configuration
                self.release.live.prepare(revision(self.host.disk_route()), target)
            journal = self.write({**journal, "revision": control, "service": target["service"]})
        print(f"Continuing the data generation cutover from its {journal['phase']} step", flush=True)
        if journal["phase"] == "archiving":  # it stops services: the same hold as the first pass
            self.hold(journal["revision"], WEB + journal["revision"], journal["service"],
                      lambda held: self.step(journal, held), resumed=True)
        elif journal["phase"] == "archived":
            paper = self.release.paper().host
            paper.switch(paper.disk_route(), "all")
            try:
                self.step(journal, lambda: None)
            finally:
                paper.normalize()
        else:
            self.release.paper().host.normalize()  # a tick killed in the step before left Paper's writes paused
            self.step(journal, lambda: None)
        return True

    def step(self, journal: dict, held) -> None:
        """One step of the cutover from the journal's phase; each can run again after an interruption."""
        sha, service, data = journal["revision"], journal["service"], self.host.config.data
        if journal["phase"] == "archiving":
            for name in (MARKET_IMPORT, LEDGER):
                if self.host.exists(name):
                    self.host.docker("stop", "--time", "60", name, timeout=180)
            if self.host.exists(LEDGER):
                self.host.docker("rm", LEDGER)  # it holds the volume
            held()
            # The tgz holds all but the mirror.
            taken = archive_data(self.host.docker, data, journal["archive"], service, MIRROR,
                                 timeout=ARCHIVE_SECONDS).split() == [MARKET]
            # What the archive took of the market is built anew by market import, even one that was stopped.
            self.write({**journal, "phase": "archived", **({"market": "running"} if taken else {})})
            print(f"Archived the ledger's data in {data / ARCHIVE / journal['archive']}; the next tick starts the "
                  "new generation's ledger", flush=True)
        elif journal["phase"] == "archived":
            files = self.host.definition(service, sha)
            env = images(self.release.github, {"revision": sha, "service": service})
            # Compose runs with --pull never, and a settled tick's prune removes service images no container uses:
            # the admitted image read at the handover may be gone by now.
            self.host.pull(service, SERVICE_REF, sha)
            # No --force-recreate: a ledger a resumed cutover finds already started is waited for, never restarted
            # in the middle of its first start.
            self.host.compose(files, "up", "--detach", "--no-deps", "--pull", "never", "--wait", "--wait-timeout",
                              str(FOLLOW_WAIT_SECONDS), "ledger", env=env, timeout=FOLLOW_WAIT_SECONDS + 180)
            if journal["market"] == "running":
                self.host.compose(files, "up", "--detach", "--no-deps", "--pull", "never", "market-import", env=env)
            if self.release.paper().host.generations(service):
                raise ReleaseRefusal("the new data generation's ledger is not the version's schema generation",
                                 "the new data generation's ledger does not hold the version's schema generation")
            self.write({**journal, "phase": "started"})
            print(f"Data generation cutover started for {sha}; the next tick removes older archives", flush=True)
        elif journal["phase"] == "started":
            removed = self.host.docker(*pruner(data, journal["archive"], service), timeout=1800)
            self.write({**journal, "phase": "done"})
            print(f"Data generation cutover done; archived in {data / ARCHIVE / journal['archive']}"
                  + (f", removed older archives {removed}" if removed else ""), flush=True)


def version_line(source, sha: str) -> str:
    """The line of the version at commit `sha` of the release source (its pyproject.toml)."""
    return line(tomllib.loads(source.git("show", f"{sha}:pyproject.toml"))["project"]["version"])


def new_line(source, routed: str) -> bool:
    """Whether the admitted version is of another line than the routed revision: until it is routed its new data
    generation is pending, and DoltHub's `main` may already hold that line's ledger."""
    return version_line(source, source.approved()["revision"]) != version_line(source, routed)


def main(argv: list[str], stale: Callable[[Path], bool] | None = None,
         retired: Callable[[Path], list[Path]] | None = None, restored: Callable[[Path], bool] | None = None) -> None:
    """Inside the version's service image (archiver, pruner): `archive DATA NAME [VOLUME [SKIP]]` (the market directory
    when `stale` says so, else what `retired` names in it: ARCHIVER_SCRIPT) or `prune DATA NAME [ledgers]` (keep_ledgers)."""
    if len(argv) >= 3 and not ARCHIVE_NAME.fullmatch(argv[2]):
        raise SystemExit(f"{argv[2]} is not an archive name")
    if len(argv) in (3, 4, 5) and argv[0] == "archive":
        if archive(Path(argv[1]), argv[2], Path(argv[3]) if len(argv) > 3 else None,
                   argv[4] if len(argv) == 5 else None, stale, retired, restored):
            print(MARKET)
    elif argv[:1] == ["prune"] and (len(argv) == 3 or (len(argv) == 4 and argv[3] == "ledgers")):
        print(" ".join(prune(Path(argv[1]), argv[2], keep_ledgers=len(argv) == 4)))
    else:
        raise SystemExit("usage: python -m deploy.generation archive DATA NAME [VOLUME [SKIP]] | prune DATA NAME "
                         "[ledgers]")


if __name__ == "__main__":
    main(sys.argv[1:])
