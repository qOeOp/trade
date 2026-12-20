"""The setup port of a running ledger: what the IDE's pages ask of it once the first start is done
(docs/plans/product-distribution-20261208.zh.md §4.4, §4.5).

`ledger service run --setup` keeps the port the first start used (`ledger.first_run`) open for the service's life, so
the IDE, which forwards `/api/setup/` to it, can ask the running ledger:

- `GET /api/setup/`: `state` "done" (how the page tells it needs no first start), whether the ledger is kept on this
  computer only (`local`: no remote), the repository it publishes to, the public half of the DoltHub key once one is
  made, where a connection to DoltHub stands (`connect`), and for a ledger kept here its backups (`backups`,
  ledger.second_backup.status).
- `POST /api/setup/cutover` with `{"version": "X.Y.Z"}`: the user's confirmation that this deployment moves to that
  version of a later line, which ends the ledger in use and Paper's runs (§4.4, §4.7). It is only written down, as
  CONFIRMED in the service directory (`$TRADE_DATA/dolt/cutover-confirmed.json`: version, its line, the ledger's line
  and when); the setup container, which returns CONFIRM_IN_IDE with a link to the page until then, moves only to
  exactly that version and removes the file once it has. `{"withdraw": true}` takes it back. GET names it
  (`cutover`) and the ledger's line (`line`).
- `POST /api/setup/backup` with `{"path": ...}`: name the second backup location of a ledger kept here
  (ledger.second_backup.choose) and sync it once; the service's rounds keep it in step from then on.
- `POST /api/setup/key`: make the DoltHub key when its directory is empty (never one holding someone's `dolt login`
  home) and answer as GET does, now with its public half. A ledger that publishes already needs none.
- `POST /api/setup/connect` with `{"repository": ...}`: connect a ledger kept here to DoltHub. In the background, one
  at a time: refused while the ledger is busy (an unsealed Paper run, or a session of an account that writes: a
  research writer or Paper's controller), as an update is; the key checked with DoltHub; the key installed in the
  service's Dolt home and the server restarted, since Dolt reads the key only when it starts; then the repository
  named its origin and the ledger published to it, the origin removed again when that publish fails (so a mistyped
  repository can be corrected). From then on the service's rounds publish it, still back it up locally, and no longer
  sync its second location.

These are the user's own confirmations: no MCP tool reaches this port with a "confirmed" argument (§4.4). The page,
not this port, says what connecting means: a public repository, the complete source and results published for good,
and the history before it published once, which no one outside can check was not edited.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import subprocess
import threading

from deploy import generation
from ledger import db, first_run, publish, second_backup, server
from shared import profiles
from shared.errors import Refusal
from shared.http import body_length, encode, send_json, trusted
from shared.refusals import refuse

KEY = first_run.PATH + "key"
CONNECT = first_run.PATH + "connect"
BACKUP = first_run.PATH + "backup"
CUTOVER = first_run.PATH + "cutover"
CONFIRMED = "cutover-confirmed.json"  # in the service directory: the user's confirmation the setup container reads
UNSEALED = ("SELECT COUNT(*) FROM paper_run WHERE paper_id NOT IN (SELECT paper_id FROM paper_seal)")


def confirmed(service_root: Path) -> dict | None:
    """The move to a later line the user confirmed on the IDE's page and the setup container has not made yet."""
    try:
        found = json.loads((service_root / CONFIRMED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


class Running:
    """The server a running service waits on, which a connection to DoltHub restarts in place. `wait` returns only
    when the server exits on its own (or a restart failed to start one), never at a restart's stop. A signal that
    arrives during a restart reaches the server it starts."""

    def __init__(self, process: subprocess.Popen, relaunch: Callable[[], subprocess.Popen]):
        self.process: subprocess.Popen | None = process
        self.relaunch = relaunch
        self.changed = threading.Condition()
        self.restarting = False
        self.signalled: int | None = None  # a signal passed on while restarting, for the server the restart starts

    def restart(self) -> None:
        with self.changed:
            self.restarting = True
            old = self.process
        try:
            assert old is not None
            server.stop(old)
            new = self.relaunch()
        except BaseException:
            with self.changed:
                self.process, self.restarting = None, False
                self.changed.notify_all()
            raise
        with self.changed:
            self.process, self.restarting = new, False
            if self.signalled is not None:
                new.send_signal(self.signalled)
            self.changed.notify_all()

    def send_signal(self, signum: int) -> None:
        with self.changed:
            if self.restarting:
                self.signalled = signum
            if self.process is not None:
                self.process.send_signal(signum)

    def wait(self) -> int:
        while True:
            with self.changed:
                process = self.process
            if process is None:
                return 1  # a restart could not start the server: the container's restart policy starts it again
            code = process.wait()
            with self.changed:
                while self.restarting:
                    self.changed.wait()
                if self.process is process:
                    return code


def writers(config: dict) -> set[str]:
    """The accounts of service.json that write: every account but the readers (and root, this port's own)."""
    return {account["user"] for accounts in config.get("databases", {}).values()
            for role, account in accounts.items() if role != "reader"}


def busy(config: dict, ledger: str, paper: str | None) -> list[str]:
    """What a restart of the server would interrupt, as an update's idle check names it: unsealed Paper runs (which a
    stop seals or resumes) and sessions of the accounts that write."""
    found = []
    conn = server.connect_root(config, database=ledger)
    try:
        with conn.cursor() as cursor:
            users = [user for (user,) in server.cursor_rows(
                cursor, "SELECT user FROM information_schema.processlist WHERE id <> CONNECTION_ID()")]
            if paper is not None:
                cursor.execute(f"USE `{paper}`")
                (unsealed,), = server.cursor_rows(cursor, UNSEALED)
                if unsealed:
                    found.append(f"{unsealed} Paper run{'s' if unsealed != 1 else ''} not sealed")
    finally:
        conn.close()
    sessions = sum(1 for user in users if user in writers(config))
    if sessions:
        found.append(f"{sessions} writing session{'s' if sessions != 1 else ''}")
    return found


class Page:
    """What the running ledger's port answers and does; `ledger` and `paper` are the profiles' names."""

    def __init__(self, service_root: Path, credentials: Path | None, binary: str, running: Running,
                 ledger: str, paper: str | None, backup_root: Path | None = None, media: Path | None = None):
        self.service_root, self.credentials, self.binary = service_root, credentials, binary
        self.backup_root, self.media = backup_root, media
        self.running, self.ledger, self.paper = running, ledger, paper
        self.changed = threading.Lock()
        self.public_key: str | None = None
        self.connect: dict = {"state": "idle", "step": None, "refusal": None}

    def profile(self) -> db.LedgerProfile:
        return db.load_profile(self.ledger)

    def remote(self) -> str | None:
        return publish.where(self.profile())["remote"]

    def answer(self) -> dict:
        try:
            remote, refusal = self.remote(), None
        except Exception as exc:  # the server is restarting, say
            remote, refusal = None, ({"code": exc.code, "message": exc.message} if isinstance(exc, Refusal)
                                     else {"code": "LEDGER_UNAVAILABLE", "message": f"{type(exc).__name__}: {exc}"[:300]})
        local = remote is None and refusal is None
        try:
            backups = second_backup.status(self.profile(), self.service_root, self.media) if local else None
        except Exception:  # noqa: BLE001 (the page shows the rest; the rounds log a backup's failure)
            backups = None
        with self.changed:
            return {"state": "done", "local": local,
                    "repository": None if remote is None else remote.removeprefix(publish.HOST),
                    "public_key": self.public_key, "connect": dict(self.connect), "refusal": refusal,
                    "backups": backups, "line": publish.LINE, "cutover": confirmed(self.service_root)}

    def confirm_cutover(self, version: str | None, withdraw: bool) -> dict:
        """The user's confirmation that this deployment moves to `version`, of a later line than the ledger's: written
        to CONFIRMED for the setup container, which moves only to exactly that version (§4.4, §4.7); `withdraw` takes
        it back. Nothing moves here."""
        path = self.service_root / CONFIRMED
        if withdraw:
            path.unlink(missing_ok=True)
            return self.answer()
        try:
            wanted = generation.line(str(version))
            later = generation.order(wanted) > generation.order(publish.LINE)
        except ValueError as exc:
            raise refuse("USAGE_ERROR", f"{version!r} is not a product version", expected="X.Y.Z") from exc
        if not later:
            raise refuse("CUTOVER_NOT_LATER", f"version {version} is of line {wanted}, not later than this ledger's "
                                              f"line {publish.LINE}: it needs no confirmation", missing=(str(version),))
        profiles.private_write(path, {"version": version, "line": wanted, "from_line": publish.LINE,
                                      "confirmed_at": datetime.now(UTC).isoformat(timespec="seconds")})
        first_run.log(f"the user confirmed the move to version {version} (line {wanted})")
        return self.answer()

    def back_up(self, path: str) -> dict:
        """Name `path` the second backup location of a ledger kept here and sync it once in the background."""
        if self.remote() is not None:
            raise refuse("REMOTE_MISMATCH", "this ledger publishes to DoltHub, its public copy")
        if self.backup_root is None:
            raise refuse("BACKUP_TARGET_UNSET", "this service names no backup root")
        second_backup.choose(self.service_root, self.media, self.backup_root, path)
        threading.Thread(target=self._sync_second, daemon=True).start()
        return self.answer()

    def _sync_second(self) -> None:
        try:
            profile = self.profile()
            with db.read_as_of(profile) as conn:
                head = db.head_commit(conn)
            if second_backup.sync(profile, self.service_root, head):
                first_run.log(f"synced the second backup to {head}")
        except Exception as exc:  # the rounds try again
            first_run.log(f"second backup failed: {type(exc).__name__}: {exc}")

    def key(self) -> dict:
        if self.credentials is None:
            raise refuse("USAGE_ERROR", "ledger service run --setup needs --credentials, the directory of the DoltHub "
                                        "key, to connect DoltHub")
        if self.remote() is not None:
            raise refuse("REMOTE_MISMATCH", "this ledger publishes already; it needs no new key")
        made = first_run.public_key(self.binary, self.credentials)
        with self.changed:
            self.public_key = made
        return self.answer()

    def ask(self, repository: str) -> dict:
        url = first_run.origin_of(repository)
        if self.credentials is None or self.public_key is None:
            raise refuse("DOLTHUB_CREDENTIALS", "make the key first and add it to your DoltHub account",
                         missing=("key",))
        if (existing := self.remote()) is not None:
            raise refuse("REMOTE_MISMATCH", f"this ledger publishes to {existing} already", missing=(url,))
        with self.changed:
            if self.connect["state"] == "running":
                raise refuse("LEDGER_BUSY", "a connection to DoltHub is under way")
            self.connect = {"state": "running", "step": "checking that nothing is running", "refusal": None}
        threading.Thread(target=self._connect, args=(url,), daemon=True).start()
        return self.answer()

    def _say(self, text: str) -> None:
        first_run.log(text)
        with self.changed:
            self.connect["step"] = text

    def _connect(self, url: str) -> None:
        try:
            config = server.known_service(self.service_root)
            if found := busy(config, self.profile().database,
                             None if self.paper is None else db.load_profile(self.paper).database):
                raise refuse("LEDGER_BUSY", f"not idle ({', '.join(found)}); connect again once they end")
            assert self.credentials is not None
            if publish.DOLTHUB.fullmatch(url):
                self._say("checking the DoltHub key")
                first_run.check_key(self.binary, self.credentials)
            self._say("restarting the ledger with the key")
            publish.install_key(self.service_root, self.credentials)
            self.running.restart()
            self._say(f"publishing the ledger to {url.removeprefix(publish.HOST)}")
            published, _ = publish.name_and_publish(self.profile(), url, self.credentials)
            first_run.log(f"connected to {url}: published {published['head']}")
            with self.changed:
                self.connect = {"state": "done", "step": None, "refusal": None}
        except Exception as exc:  # the page is where the user is looking
            failed = ({"code": exc.code, "message": exc.message} if isinstance(exc, Refusal)
                      else {"code": "CONNECT_FAILED", "message": f"{type(exc).__name__}: {exc}"[:300]})
            first_run.log(f"connecting DoltHub refused: {failed['code']}: {failed['message']}")
            with self.changed:
                self.connect = {"state": "failed", "step": None, "refusal": failed}


def handler(page: Page, host: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, value: dict) -> None:
            send_json(self, status, encode(value))

        def admitted(self, paths: tuple[str, ...]) -> bool:
            if not trusted(self, (host,)):
                self.reply(403, {"code": "FORBIDDEN", "message": "this port answers only the IDE"})
            elif self.path not in paths:
                self.reply(404, {"code": "NOT_FOUND", "message": self.path})
            else:
                return True
            return False

        def do_GET(self) -> None:
            if self.admitted((first_run.PATH,)):
                self.reply(200, page.answer())

        def do_POST(self) -> None:
            if not self.admitted((KEY, CONNECT, BACKUP, CUTOVER)):
                return
            try:
                length = body_length(self)
                if length > first_run.BODY:
                    self.reply(413, {"code": "TOO_LARGE", "message": f"{length} bytes"})
                    return
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("the body is not an object")
                repository, path = body.get("repository"), body.get("path")
                if self.path == CONNECT and not isinstance(repository, str):
                    raise ValueError("repository is not a string")
                if self.path == BACKUP and not isinstance(path, str):
                    raise ValueError("path is not a string")
                version, withdraw = body.get("version"), body.get("withdraw", False)
                if self.path == CUTOVER and not (isinstance(withdraw, bool) and (withdraw or isinstance(version, str))):
                    raise ValueError("version is not a string")
            except ValueError as exc:
                self.reply(400, {"code": "BAD_REQUEST", "message": str(exc)})
                return
            try:
                if self.path == KEY:
                    self.reply(200, page.key())
                elif self.path == BACKUP:
                    self.reply(200, page.back_up(str(path)))
                elif self.path == CUTOVER:
                    self.reply(200, page.confirm_cutover(version, withdraw))
                else:
                    self.reply(202, page.ask(str(repository)))
            except Refusal as exc:
                self.reply(409 if exc.code == "LEDGER_BUSY" else 400, {"code": exc.code, "message": exc.message})

        def log_message(self, format: str, *args) -> None:
            pass  # the page polls; refusals are logged where they happen

    return Handler


def serve(address: str, page: Page, listen: str) -> first_run._Server:
    """The port at `address` (host:port, the only Host answered) on `listen`, answering in a thread of its own: the
    first start's port when it opened one, its handler replaced, so a page polling it is never refused."""
    if not first_run.ADDRESS.fullmatch(address):
        raise refuse("USAGE_ERROR", f"--setup names {address!r}, not host:port", expected="ledger:8770")
    answering = handler(page, address)
    if (http := first_run.OPEN.pop(address, None)) is not None:
        http.RequestHandlerClass = answering
        return http
    http = first_run._Server((listen, int(address.rpartition(":")[2])), answering)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    return http
