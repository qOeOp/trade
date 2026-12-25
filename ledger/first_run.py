"""`ledger service run --setup`: a first start finished from the IDE's page (docs/plans/ide-first-run.zh.md).

With no service.json, the service opens a small HTTP port instead of exiting on what it lacks. The IDE forwards
`/api/setup/` to it. A GET says where the first start stands; a POST names the DoltHub repository and starts it.
The bootstrap runs on the main thread, one at a time, so a reload or a second tab changes nothing, and a signal
reaches its cleanup. A failed one is reported on the page and waited past; one that cannot be retried from there
(directories that are not empty, a key directory without a key) is only reported. Once the ledger is up a POST
changes nothing and a GET says so, which is how an open page learns it is done, until the running ledger's page
(`ledger.running_page`) takes over the same port (OPEN), answering "done" too. A POST with `"local": true` starts a
ledger kept on this computer only (LOCAL: no repository, no key), as --research-origin=local does without the page.

The DoltHub key is made here only when its directory holds nothing at all, so a directory holding someone's
`dolt login` home is never written. Dolt only ever runs on a throwaway copy of the key. The page is given the public
half, never the private one.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading

from ledger import publish, server
from shared.http import Server, body_length, encode, send_json, trusted
from shared.errors import Refusal
from shared.refusals import refuse

LOCAL = "local"  # the origin of a ledger with no remote (docs/plans/product-distribution-20261208.zh.md §4.5)
PATH = "/api/setup/"
BODY = 4096
ADDRESS = re.compile(r"[A-Za-z0-9.-]+:[0-9]+")
PAGE_URL = re.compile(rf"(?:https?://)?(?:www\.)?dolthub\.com/repositories/({publish.REPOSITORY})(?:[/?#].*)?")
PLAIN = re.compile(rf"(?:{re.escape(publish.HOST)})?({publish.REPOSITORY})/?")


def log(text: str) -> None:
    print(f"ledger service run: {text}", file=sys.stderr, flush=True)


def attempt[T](what: str, step: Callable[[], T]) -> T | None:
    """`step()` of work beside the server, which no failure of it may end: one is logged as `what`'s, for the next round
    to try again, and gives None."""
    try:
        return step()
    except Refusal as exc:
        log(f"{what} refused: {exc}")
    except Exception as exc:  # a connection lost mid-push, for one
        log(f"{what} failed: {type(exc).__name__}: {exc}")
    return None


def origin_of(repository: str) -> str:
    """The remote of what the page was given: `owner/repository`, or the address of its DoltHub page."""
    text = repository.strip()
    found = PAGE_URL.fullmatch(text) or PLAIN.fullmatch(text)
    if found is None:
        raise refuse("REMOTE_INVALID", f"{text!r} does not name a DoltHub repository", missing=(text,),
                     expected="owner/repository, or the address of its DoltHub page")
    return publish.HOST + found[1]


def _dolt(binary: str, home: Path, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run([binary, *arguments], env=server.dolt_env(home), capture_output=True, text=True, cwd=home)


def _make_key(binary: str, scratch: Path, credentials: Path) -> None:
    """A new key into the empty directory `credentials`, named last so a partial copy names no key."""
    (scratch / "new").mkdir()
    made = _dolt(binary, scratch / "new", "creds", "new")
    if made.returncode:
        raise refuse("DOLTHUB_CREDENTIALS", f"Dolt could not make a key: {made.stderr.strip()[-300:]}",
                     missing=(str(credentials),))
    source = scratch / "new" / ".dolt"
    try:
        shutil.copytree(source / "creds", credentials / "creds")
        shutil.copy2(source / "config_global.json", credentials / "config_global.json")
    except OSError as exc:
        raise refuse("DOLTHUB_CREDENTIALS", f"the key directory {credentials} cannot be written: {exc.strerror or exc}. "
                                            "Make it as the user the services run as, then restart the ledger service",
                     missing=(str(credentials),)) from exc


def public_key(binary: str, credentials: Path) -> str:
    """The public half of the key in `credentials`, a key made first when that directory is empty."""
    with tempfile.TemporaryDirectory(prefix="dolt-key-") as temporary:
        scratch = Path(temporary)
        if not credentials.exists() or (credentials.is_dir() and not any(credentials.iterdir())):
            _make_key(binary, scratch, credentials)
        publish.install_key(scratch, credentials)
        listed = _dolt(binary, scratch / "home", "creds", "ls", "-v")
    for line in listed.stdout.splitlines():
        if line.startswith("*"):
            return line.split()[1]
    raise refuse("DOLTHUB_CREDENTIALS", f"Dolt lists no current key under {credentials}: "
                                        f"{listed.stderr.strip()[-300:]}", missing=(str(credentials),))


def check_key(binary: str, credentials: Path) -> None:
    """Whether DoltHub knows the key. A clone cannot tell: an unknown key's clone of an empty repository
    reads as an empty repository (measured)."""
    with tempfile.TemporaryDirectory(prefix="dolt-key-") as temporary:
        scratch = Path(temporary)
        publish.install_key(scratch, credentials)
        checked = _dolt(binary, scratch / "home", "creds", "check")
    if checked.returncode:
        raise refuse("DOLTHUB_CREDENTIALS", "DoltHub does not accept this key yet. Add it to your account, then try "
                                            f"again ({(checked.stderr or checked.stdout).strip()[-200:]})",
                     missing=(str(credentials),))


class _Page:
    """What the page reads and asks for, shared between the HTTP threads and the main thread."""

    def __init__(self, origin: str | None):
        self.changed = threading.Condition()
        self.origin = origin
        self.public_key: str | None = None
        self.key_refusal: Refusal | None = None  # why no key could be made, when only a DoltHub choice needs one
        self.step: str | None = None
        self.refusal: dict | None = None
        self.state = "running" if origin else "waiting"  # waiting, running, done or blocked
        self.wanted = bool(origin)
        self.unasked = bool(origin)  # the deployment's own value is being tried, nobody pressed anything

    def answer(self) -> dict:
        with self.changed:
            local = self.origin == LOCAL
            return {"state": self.state,
                    "repository": None if local else (self.origin or "").removeprefix(publish.HOST) or None,
                    "local": local, "public_key": self.public_key, "step": self.step, "refusal": self.refusal,
                    "key_refusal": None if self.key_refusal is None else {"code": self.key_refusal.code,
                                                                          "message": self.key_refusal.message}}

    def ask(self, repository: str | None, local: bool = False) -> dict:
        """Start with `repository` (None: the one already known), or with no remote (`local`), unless one is running
        or nothing can start."""
        with self.changed:
            known = repository and repository.strip() in (self.origin, (self.origin or "").removeprefix(publish.HOST))
            origin = LOCAL if local else origin_of(repository) if repository and not known else None
            if (self.state == "waiting" and (origin or self.origin) != LOCAL and self.public_key is None
                    and self.key_refusal is not None):  # a DoltHub choice needs the key; keeping the ledger here still can
                raise refuse(self.key_refusal.code, self.key_refusal.message, missing=self.key_refusal.missing)
            if self.state == "waiting":
                if origin is None and self.origin is None:
                    raise refuse("REMOTE_INVALID", "no repository was named", missing=("repository",),
                                 expected="owner/repository, or the address of its DoltHub page")
                self.origin = origin or self.origin
                self.state, self.wanted, self.unasked, self.step, self.refusal = "running", True, False, None, None
                self.changed.notify_all()
        return self.answer()

    def say(self, text: str) -> None:
        log(text)
        with self.changed:
            self.step = text

    def take(self) -> str:
        """The next repository to try, waiting for one."""
        with self.changed:
            while not self.wanted:
                self.changed.wait()
            self.wanted = False
            assert self.origin is not None
            return self.origin

    def failed(self, refusal: Refusal) -> None:
        log(str(refusal))
        with self.changed:
            # The page asks for the key anyway, so the deployment's own try is no failure to show.
            quiet = self.unasked and refusal.code == "DOLTHUB_CREDENTIALS"
            self.state, self.step, self.unasked = "waiting", None, False
            self.refusal = None if quiet else {"code": refusal.code, "message": refusal.message}

    def blocked(self, refusal: Refusal) -> None:
        log(str(refusal))
        with self.changed:
            self.state, self.wanted = "blocked", False
            self.refusal = {"code": refusal.code, "message": refusal.message}

    def finished(self) -> None:
        with self.changed:
            self.state, self.step, self.refusal = "done", None, None


class Malformed(ValueError):
    """A setup POST's JSON object lacks a value or holds one of another type: 400 BAD_REQUEST."""


def handler(host: str, answer: Callable[[], dict],
            posts: Mapping[str, Callable[[dict], tuple[int, dict]]]) -> type[BaseHTTPRequestHandler]:
    """The setup port's handler, for the first start's page and the running ledger's alike: it answers only `host`, a GET
    of PATH with `answer()` and a POST of one of `posts` with the (status, value) it gives for the JSON object sent."""
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, value: dict) -> None:
            send_json(self, status, encode(value))

        def admitted(self, paths: Collection[str]) -> bool:
            if not trusted(self, (host,)):
                self.reply(403, {"code": "FORBIDDEN", "message": "this port answers only the IDE"})
            elif self.path not in paths:
                self.reply(404, {"code": "NOT_FOUND", "message": self.path})
            else:
                return True
            return False

        def do_GET(self) -> None:
            if self.admitted((PATH,)):
                self.reply(200, answer())

        def do_POST(self) -> None:
            if not self.admitted(posts):
                return
            try:
                length = body_length(self)
                if length > BODY:
                    self.reply(413, {"code": "TOO_LARGE", "message": f"{length} bytes"})
                    return
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("the body is not an object")
            except ValueError as exc:
                self.reply(400, {"code": "BAD_REQUEST", "message": str(exc)})
                return
            try:
                self.reply(*posts[self.path](body))
            except Malformed as exc:
                self.reply(400, {"code": "BAD_REQUEST", "message": str(exc)})
            except Refusal as exc:
                self.reply(409 if exc.code == "LEDGER_BUSY" else 400, {"code": exc.code, "message": exc.message})

        def log_message(self, format: str, *args) -> None:
            pass  # the page polls; refusals are logged where they happen

    return Handler


def text(body: dict, name: str) -> str:
    if not isinstance(value := body.get(name), str):
        raise Malformed(f"{name} is not a string")
    return value


def _handler(page: _Page, host: str) -> type[BaseHTTPRequestHandler]:
    def ask(body: dict) -> tuple[int, dict]:
        local = body.get("local", False)
        if not isinstance(local, bool):
            raise Malformed("local is not true or false")
        return 202, page.ask(None if body.get("repository") is None else text(body, "repository"), local)
    return handler(host, page.answer, {PATH: ask})


OPEN: dict[str, Server] = {}  # the port of each address served, for the running ledger's page to take over


def listening(address: str, listen: str, answering: type[BaseHTTPRequestHandler]) -> Server:
    """The port at `address` (host:port, the only Host answered) on `listen`, answering in a thread of its own: the
    first start's when it opened one (OPEN), its handler replaced, so a page polling it is never refused."""
    check_address(address)
    if (http := OPEN.pop(address, None)) is not None:
        http.RequestHandlerClass = answering
        return http
    http = Server((listen, int(address.rpartition(":")[2])), answering)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    return http


def check_address(address: str) -> None:
    if not ADDRESS.fullmatch(address):
        raise refuse("USAGE_ERROR", f"--setup names {address!r}, not host:port", expected="ledger:8770")


def leave(received, frame) -> None:
    """Out through the bootstrap's cleanup; a second signal must not interrupt that cleanup."""
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, signal.SIG_IGN)
    raise SystemExit(0)


def serve(address: str, origin: str | None, credentials: Path | None, binary: str, listen: str, check: Callable[[], None],
          start: Callable[[str, Callable[[str], None]], subprocess.Popen]) -> subprocess.Popen:
    """Wait for a repository and bootstrap it through `start`, until one comes up, and return its running
    server. `address` is how the IDE reaches this port (the only Host answered), `check` what would refuse any
    attempt. The port stays open (OPEN) and the process exits only by a signal."""
    check_address(address)
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, leave)
    page = _Page(origin)

    def key() -> str:
        if credentials is None:
            raise refuse("USAGE_ERROR", "ledger service run --setup needs --credentials, the directory of the DoltHub "
                                        "key, to publish to DoltHub")
        try:
            return public_key(binary, credentials)
        except Refusal:
            raise
        except Exception as exc:  # a temporary directory or Dolt itself, which the page must outlive
            raise refuse("DOLTHUB_CREDENTIALS", f"no key could be made: {type(exc).__name__}: {exc}"[:300],
                         missing=(str(credentials),)) from exc

    try:
        check()
        if origin != LOCAL:  # a ledger kept here needs no key; one is made if the page is asked for DoltHub after all
            page.public_key = key()
    except Refusal as exc:
        page.blocked(exc)
    OPEN[address] = listening(address, listen, _handler(page, address))
    log(f"waiting for the first start on the IDE's page ({address})")
    while True:
        wanted = page.take()
        try:
            if publish.DOLTHUB.fullmatch(wanted):
                assert credentials is not None  # a key was made from it before the page could name a repository
                page.say("checking the DoltHub key")
                check_key(binary, credentials)
            server = start(wanted, page.say)
        except Exception as exc:  # the page is the only place this deployment's operator is looking
            refusal = exc if isinstance(exc, Refusal) else refuse(
                "BOOTSTRAP_FAILED", f"{type(exc).__name__}: {exc}"[:300], missing=(wanted,))
            if page.public_key is None and page.key_refusal is None:
                # A failed local start: the page may now be asked for DoltHub, so its key is ready before the page
                # waits; one that cannot be made refuses only that choice (_Page.ask).
                try:
                    page.public_key = key()
                except Refusal as keyless:
                    page.key_refusal = keyless
            page.failed(refusal)
        else:
            page.finished()
            return server
