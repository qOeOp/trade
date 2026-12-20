"""`ide.py serve`: one ledger's research graph as a page that follows the ledger (the standard library and `shared.http`).

The page is the web renderer's built page: it reads `/api/view` and follows
`/api/events` (Server-Sent Events). The product is reached only through its command line, `ledger
sql` for a head, `research graph` for a graph without its comparisons, `research comparison` for the one a page
opens (`/api/comparison`, at a full ledger commit), `research state --without-image` for the line menu's gates and
review readings (`/api/state`, at a full ledger commit), `replay report --tables` for a trial's report (the Runs
page's backtest, `/api/trial`, at a full ledger commit) and `market bars --timeframe 1d` for a contract's
daily bars (its backtest candles, `/api/bars`, whole UTC days at a market day, YYYY-MM-DD, on the market
profile given or the active one), `market coverage` for the contracts the market directory holds bars of
(`/api/market/local`) and `market state` for the market's newest day and files, so this module imports no product package but `shared.http`. Product processes start only while
the container's memory has room for their peak (`HEAVY` for a read of research data, `HISTORY` for `research history`,
`LIGHT` for a ledger head, status or line list), so a page's burst of reads fits it and further reads wait their turn; the kernel kills a product process
before this server or the overview, and such a read is answered `OUT_OF_MEMORY`, which a page may ask again. While
a page without `at` is open the head is read every `poll` seconds (a research mirror's from its controller, the
only place a Sync moves it, so no product process runs per read); when it moves, each open page's graph is fetched
once at the new head, the latest only. Graphs are asked for in one queue, oldest first, an open page's first: one draw
runs at a time, and a question about a kept graph never waits behind it. A graph is spared its draw when `research
unchanged` says a named line's graph drawn at another commit is the same at the new one: the live graph this server
holds of the line (kept under the new commit), or the one a page's browser kept (`have`, with the `build` that drew
it; the page is then told `unchanged`). Every other answer goes the same way as without them. Up to 8 successful views
stay in memory, keyed by commit, line and `since`, retaining a scope's newest live completion before its older
duplicates, so a named live page can show it while a newer head is still drawing.
Every other product read (a trial's report, a version's comparison, a line's state, counts or multiple-testing reading, the line index,
`research history` for `/api/history` (also by `market state`, read for up to `STATUS_SECONDS`: it plans the test on the market), the lines with their recommendations for `/api/readings`, a contract's daily
bars, the market directory's contracts, read once per UTC day) is kept by what it was read for in one cache of at most `KEPT` bytes of JSON, least recently used dropped first,
and the ledger's state `/api/about` gives (`ledger service status`) for the head for up to `STATUS_SECONDS`.
A head whose history does not continue the one read before (the old head is not in its log: the ledger was replaced) drops every view, failure and read kept for the old history's commits.
With --execution-plane (the release host) the graph, every read behind it and `/api/market/local` answer
RESEARCH_ON_WORKSTATION. Nothing is written anywhere.

The product's command line is `product.Product` (that module sets `HEAVY`, `HISTORY` and `LIGHT`) and what is held of
the ledger is `hub.Hub` (that module sets `CACHED`, `KEPT` and `STATUS_SECONDS`); this module holds the routes, the
forwarding and the checks.

With an agent URL (the trade IDE's chat service, `ide/agent`), requests under `/api/agent/`
pass the same Host and cross-site checks, a write also the same-origin and token checks of a paper action below
(an agent holds a provider's key, and a chat spends it), and are then forwarded to it as they are, the answer
streamed back as it arrives; without one those paths do not exist and the page shows no agent.

With a paper URL (the paper daemon, `python -m cli.main paper serve`), requests under `/api/paper/` are
forwarded the same way, and the Runs page can start and stop paper runs. A POST there must also come
from the page itself (`Sec-Fetch-Site: same-origin`) and carry the token this service generated at start
and put in the page (`X-Trade-Paper-Token`), so a page on another port of this host cannot start a run.

With a setup URL (`ledger service run --setup`, open only until the deployment's first start is done), requests
under `/api/setup/` are forwarded with the same checks as a paper action, the token included: this container holds
no key and writes nothing, and it passes on what the page asks for.

With a remote registration (`--remote`, deploy/exec_register.py), requests under `/api/exec/remote/live` and
`/api/exec/remote/paper/` pass the checks of a paper action and go to the remote execution host over SSH as the same
request under `/api/` (exec_remote). With `--exec-socket` (the release host), this service also answers that host's
`trade-exec` SSH account on a private Unix socket (exec_listener).

With an overview URL (the Market page's data, `ide/overview`), GETs under `/api/overview/` are forwarded the
same way and every other method there is refused (405): the overview reads public market data and changes
nothing, so nothing but a read reaches it.

With a market-import status file (the one `market follow` writes, mounted read-only), `/api/market-import`
answers it as it is, read at each request, with whether it is stale by `market.follow.check()`'s rule.

With a dev-assets URL (a Vite dev server of `ide/web` on loopback, for working on the page), the page is the dev
server's index.html read at each open, the same metas put in it here, and every other GET outside `/api/` (modules,
styles, Vite's client; an HTML answer, its page for an unknown path, is a 404) and its hot-update WebSocket go to that
server, so the browser talks only to this origin and the token is put in the page here alone. Both must be on loopback.

`/api/about` also names the newest released version, the product's latest GitHub release read anonymously at
most once an hour, so a deployment that does not follow versions is told it is behind.

An answer of at least 1 KB goes gzipped to a browser that takes it, as do the paper and overview services' answers,
streams included. The page carries an ETag and is asked for again at each open (an unchanged page costs a 304); the
`/assets/` files it names are kept for good, each named by its content. Everything else stays `no-store`.
"""
from __future__ import annotations

import contextlib
from datetime import UTC, date, datetime, timedelta
import gzip
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import re
import secrets
import socket
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit
import zlib

from shared.http import Server, body_length, trusted

from .released import Released
from . import exec_listener, exec_remote, live_proxy, render
from .hub import STATUS_SECONDS, Client, Hub
from .product import COMMIT, Product, ProductError, _failure, mirror_head

HEARTBEAT = 15.0
AGENT = "/api/agent/"
AGENT_BODY = 16 * 1024 * 1024  # a chat request carries the whole thread, tool outputs included
AGENT_HEADERS = ("Content-Type", "Accept", "Sec-Fetch-Site", "Sec-Fetch-Mode")
PAPER = "/api/paper/"
PAPER_BODY = 64 * 1024
JSON = "application/json; charset=utf-8"
GZIP_FROM = 1024  # below this an answer gains little from compressing
PAPER_TOKEN = "X-Trade-Paper-Token"
OVERVIEW = "/api/overview/"
SETUP = "/api/setup/"
# What an execution-plane Web (the release host) refuses: the graph, every read behind it and the Market page's held
# contracts; it mounts no market directory.
RESEARCH_READS = frozenset({"/api/view", "/api/events", "/api/history", "/api/trial", "/api/comparison", "/api/state", "/api/testing", "/api/bars",
                            "/api/market/local"})
ELSEWHERE = {"code": "RESEARCH_ON_WORKSTATION", "message": "this host serves Paper and Live only; research is read in the workstation IDE"}
DEV = "/"  # with --dev-assets: what is not the page or under /api/ goes to the Vite dev server
SYMBOL = re.compile(r"[^\W_]+\Z")  # engine.config.SYMBOL: a contract as the market holds it, a non-ASCII coin included
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")  # a UTC day
STALE = timedelta(hours=26)  # market.follow.STALE: a status older than this is a stuck command


def _market_day(at: str) -> bool:
    """Whether `at` is a market day, a valid YYYY-MM-DD (market.resolve_day's exact form). main and head are not:
    a day's bars never change, so they are kept by it, while main and head move."""
    if not DAY.fullmatch(at):
        return False
    try:
        date.fromisoformat(at)
    except ValueError:
        return False
    return True


def _days(start: str, end: str) -> bool:
    """Whether `start` and `end` are UTC days, `start` the earlier."""
    return _market_day(start) and _market_day(end) and start < end


def market_import(path: Path, now: datetime) -> tuple[int, dict]:
    """The market-import service's status file as it is, with the time it was read and whether it is stale by
    market.follow.check()'s rule (the round in progress, else the last round, began longer ago than STALE); 503 when
    there is no file or it is not a status."""
    try:
        status = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        return 503, _failure("MARKET_IMPORT_UNAVAILABLE", f"no status at {path}: {exc.strerror or exc}")
    except ValueError as exc:
        return 503, _failure("MARKET_IMPORT_UNREADABLE", f"{path}: {exc}")
    try:
        at, running = datetime.fromisoformat(status["at"]), status.get("running_since")
        stale = now - (at if running is None else datetime.fromisoformat(running)) > STALE
    except (KeyError, TypeError, ValueError) as exc:
        return 503, _failure("MARKET_IMPORT_UNREADABLE", f"{path}: no round time ({type(exc).__name__}: {exc})")
    return 200, {"read_at": now.isoformat(), "stale": stale, "status": status}


def _page() -> bytes:
    return render.built_page().encode()


def _takes_gzip(accepted: str | None) -> bool:
    """Whether an Accept-Encoding header allows gzip (`gzip;q=0` refuses it)."""
    for item in (accepted or "").split(","):
        name, _, weight = item.partition(";")
        if name.strip().lower() == "gzip":
            return weight.strip().lower() not in ("q=0", "q=0.0", "q=0.00", "q=0.000")
    return False


def handler(hub: Hub, hosts: frozenset[str], agent: str | None = None, paper: str | None = None,
            status: Path | None = None, overview: str | None = None,
            setup: str | None = None, *,
            live_socket: Path | None = None, live_router: str | None = None,
            dev_assets: str | None = None, execution: bool = False,
            remote: Path | None = None) -> type[BaseHTTPRequestHandler]:
    if (live_socket is None) != (live_router is None):
        raise ValueError("Live needs both its private socket and trusted router name")
    token = secrets.token_urlsafe(24)

    def dressed(page: bytes) -> bytes:
        """The page with the metas only this service puts in it."""
        if agent or paper or setup or live_socket or remote:
            page = page.replace(b"</head>", f'<meta name="trade-paper-token" content="{token}">'.encode() + b"</head>", 1)
        if execution:
            page = page.replace(b"</head>", b'<meta name="trade-plane" content="execution"></head>', 1)
        return page

    page, assets = (b"", {}) if dev_assets else (dressed(_page()), render.built_assets())
    zipped_page = gzip.compress(page, 6, mtime=0)
    page_tag = f'"{hashlib.sha256(page).hexdigest()[:32]}'
    # Each forwarded prefix: its service, the largest body it takes and the code of its absence.
    targets = {prefix: (urlsplit(url), limit, code) for prefix, url, limit, code in (
        (AGENT, agent, AGENT_BODY, "AGENT_UNAVAILABLE"), (PAPER, paper, PAPER_BODY, "PAPER_UNAVAILABLE"),
        (OVERVIEW, overview, 0, "OVERVIEW_UNAVAILABLE"),
        (SETUP, setup, PAPER_BODY, "SETUP_UNAVAILABLE"),
        (DEV, dev_assets, 0, "DEV_ASSETS_UNAVAILABLE")) if url}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def takes_gzip(self) -> bool:
            return _takes_gzip(self.headers.get("Accept-Encoding"))

        def show_page(self) -> None:
            """The page, or a 304 when the browser already holds this one. It is private because it carries the token."""
            if DEV in targets:
                self.show_dev_page()
                return
            zipped = self.takes_gzip()
            tag = page_tag + ('-gzip"' if zipped else '"')
            held = (item.strip().removeprefix("W/") for item in self.headers.get("If-None-Match", "").split(","))
            fresh = tag in held
            self.send_response(304 if fresh else 200)
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", "private, no-cache")
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("X-Content-Type-Options", "nosniff")
            if fresh:
                self.end_headers()
                return
            body = zipped_page if zipped else page
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if zipped:
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            self.wfile.write(body)

        def show_dev_page(self) -> None:
            """The dev server's page as it is now, with this service's metas; never kept."""
            target, _, absent = targets[DEV]
            upstream = http.client.HTTPConnection(target.hostname or "127.0.0.1", target.port, timeout=60)
            try:
                upstream.request("GET", "/", headers={"Host": target.netloc, "Accept": "text/html"})
                response = upstream.getresponse()
                body = response.read()
            except (OSError, http.client.HTTPException) as exc:
                self.json(502, _failure(absent, f"{target.netloc} did not answer: {exc}"))
                return
            finally:
                upstream.close()
            if response.status != 200:
                self.json(502, _failure(absent, f"{target.netloc} answered {response.status} for the page"))
                return
            self.send(200, dressed(body), "text/html; charset=utf-8")

        def tunnel(self) -> None:
            """Vite's hot-update WebSocket: the upgrade sent on with the dev server's Host, then bytes both ways
            until either side closes. Vite checks the Origin and the token its client carries in the query."""
            target, _, absent = targets[DEV]
            try:
                upstream = socket.create_connection((target.hostname or "127.0.0.1", target.port or 80), timeout=10)
            except OSError as exc:
                self.refuse(502, _failure(absent, f"{target.netloc} did not answer: {exc}"))
                return
            self.close_connection = True
            lines = [f"{self.command} {self.path} HTTP/1.1", f"Host: {target.netloc}"] + [
                f"{name}: {value}".replace("\r", "").replace("\n", "")
                for name, value in self.headers.items() if name.lower() != "host"]
            try:
                upstream.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
                upstream.settimeout(None)

                def back() -> None:
                    try:
                        while chunk := upstream.recv(65536):
                            self.connection.sendall(chunk)
                    except OSError:
                        pass
                    finally:
                        for end in (self.connection, upstream):
                            with contextlib.suppress(OSError):
                                end.shutdown(socket.SHUT_RDWR)

                threading.Thread(target=back, daemon=True).start()
                while chunk := self.rfile.read1(65536):
                    upstream.sendall(chunk)
            except OSError:
                pass  # either side went away
            finally:
                upstream.close()

        def send(self, status: int, body: bytes, kind: str, renew: bool = False, zipped: bytes | None = None,
                 cache: str = "no-store") -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            if len(body) >= GZIP_FROM:
                self.send_header("Vary", "Accept-Encoding")
                if self.takes_gzip():
                    body = gzip.compress(body, 6, mtime=0) if zipped is None else zipped
                    self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            if renew:
                self.send_header(PAPER_TOKEN, token)
            self.end_headers()
            self.wfile.write(body)

        def json(self, status: int, value: dict, renew: bool = False) -> None:
            self.send(status, json.dumps(value, ensure_ascii=False).encode(), JSON, renew)

        def admitted(self) -> bool:
            # An OAuth callback or external link may navigate to the page shell. Graphs,
            # subresources and actions still cannot be fetched cross-site.
            navigation = (self.command == "GET" and urlsplit(self.path).path == "/"
                          and self.headers.get("Sec-Fetch-Mode") == "navigate"
                          and self.headers.get("Sec-Fetch-Dest") == "document")
            if not trusted(self, hosts, () if navigation else ("cross-site",)):
                self.refuse(403, _failure("FORBIDDEN", "requests come from the page itself"))
                return False
            return True

        def refuse(self, status: int, failure: dict, renew: bool = False) -> None:
            # A refused request's body is never read, so the connection cannot carry another request.
            self.close_connection = True
            self.json(status, failure, renew)

        def forward(self, prefix: str) -> None:
            """The request to the service under `prefix` as it is, its answer streamed back until it ends."""
            if prefix not in targets:
                self.refuse(404, _failure("NOT_FOUND", urlsplit(self.path).path))
                return
            target, limit, absent = targets[prefix]
            if prefix in (AGENT, PAPER, SETUP) and self.command != "GET" and (
                    self.headers.get("Sec-Fetch-Site") != "same-origin"
                    or not secrets.compare_digest(self.headers.get(PAPER_TOKEN, "").encode(), token.encode())):
                # A same-origin page may still hold the previous release's nonce. Only this
                # pre-forward rejection can renew it; upstream refusals must never be retried.
                self.refuse(403, _failure("FORBIDDEN", "actions come from the page itself"),
                            renew=self.headers.get("Sec-Fetch-Site") == "same-origin")
                return
            try:
                length = body_length(self)
            except ValueError as exc:
                self.refuse(400, _failure("BAD_REQUEST", str(exc)))
                return
            if length > limit:
                self.refuse(413, _failure("TOO_LARGE", f"{length} bytes"))
                return
            body = self.rfile.read(length) if length else None
            headers = {name: value for name in AGENT_HEADERS if (value := self.headers.get(name))}
            headers["Host"] = target.netloc
            upstream = http.client.HTTPConnection(target.hostname or "127.0.0.1", target.port, timeout=900)
            try:
                upstream.request(self.command, self.path, body=body, headers=headers)
                response = upstream.getresponse()
            except (OSError, http.client.HTTPException) as exc:
                upstream.close()
                self.json(502, _failure(absent, f"{target.netloc} did not answer: {exc}"))
                return
            kind = (response.getheader("Content-Type") or "").split(";")[0].strip()
            if prefix == DEV and kind == "text/html":  # Vite's fallback page: the page is "/" alone, dressed here
                upstream.close()
                return self.refuse(404, _failure("NOT_FOUND", urlsplit(self.path).path))
            try:
                self.send_response(response.status)
                for name in ("Content-Type", "Cache-Control", "X-Content-Type-Options", "X-Vercel-AI-UI-Message-Stream"):
                    if value := response.getheader(name):
                        # http.client keeps an obs-folded value's line breaks; re-sent, they would start new headers.
                        self.send_header(name, value.replace("\r", "").replace("\n", ""))
                self.send_header("Connection", "close")  # the body ends when the connection does
                # The chat's answer is left as it is; each chunk of the rest is flushed so a stream still arrives as it goes.
                zipper = None
                if prefix != AGENT and kind in ("application/json", "text/event-stream") and self.takes_gzip():
                    zipper = zlib.compressobj(6, wbits=31)
                    self.send_header("Content-Encoding", "gzip")
                    self.send_header("Vary", "Accept-Encoding")
                self.end_headers()
                while chunk := response.read1(65536):
                    self.wfile.write(zipper.compress(chunk) + zipper.flush(zlib.Z_SYNC_FLUSH) if zipper else chunk)
                if zipper:
                    self.wfile.write(zipper.flush())
            except (OSError, http.client.HTTPException):
                # The page went away (a stopped answer), and closing upstream stops the chat service too; or the service cut
                # its answer short, and so is the page's.
                pass
            finally:
                upstream.close()
                self.close_connection = True

        def do_POST(self) -> None:
            if not self.admitted():
                return
            if live_proxy.matches(self.path):
                live_proxy.forward(self, live_socket, live_router, token, PAPER_TOKEN)
            elif exec_remote.matches(self.path):
                exec_remote.forward(self, remote, token, PAPER_TOKEN)
            elif self.path.startswith(OVERVIEW) and OVERVIEW in targets:
                self.refuse(405, _failure("METHOD_NOT_ALLOWED", "the overview only answers GET"))
            elif prefix := next((p for p in (AGENT, PAPER, SETUP) if self.path.startswith(p)), None):
                self.forward(prefix)
            else:
                self.refuse(404, _failure("NOT_FOUND", self.path))

        do_PUT = do_PATCH = do_DELETE = do_POST

        def do_GET(self) -> None:
            if not self.admitted():
                return
            if live_proxy.matches(self.path):
                return live_proxy.forward(self, live_socket, live_router, token, PAPER_TOKEN)
            if exec_remote.matches(self.path):
                return exec_remote.forward(self, remote, token, PAPER_TOKEN)
            try:
                body_length(self)
            except ValueError as exc:
                return self.refuse(400, _failure("BAD_REQUEST", str(exc)))
            if prefix := next((p for p in (AGENT, PAPER, OVERVIEW, SETUP) if self.path.startswith(p)), None):
                return self.forward(prefix)
            url = urlsplit(self.path)
            if DEV in targets and self.headers.get("Upgrade", "").lower() == "websocket":
                return self.tunnel()
            if DEV in targets and url.path != "/" and not url.path.startswith("/api/"):
                return self.forward(DEV)
            query = {name: values[0] for name, values in parse_qs(url.query).items() if values and values[0]}
            if execution and url.path in RESEARCH_READS:
                self.json(409, ELSEWHERE)
                return
            if url.path == "/":
                self.show_page()
                return
            if url.path in assets:  # a file the page names, kept for good: a build names each by its content
                kind, body, zipped = assets[url.path]
                self.send(200, body, kind, zipped=zipped, cache="private, max-age=31536000, immutable")
                return
            route = {"/api/trial": lambda: self.trial(query), "/api/comparison": lambda: self.comparison(query),
                     "/api/state": lambda: self.line_read("state", query), "/api/bars": lambda: self.bars(query),
                     "/api/testing": lambda: self.line_read("testing", query), "/api/about": self.about}.get(url.path)
            if route is not None:
                route()
                return
            if url.path == "/api/market/local":
                # Yesterday (UTC): a whole day the market can hold, its month's members the contracts now listed.
                self.kept("local", (datetime.now(UTC) - timedelta(days=1)).date().isoformat())
                return
            if url.path == "/api/market-import" and status is not None:
                self.json(*market_import(status, datetime.now(UTC)))
                return
            if url.path not in ("/api/view", "/api/events", "/api/lines", "/api/history", "/api/readings"):
                self.json(404, _failure("NOT_FOUND", url.path))
                return
            line = query.get("line")
            # A kept graph counts only as this build drew it, on a page that follows one named line's head.
            kept = query.get("have", "")
            have = kept if COMMIT.fullmatch(kept) and query.get("build") == hub.build and line and not {"since", "at"} & query.keys() else None
            try:
                since, at = hub.resolve(query.get("since"), query.get("at"))
                if url.path in ("/api/lines", "/api/history", "/api/readings"):
                    with hub.lock:  # the head read last while a live page keeps it fresh; else (a phone's) read once a poll, drawing nothing
                        fresh = hub.head if time.monotonic() - hub.checked <= hub.poll else None
                    read = {"/api/lines": "lines", "/api/history": "history", "/api/readings": "readings"}[url.path]
                    self.send(200, hub.kept(read, at or fresh or json.loads(hub.reads.get(("head", int(time.monotonic() // hub.poll)), hub._head))), JSON)
                    return
            except ProductError as exc:
                self.json(400, exc.body)
                return
            if url.path == "/api/view":
                self.json(*hub.view(line, since, at, have))
                return
            self.events(Client(line, since, at, have))

        def about(self) -> None:
            """What this deployment runs: the product version and the page's build, the newest released version
            (null while unknown), and the ledger's state or the refusal reading it."""
            runs = {"version": hub.version, "build": hub.build, "released": hub.released()}
            try:
                with hub.lock:
                    head = hub.head
                found = json.loads(hub.reads.get(("service", head, int(time.monotonic() // STATUS_SECONDS)), hub.product.service))
            except ProductError as exc:
                self.json(200, {**runs, "ledger": None, "refusal": exc.body})
                return
            self.json(200, {**runs, "ledger": {"running": found["running"], "remote": found.get("remote"),
                                                           "unpublished": bool(found.get("unpublished")),
                                                           "behind_seconds": found.get("behind_seconds"),
                                                           "diverged": bool(found.get("diverged")),
                                                           "commit": found.get("ledger_commit")}})

        def kept(self, read: str, *arguments) -> None:
            """What the hub keeps of the product's `read` for `arguments`, or the product's refusal."""
            try:
                self.send(200, hub.kept(read, *arguments), JSON)
            except ProductError as exc:
                self.json(400, exc.body)

        def trial(self, query: dict[str, str]) -> None:
            """A trial's report at a full ledger commit (immutable, so kept), or the product's refusal."""
            trial_id, at = query.get("trial_id", ""), query.get("at", "")
            if not (trial_id.isascii() and trial_id.isdigit()) or not COMMIT.fullmatch(at):
                self.json(400, _failure("BAD_REQUEST", "give trial_id and at, a full ledger commit"))
                return
            self.kept("trial", int(trial_id), at)

        def comparison(self, query: dict[str, str]) -> None:
            """A version's comparison at a full ledger commit (immutable, so kept), or the product's refusal."""
            registration, trial_id, at = query.get("registration", ""), query.get("trial_id", ""), query.get("at", "")
            if not all(text.isascii() and text.isdigit() for text in (registration, trial_id)) or not COMMIT.fullmatch(at):
                self.json(400, _failure("BAD_REQUEST", "give registration, trial_id and at, a full ledger commit"))
                return
            self.kept("comparison", int(registration), int(trial_id), at)

        def line_read(self, read: str, query: dict[str, str]) -> None:
            """The product's `read` of a line at a full ledger commit (immutable, so kept), or its refusal."""
            line, at = query.get("line", ""), query.get("at", "")
            if not line or not COMMIT.fullmatch(at):
                self.json(400, _failure("BAD_REQUEST", "give line and at, a full ledger commit"))
                return
            self.kept(read, line, at)

        def bars(self, query: dict[str, str]) -> None:
            """A contract's daily bars over whole UTC days at a market day (kept), or the product's refusal."""
            symbol, start, end, at = (query.get(name, "") for name in ("symbol", "start", "end", "at"))
            if query.get("timeframe") != "1d" or not SYMBOL.fullmatch(symbol) or not _market_day(at) or not _days(start, end):
                self.json(400, _failure("BAD_REQUEST", "give symbol, timeframe=1d, start and end (UTC days, start first) and at, a market day (YYYY-MM-DD)"))
                return
            self.kept("bars", symbol, start, end, at)

        def events(self, client: Client) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            hub.join(client)
            try:
                while True:
                    message = client.take(HEARTBEAT)
                    data = f"data: {json.dumps(message)}\n\n" if message else ": heartbeat\n\n"
                    self.wfile.write(data.encode())
            except OSError:
                pass  # the page went away
            finally:
                hub.leave(client)
                self.close_connection = True

        def log_request(self, code="-", size="-") -> None:
            # The page polls: only a failure is news, not the setup port closed after the first start. Live paths may
            # contain malformed input; never put them in access logs.
            if int(code) >= 400 and not live_proxy.matches(self.path) and (code, self.command, self.path) != (502, "GET", SETUP):
                super().log_request(code, size)

        def log_message(self, format: str, *args) -> None:
            sys.stderr.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {format % args}\n")

    return Handler


def serve(product: Product, build: str, host: str, port: int, hosts: list[str],
          agent: str | None = None, paper: str | None = None, status: Path | None = None,
          overview: str | None = None, research: str | None = None, setup: str | None = None, *,
          live_socket: Path | None = None, live_router: str | None = None, version: str | None = None,
          dev_assets: str | None = None, execution: bool = False, remote: Path | None = None,
          exec_socket: Path | None = None) -> None:
    hub = Hub(product, build, mirror=mirror_head(research) if research else None, version=version, released=Released())
    server = Server((host, port), handler(hub, frozenset(hosts or [f"127.0.0.1:{port}", f"localhost:{port}"]), agent, paper,
                                          status, overview, setup, live_socket=live_socket,
                                          live_router=live_router, dev_assets=dev_assets, execution=execution,
                                          remote=remote))
    if exec_socket is not None:  # the release host's execution interface (exec_listener)
        exec_listener.serve_in_background(exec_socket, live_socket, paper)
    for target in (hub.watch, hub.work, hub.work):
        threading.Thread(target=target, daemon=True).start()
    print(f"research graph of {product.ledger} at http://127.0.0.1:{port}/", file=sys.stderr, flush=True)
    server.serve_forever()
