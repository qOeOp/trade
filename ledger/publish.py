"""The public copy of a database on its `origin` remote (`ledger.publish`, `ledger.set_remote`).

A research ledger with an `origin` is public (one kept on this computer only has none until the user names one,
ledger/service.py LOCAL): it is pushed to its DoltHub repository by the service administrator,
in the compose ledger service's rounds (`ledger/service.py`) or by `ledger publish`; commands that change it only
commit locally. The repository's `main` holds the ledger in use (docs/plans/main-is-the-ledger-in-use-20261123.zh.md):
the local branch `main` is pushed as `main`, and only that branch is ever fetched (an explicit refspec, never the
remote's default `refs/heads/*`, which would copy every archived line's data; a fetch also brings the tags on the
fetched history, measured on Dolt 2.7.2). A ledger names its version line (deploy/generation.py) by the tag
`line/<line>` on its first commit, made with it (db.ledger_schema) and pushed with its first publication.

A publish pushes the branch without force and then
fetches to check that the remote's head contains the local one read before the push: it is that head,
or descends from it when another writer on the same service committed between the head read and the
push (the push names the branch, so it carried both commits). A remote's head this ledger lacks is another
writer's on the remote, refused even while it only adds to the local history (#6605). Publishes of one database are serialized
on its service by a named lock (`<database>/publish`), so concurrent publishers do not race their pushes;
one that finds the head already published by another skips the branch push after the fetch confirms
it. A rejected push is judged by that fetch too, before the rejection: a remote containing the local
head is published, a remote whose history is no ancestor of the local head, nor part of the local branch, is
refused (`PUBLISH_REJECTED`) and nothing is pushed after it, and anything else is `PUBLISH_FAILED`, to
publish again. A ledger of another line than this code's is not published.

`replace` is the one forced push: a new line's first ledger takes `main` from the previous line's, which `archive`
has pushed to the branch named after that line and checked (ledger/service.py bootstrap). Archive branches are
pushed without force, so an archived line is never rewritten.

The service runs with its own Dolt home (`<service>/home`), so the user's DoltHub key from `dolt
login` is copied there when an https remote is set. The service reads that key only when it starts
(measured on 2.4.2; not measured on 2.7.2, which needs a DoltHub login), so a key installed while it runs is named as needing a restart. A database that is not active publishes only to
a local `file://` remote, never to a public one.
"""

from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time

import pymysql

from deploy.generation import LINE_TAGS, TAG as LINE_TAG, line, order
from ledger import db, server
from shared.errors import Refusal
from shared.files import atomic_write
from shared.refusals import refuse
from shared.version import product_version


PUBLISH_WAIT = 300  # seconds a publish waits for another publish of the database; a DoltHub push takes ~10 s
HOST = "https://doltremoteapi.dolthub.com/"
REPOSITORY = r"[A-Za-z0-9_-]+/[A-Za-z0-9_-]+"  # owner/repository
DOLTHUB = re.compile(re.escape(HOST) + REPOSITORY)  # the one DoltHub remote form: publish and the mirror accept it
LINE = line(product_version())  # this code's version line: the line of the ledgers it publishes
TAG = db.line_tag()  # the tag on the first commit of a ledger of LINE
# What a fetch of main answers when origin does not hold it: no branch at all, or no main (Dolt 2.7.2).
UNPUBLISHED = ("no branches found", "invalid ref spec")
TRACKING = f"remotes/{server.REMOTE}/{db.BRANCH}"  # origin's main as last fetched
BRANCHES = f"refs/heads/{db.BRANCH}:refs/{TRACKING}"  # the one branch ever fetched; named, so a missing one fails
PUSHED = f"{db.BRANCH}:{db.BRANCH}"
COMMIT = re.compile(r"[0-9a-v]{32}\Z")


def ledger_line(select) -> str | None:
    """The line of the ledger whose main `select(statement)` reads (rows as tuples): the line tag on a commit of its
    history, None without one. Two would make the line ambiguous: refused. Each tag is looked up by hash, never by
    walking the history (DoltHub's SQL API times out on that over a few thousand commits, measured)."""
    found = []
    for name, commit in select(LINE_TAGS):
        if COMMIT.fullmatch(commit) and int(select(f"SELECT COUNT(*) FROM dolt_log WHERE commit_hash = '{commit}'")
                                            [0][0]):
            found.append(name.removeprefix(LINE_TAG))
    if len(found) > 1:
        raise refuse("LEDGER_UNKNOWN", f"the ledger carries several line tags ({', '.join(sorted(found))})")
    return found[0] if found else None


def cursor_line(cursor) -> str | None:
    return ledger_line(lambda statement: server.cursor_rows(cursor, statement))


def _tracked(cursor) -> list[str]:
    """The branches of origin the selected database tracks."""
    prefix = f"remotes/{server.REMOTE}/"
    return sorted(name.removeprefix(prefix) for (name,) in server.cursor_rows(
        cursor, "SELECT name FROM dolt_remote_branches") if name.startswith(prefix))


# Each earlier line's ledger is the branch of its line on origin (archive). A service of a public ledger fetches those
# branches read-only (fetch_archives) as refs/remotes/lines/<line>, never origin's: a ledger tracks origin's `main`
# alone, which publish checks. Reading one (ledger sql --line) informs hypotheses only; nothing is written from it.
ARCHIVES = "lines"


FIRST_ARCHIVED = 5  # v0.5, the first line archived as a branch (when v0.6 started, #3489)


def earlier_lines() -> list[str]:
    """The archived lines before this code's: v0.5 to the minor before, before 1.0; from 1.0, v1 to the major before
    (the last v0 line's archive is then read by its name)."""
    found = re.fullmatch(r"v0\.([0-9]+)|v([1-9][0-9]*)", LINE)
    assert found is not None
    return [f"v0.{minor}" for minor in range(FIRST_ARCHIVED, int(found[1]))] if found[1] else [
        f"v{major}" for major in range(1, int(found[2]))]


def archive_ref(line: str) -> str:
    return f"remotes/{ARCHIVES}/{line}"


def fetch_archives(profile: db.LedgerProfile) -> dict:
    """Fetch each earlier line's branch of a DoltHub origin not fetched yet, one at a time (one missing fails its own
    fetch only); an archived line is never rewritten, so one fetched is never fetched again. `fetched` are those this
    call fetched, `missing` those origin does not hold; without a DoltHub origin it fetches nothing."""
    fetched, missing = [], []
    conn = server.admin(profile)
    try:
        with conn.cursor() as cursor:
            url = server.origin(cursor)
            if url is None or not DOLTHUB.fullmatch(url):
                return {"remote": url, "fetched": [], "missing": []}
            held = {name for (name,) in server.cursor_rows(cursor, "SELECT name FROM dolt_remote_branches")}
            for earlier in earlier_lines():
                if archive_ref(earlier) in held:
                    continue
                try:
                    cursor.execute("CALL DOLT_FETCH(%s, %s)", (server.REMOTE,
                                                              f"refs/heads/{earlier}:refs/{archive_ref(earlier)}"))
                    cursor.fetchall()
                    fetched.append(earlier)
                except pymysql.MySQLError as exc:
                    if not any(text in str(exc.args[1] if len(exc.args) > 1 else exc) for text in UNPUBLISHED):
                        raise
                    missing.append(earlier)
    finally:
        conn.close()
    return {"remote": url, "fetched": fetched, "missing": missing}


def where(profile: db.LedgerProfile) -> dict:
    """Where the database publishes, read with its reader account and no schema check (a deployment asks this of a
    ledger another version made): its origin's URL (None without one), the branches of origin it tracks (a published
    or fetched ledger tracks `main`), its line (its line tag, None without one) and
    its local head."""
    config = server.service_config(profile.service_root) or {}
    accounts = config.get("databases", {}).get(profile.database, {})
    if "reader" not in accounts:
        raise refuse("LEDGER_UNKNOWN", f"the service of {profile.name} has no reader account for {profile.database}")
    raw = server.patient_connection(config, user=accounts["reader"]["user"], password=accounts["reader"]["password"],
                                    database=f"{profile.database}/{db.BRANCH}", autocommit=True, connect_timeout=5,
                                    read_timeout=60, write_timeout=60)
    try:
        with raw.cursor() as cursor:
            url = server.cursor_rows(cursor, "SELECT url FROM dolt_remotes WHERE name = %s", (server.REMOTE,))
            tracked = _tracked(cursor)
            head = _local_head(cursor)
            ledger = cursor_line(cursor)
    finally:
        raw.close()
    return {"remote": url[0][0] if url else None, "head": head, "tracked": tracked, "line": ledger}


def state(conn: db.LedgerConnection) -> dict:
    """Where the database is published and whether origin's last known head differs from the local branch, on a
    reader's branch connection (local reads only; no network). A version's database lists no remotes (measured), so this reads the
    branch. It is unpublished when origin lacks a local commit: an origin ahead of the local branch holds them all.
    Then `behind_seconds` is the age of the oldest commit origin lacks (None when origin holds no branch).
    `diverged` says origin's head is no ancestor of the local one: its history changed elsewhere, which a retry
    cannot settle. A reader's profile (kind None) may be a mirror's between its fetch and its fast-forward, so to it an
    origin that is only ahead is not diverged. All of it derives from the two heads."""
    found = conn.rows("SELECT url FROM dolt_remotes WHERE name = %s", (server.REMOTE,))
    if not found:
        return {"remote": None, "unpublished": False, "behind_seconds": None, "diverged": False}
    # Origin's first: a write published between the two reads is then behind for a moment, never ahead.
    remote = conn.rows("SELECT hash FROM dolt_remote_branches WHERE name = %s", (TRACKING,))
    local = conn.rows("SELECT hash FROM dolt_branches WHERE name = %s", (db.BRANCH,))
    unpublished, behind, diverged = list(local) != list(remote), None, False
    if unpublished and remote:
        with conn.raw.cursor() as cursor:
            if _ancestor(cursor, local[0][0], remote[0][0]):
                unpublished, diverged = False, conn.profile.kind is not None
            else:
                diverged = not _ancestor(cursor, remote[0][0], local[0][0])
        if unpublished and not diverged:
            behind = conn.rows("SELECT TIMESTAMPDIFF(SECOND, MIN(date), UTC_TIMESTAMP()) FROM dolt_log(%s)",
                               (f"{remote[0][0]}..{local[0][0]}",))[0][0]
    return {"remote": found[0][0], "unpublished": unpublished, "behind_seconds": behind, "diverged": diverged}


def _allowed(profile: db.LedgerProfile, url: str) -> None:
    if url.startswith("file://"):
        return
    if profile.kind != "active":
        raise refuse("PUBLISH_FORBIDDEN", f"{profile.name} is a {profile.kind} database; it publishes only to a local "
                     "file:// remote", missing=(url,))
    if not DOLTHUB.fullmatch(url):
        raise refuse("REMOTE_INVALID", f"{url} is neither a DoltHub repository nor a file:// remote",
                     expected="https://doltremoteapi.dolthub.com/<owner>/<repository> or file:///<path>")


def _user_dolt() -> Path:
    return Path(os.environ.get("DOLT_ROOT_PATH") or Path.home()).expanduser() / ".dolt"


def install_key(service_root: Path, source: Path) -> tuple[str, bool]:
    """Copy the DoltHub key of the Dolt home `source` (a `dolt login` ~/.dolt) into the Dolt home of the
    service at `service_root` and name it there; whether that changed anything."""
    changed = False
    try:
        key = json.loads((source / "config_global.json").read_text(encoding="utf-8"))["user.creds"]
        data = (source / "creds" / f"{key}.jwk").read_bytes()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise refuse("DOLTHUB_CREDENTIALS", f"no DoltHub key from `dolt login` under {source}",
                     missing=(str(source / "creds"),)) from exc
    home = Path(service_root) / "home" / ".dolt"
    (home / "creds").mkdir(mode=0o700, parents=True, exist_ok=True)
    target = home / "creds" / f"{key}.jwk"
    if not target.exists() or target.read_bytes() != data:  # an unchanged key keeps its install time
        atomic_write(target, data, 0o600)
        changed = True
    config_path = home / "config_global.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        config = {}
    if config.get("user.creds") != key:
        atomic_write(config_path, json.dumps({**config, "user.creds": key}).encode(),
                     stat.S_IMODE(config_path.stat().st_mode) if config_path.exists() else None)
        changed = True
    return key, changed


def _managed(profile: db.LedgerProfile) -> bool:
    config = server.service_config(profile.service_root)
    return config is not None and server.managed(config)


def _key_after_start(profile: db.LedgerProfile) -> bool:
    """Whether the running service started before its DoltHub key was installed (`server.pid` is
    written at start), so it does not have the key yet."""
    root = Path(profile.service_root)
    home = root / "home" / ".dolt"
    try:
        key = json.loads((home / "config_global.json").read_text(encoding="utf-8"))["user.creds"]
        installed = max((home / "creds" / f"{key}.jwk").stat().st_mtime, (home / "config_global.json").stat().st_mtime)
        return server.server_pid(root) is not None and installed > (root / "server.pid").stat().st_mtime
    except (OSError, ValueError, KeyError, TypeError):
        return False


def set_remote(profile: db.LedgerProfile, url: str, credentials: Path | None = None) -> dict:
    """Name `url` the database's origin (once; another origin is REMOTE_MISMATCH) and, for DoltHub,
    install the key of the Dolt home `credentials` (the user's own by default) in the service's Dolt home;
    `restart_required` says the running service must be restarted to use it."""
    _allowed(profile, url)
    key: str | None
    key, changed = (None, False) if url.startswith("file://") else install_key(Path(profile.service_root),
                                                                              credentials or _user_dolt())
    conn = server.admin(profile)
    try:
        with conn.cursor() as cursor:
            existing = server.origin(cursor)
            if existing is not None and existing != url:
                raise refuse("REMOTE_MISMATCH", f"{profile.database} already publishes to {existing}, not {url}",
                             missing=(url,))
            if existing is None:
                cursor.execute("CALL DOLT_REMOTE('add', %s, %s)", (server.REMOTE, url))
    finally:
        conn.close()
    return {"database": profile.database, "remote": url, "credentials": key, "added": existing is None,
            # A service compose runs keeps no start time here: a key it did not have needs a restart.
            "restart_required": key is not None and (changed if _managed(profile) else _key_after_start(profile))}


def name_and_publish(profile: db.LedgerProfile, url: str, credentials: Path | None = None) -> tuple[dict, dict]:
    """Name `url` the origin and publish to it; an origin named here that took nothing is forgotten, so a mistyped
    repository or a key without access can be corrected. The results of `publish` and `set_remote`."""
    named = set_remote(profile, url, credentials)
    try:
        return publish(profile), named
    except Refusal:
        if named["added"]:
            conn = server.admin(profile)
            try:
                with conn.cursor() as cursor:
                    cursor.execute("CALL DOLT_REMOTE('remove', %s)", (server.REMOTE,))
            finally:
                conn.close()
        raise


def _push(cursor, profile: db.LedgerProfile, url: str, ref: str, force: bool = False) -> None:
    try:
        cursor.execute("CALL DOLT_PUSH(%s, %s, %s)" if force else "CALL DOLT_PUSH(%s, %s)",
                       ("--force", server.REMOTE, ref) if force else (server.REMOTE, ref))
        cursor.fetchall()
    except pymysql.MySQLError as exc:
        text = str(exc.args[1] if len(exc.args) > 1 else exc)
        if "rejected" in text or "non-fast-forward" in text:
            raise refuse("PUBLISH_REJECTED", f"{url} refused {ref} of {profile.database}: its history is not an "
                         "ancestor of the local one; nothing was forced", missing=(url,)) from exc
        denied = " Its DoltHub account must be able to write this repository." if "PermissionDenied" in text else ""
        restart = (" If its DoltHub key was installed after the service started, the service reads it only at "
                   "start: restart it (`docker compose -p trade-ide restart ledger`) and publish again." if _managed(profile) else
                   " The running service started before its DoltHub key was installed and reads it only at "
                   "start: restart it (`ledger service stop`, then `ledger service start`) and publish again."
                   if _key_after_start(profile) else "")
        raise refuse("PUBLISH_FAILED", f"pushing {ref} of {profile.database} to {url} failed: {text.strip()}.{denied}{restart}",
                     missing=(url,)) from exc


def unpublished(profile: db.LedgerProfile) -> bool:
    return where_published(profile)["unpublished"]


def where_published(profile: db.LedgerProfile) -> dict:
    with db.connect(profile, "reader") as conn:
        return state(conn)


def _remote_head(cursor) -> str | None:
    found = server.cursor_rows(cursor, "SELECT hash FROM dolt_remote_branches WHERE name = %s", (TRACKING,))
    return found[0][0] if found else None


def _fetch(cursor, url: str) -> str | None:
    """Fetch origin's `main`; the remote's head of it. A remote without branches or without it (named
    explicitly, the branch spec fails rather than keeping the last tracking head) has no head."""
    try:
        cursor.execute("CALL DOLT_FETCH(%s, %s)", (server.REMOTE, BRANCHES))
        cursor.fetchall()
        return _remote_head(cursor)
    except pymysql.MySQLError as exc:
        if any(text in str(exc.args[1] if len(exc.args) > 1 else exc) for text in UNPUBLISHED):
            return None
        raise refuse("PUBLISH_FAILED", f"{url} could not be fetched to check the push", missing=(url,)) from exc


def _local_head(cursor) -> str:
    (head,), = server.cursor_rows(cursor, "SELECT hash FROM dolt_branches WHERE name = %s", (db.BRANCH,))
    return head


def _ancestor(cursor, older: str, newer: str) -> bool:
    try:
        return server.cursor_rows(cursor, "SELECT DOLT_MERGE_BASE(%s, %s)", (older, newer))[0][0] == older
    except pymysql.MySQLError:  # unrelated histories have no merge base
        return False


def _contains(cursor, remote: str | None, head: str) -> bool:
    """Whether the remote's head is the local `head` or descends from it."""
    return remote is not None and (remote == head or _ancestor(cursor, head, remote))


def _own_line(cursor, profile: db.LedgerProfile) -> None:
    """Only a ledger of this code's line is published: one of another line belongs to another version."""
    found = cursor_line(cursor)
    if found != LINE:
        raise refuse("PUBLISH_FAILED", f"{profile.database} is a ledger of line {found or 'unknown (no line tag)'}, "
                     f"not {LINE}; nothing was published", missing=(TAG,))


def _locked(cursor, profile: db.LedgerProfile, timed) -> None:
    serial = f"{profile.database}/publish"
    if timed("lock", server.cursor_rows, cursor, "SELECT GET_LOCK(%s, %s)", (serial, PUBLISH_WAIT))[0][0] != 1:
        raise refuse("PUBLISH_FAILED", f"another publish of {profile.database} held {serial} for "
                     f"{PUBLISH_WAIT} s; nothing was published", missing=(serial,))


def _session(profile: db.LedgerProfile, config: dict | None, step, tracked: bool = False) -> dict:
    """Run `step(cursor, url, head, timed)` on an admin connection holding the database's publish lock, after the
    remote, its host, `main`'s tracking (`tracked`) and the ledger's line are checked; `step` returns the result's
    own fields. `seconds` of the result is the wall time of each stage (waiting for the lock, the pushes, the
    fetches)."""
    seconds = dict.fromkeys(("lock", "push", "fetch"), 0.0)

    def timed(stage: str, call, *args):
        start = time.monotonic()
        try:
            return call(*args)
        finally:
            seconds[stage] += time.monotonic() - start

    conn = server.admin(profile, config)
    try:
        with conn.cursor() as cursor:
            url = server.origin(cursor)
            if url is None:
                raise refuse("REMOTE_UNSET", f"{profile.database} has no {server.REMOTE} remote", missing=(server.REMOTE,))
            _allowed(profile, url)
            _locked(cursor, profile, timed)
            if tracked and (other := [branch for branch in _tracked(cursor) if branch != db.BRANCH]):
                raise refuse("PUBLISH_FAILED", f"{profile.database} tracks {', '.join(other)} of {url}; this version "
                             f"publishes line {LINE} only as {db.BRANCH}, so nothing was published", missing=(url,))
            _own_line(cursor, profile)
            result = step(cursor, url, _local_head(cursor), timed)
    finally:
        conn.close()  # also releases the publish lock
    return {"database": profile.database, "remote": url, "branch": db.BRANCH, "line": LINE, **result,
            "seconds": {stage: round(value, 3) for stage, value in seconds.items()}}


def publish(profile: db.LedgerProfile, config: dict | None = None) -> dict:
    """Push the branch and check by a fetch that the remote's head contains the local one read before the
    push, holding the database's publish lock. `head` of the result is the remote's head after that check. The
    first publication to a remote without `main` pushes the ledger's line tag first. `config` is the service's
    while a first start has not written its service.json."""
    def step(cursor, url: str, head: str, timed) -> dict:
        before = _remote_head(cursor)
        # A head another publish has pushed is confirmed by a fetch, and so is a remote never fetched yet.
        published = timed("fetch", _fetch, cursor, url) if before in (head, None) else before
        if published != head:
            rejected = None
            try:
                if published is None:
                    timed("push", _push, cursor, profile, url, TAG)
                timed("push", _push, cursor, profile, url, PUSHED)
            except Refusal as exc:
                if exc.code != "PUBLISH_REJECTED":
                    raise
                rejected = exc
            published = timed("fetch", _fetch, cursor, url)
            if not _contains(cursor, published, head):
                if rejected is not None and published is not None and not _ancestor(cursor, published, head):
                    raise rejected
                raise refuse("PUBLISH_FAILED", f"the head of {db.BRANCH} at {url} is {published or 'missing'}, "
                             f"which does not contain {head}", missing=(url,))
        if not _contains(cursor, _local_head(cursor), published):
            raise refuse("PUBLISH_REJECTED", f"{db.BRANCH} at {url} holds commits up to {published} that "
                         f"{profile.database} lacks: another writer published there; nothing was forced", missing=(url,))
        return {"head": published, "previous_head": before}
    return _session(profile, config, step, tracked=True)


def replace(profile: db.LedgerProfile, config: dict | None = None) -> dict:
    """Make the new ledger of this line the remote's `main` in place of the previous line's, which `archive` has
    pushed to that line's branch and checked: its line tag first, so `main` never holds it untagged, then `main`
    forced, then a fetch must show the local head. Only a new ledger's first start calls this (ledger/service.py),
    with the service's `config`: it has written no service.json yet."""
    def step(cursor, url: str, head: str, timed) -> dict:
        timed("push", _push, cursor, profile, url, TAG)
        timed("push", _push, cursor, profile, url, PUSHED, True)
        published = timed("fetch", _fetch, cursor, url)
        if published != head:
            raise refuse("PUBLISH_FAILED", f"after replacing {db.BRANCH} at {url}, its head is "
                         f"{published or 'missing'}, not {head}", missing=(url,))
        return {"head": published, "replaced": True}
    return _session(profile, config, step)


# The remote's main read into a scratch Dolt directory with the Dolt CLI: a new line's first start reads the main it
# replaces there (its data directory, before the new ledger exists).

class DoltFailed(RuntimeError):
    """A Dolt command failed; its message is what Dolt printed."""


def dolt_cli(binary: str, directory: Path, environment: dict, *arguments: str) -> str:
    done = subprocess.run([binary, *arguments], cwd=directory, env=environment, capture_output=True, text=True,
                          check=False)
    if done.returncode:
        raise DoltFailed(done.stderr.strip() or done.stdout.strip())
    return done.stdout


def _cli_rows(binary: str, directory: Path, environment: dict, statement: str) -> list[tuple]:
    """The rows of `statement` on the directory's main, each as a tuple of strings in the order the statement selects
    (CSV keeps that order; Dolt's JSON sorts the columns by name, measured on 2.7.2)."""
    output = dolt_cli(binary, directory, environment, "sql", "-r", "csv", "-q", statement)
    return [tuple(row) for row in list(csv.reader(io.StringIO(output)))[1:]]


def read_main(binary: str, directory: Path, environment: dict, origin: str) -> dict | None:
    """Make the new `directory` a Dolt database whose `main` is origin's `main`, fetching only it (and the tags on
    its history); its `head` and `line` (None without a line tag). None when origin holds no `main`. A failed step
    raises DoltFailed; the directory stays for the caller to remove."""
    directory.mkdir(mode=0o700)
    for arguments in (("init",), ("remote", "add", server.REMOTE, origin)):
        dolt_cli(binary, directory, environment, *arguments)
    try:
        dolt_cli(binary, directory, environment, "fetch", server.REMOTE, BRANCHES)
    except DoltFailed as failed:
        if any(text in str(failed) for text in UNPUBLISHED):
            return None
        raise
    dolt_cli(binary, directory, environment, "reset", "--hard", TRACKING)

    def select(statement: str) -> list[tuple]:
        return _cli_rows(binary, directory, environment, statement)

    (head,), = select("SELECT DOLT_HASHOF('main')")
    return {"head": head, "line": ledger_line(select)}


def archive(binary: str, directory: Path, environment: dict, branch: str, head: str) -> None:
    """Push commit `head` (origin's main, which read_main fetched into `directory`) to origin's branch `branch`, named
    after the line whose ledger it is, without force, and check by a fetch that the branch's head is `head`. A branch
    already there takes it only by fast-forward (one already at `head` is left as it is): an archived line is never
    rewritten, so a branch holding other history refuses (DoltFailed)."""
    if not COMMIT.fullmatch(head):
        raise DoltFailed(f"{head!r} is not a Dolt commit")
    order(branch)
    dolt_cli(binary, directory, environment, "push", server.REMOTE, f"{head}:{branch}")
    dolt_cli(binary, directory, environment, "fetch", server.REMOTE,
          f"refs/heads/{branch}:refs/remotes/{server.REMOTE}/{branch}")
    found = _cli_rows(binary, directory, environment,
                      f"SELECT hash FROM dolt_remote_branches WHERE name = 'remotes/{server.REMOTE}/{branch}'")
    if found != [(head,)]:
        raise DoltFailed(f"the archive branch {branch} holds {found[0][0] if found else 'nothing'}, not {head}")
