"""`ide.py serve`: one ledger's research graph as a page that follows the ledger (the standard library, `shared.http` and `shared.page_steps`).

The page is the web renderer's built page: it reads `/api/view` and follows
`/api/events` (Server-Sent Events). The product is reached only through its command line, `ledger
sql` for a head, `research graph` for a graph without its comparisons, `research comparison` for the one a page
opens (`/api/comparison`, at a full ledger commit), `research state --without-image` for the line menu's gates and
review readings (`/api/state`, at a full ledger commit), `replay report --tables` for a trial's report (the Runs
page's backtest, `/api/trial`, at a full ledger commit) and `market bars --timeframe 1d` for a contract's
daily bars (its backtest candles, `/api/bars`, whole UTC days at a market day, YYYY-MM-DD, on the market
profile given or the active one), `market coverage` for the contracts the market directory holds bars of
(`/api/market/local`) and `market state` for the market's newest day and files, so this module imports no product package but `shared.http` (and, through product.py, `shared.page_steps`). Product processes start only while
the container's memory has room for their peak (`GRAPH` for a graph, `HISTORY` for `research history`, `HEAVY` for another read of research data,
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

The product's command line is `product.Product` (that module sets `GRAPH`, `HEAVY`, `HISTORY` and `LIGHT`) and what is held of
the ledger is `hub.Hub` (that module sets `CACHED`, `KEPT` and `STATUS_SECONDS`); this module holds the routes, the
forwarding and the checks.

With a paper URL (the paper daemon, `python -m cli.main paper serve`), requests under `/api/paper/` pass the page's
Host and cross-site checks and are then forwarded to it as they are, the answer streamed back as it arrives, and the
Runs page can start and stop paper runs; without one those paths do not exist. A POST there must also come
from the page itself (`Sec-Fetch-Site: same-origin`) and carry the token this service generated at start
and put in the page (`X-Trade-Paper-Token`), so a page on another port of this host cannot start a run.

With a setup URL (`ledger service run --setup`, open only until the deployment's first start is done), requests
under `/api/setup/` are forwarded with the same checks as a paper action, the token included: this container holds
no key and writes nothing, and it passes on what the page asks for.

With registered remote machines (`--remote`, paper/machines.py), requests under `/api/exec/remote/<machine>/live` and
`/api/exec/remote/<machine>/paper/` pass the checks of a paper action and go to that machine over SSH as the same
request under `/api/` (exec_remote), and `/api/exec/machines` lists them with what each last said (machines). A release host answers its `trade-exec` SSH account apart from this service
(`ide.py exec`, exec_listener).

With an overview URL (the Market page's data, `ide/overview`), GETs under `/api/overview/` are forwarded the
same way and every other method there is refused (405): the overview reads public market data and changes
nothing, so nothing but a read reaches it.

With a market-import status file (the one `market follow` writes, mounted read-only), `/api/market-import`
answers it as it is, read at each request, with whether it is stale by `market.health.check()`'s rule.

With a dev-assets URL (a Vite dev server of `ide/web` on loopback, for working on the page), the page is the dev
server's index.html read at each open, the same metas put in it here, and every other GET outside `/api/` (modules,
styles, Vite's client; an HTML answer, its page for an unknown path, is a 404) and its hot-update WebSocket go to that
server, so the browser talks only to this origin and the token is put in the page here alone. Both must be on loopback.

`/api/about` also names the newest released version, the release list's newest that is not withdrawn, read
anonymously at most once an hour, so a deployment that does not follow versions is told it is behind, and
whether its own was withdrawn with no newer one of its line, which the page that confirms a later line says.

An answer of at least 1 KB goes gzipped to a browser that takes it, as do the paper and overview services' answers,
streams included. The page carries an ETag and is asked for again at each open (an unchanged page costs a 304); the
`/assets/` files it names are kept for good, each named by its content. Everything else stays `no-store`.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass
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
from . import exec_remote, live_proxy, render
from .machines import Fleet
from .hub import Client, Hub
from .product import COMMIT, Product, ProductError, _failure, mirror_head

HEARTBEAT = 15.0
FORWARDED_HEADERS = ("Content-Type", "Accept", "Sec-Fetch-Site", "Sec-Fetch-Mode")
PAPER = "/api/paper/"
JSON = "application/json; charset=utf-8"
GZIP_FROM = 1024  # below this an answer gains little from compressing
PAPER_TOKEN = "X-Trade-Paper-Token"
OVERVIEW = "/api/overview/"
SETUP = "/api/setup/"
# A Paper or setup action's refusals by live_proxy.admit, in this service's words.
ACTION = {"method": ("METHOD_NOT_ALLOWED", "only GET and POST are forwarded"),
          "origin": ("FORBIDDEN", "actions come from the page itself"),
          "length": ("BAD_REQUEST", "{}"), "size": ("TOO_LARGE", "{} bytes"),
          "unframed": ("LENGTH_REQUIRED", "an action names its content length"),
          "incomplete": ("BAD_REQUEST", "the request body is incomplete")}
# What an execution-plane Web (the release host) refuses: the graph, every read behind it and the Market page's held
# contracts; it mounts no market directory.
RESEARCH_READS = frozenset({"/api/view", "/api/events", "/api/history", "/api/trial", "/api/comparison", "/api/state", "/api/testing", "/api/bars",
                            "/api/market/local"})
ELSEWHERE = {"code": "RESEARCH_ON_WORKSTATION", "message": "this host serves Paper and Live only; research is read in the workstation IDE"}
DEV = "/"  # with --dev-assets: what is not the page or under /api/ goes to the Vite dev server
SYMBOL = re.compile(r"[^\W_]+\Z")  # engine.config.SYMBOL: a contract as the market holds it, a non-ASCII coin included
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")  # a UTC day
STALE = timedelta(hours=26)  # market.health.STALE: a status older than this is a stuck command


def _live(target: str) -> bool:
    """Whether a request's target is Live, this computer's or a remote machine's, in whatever form it was sent
    (`http://host/api/live` too, which no route takes)."""
    before, _, route = target.partition("?")[0].partition("#")[0].partition("/api/")
    names = route.split("/", 4)
    return "/" not in before.replace("//", "", 1) and (
        names[0] == "live" or names[:2] == ["exec", "live"] or names[:2] == ["exec", "remote"] and names[3:4] == ["live"])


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
    market.health.check()'s rule (the round in progress, else the last round, began longer ago than STALE); 503 when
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


@dataclass(frozen=True)
class Options:
    """What a deployment adds to the graph, each `ide.py serve` option of that name (cli.py): the services forwarded
    to, the market-import status file, Live's socket and router, the registered remote machines, the dev server, and
    whether this is the execution plane (the release host)."""

    paper: str | None = None
    market_import: Path | None = None
    overview: str | None = None
    research: str | None = None
    setup: str | None = None
    live_socket: Path | None = None
    live_router: str | None = None
    version: str | None = None
    dev_assets: str | None = None
    execution: bool = False
    remote: Path | None = None
    admission: Path | None = None  # this computer's research-only Live control's socket (exec_remote)


def handler(hub: Hub, hosts: frozenset[str], options: Options) -> type[BaseHTTPRequestHandler]:
    if (options.live_socket is None) != (options.live_router is None):
        raise ValueError("Live needs both its private socket and trusted router name")
    token = secrets.token_urlsafe(24)
    fleet = Fleet(options.remote)

    def dressed(page: bytes) -> bytes:
        """The page with the metas only this service puts in it."""
        if options.paper or options.setup or options.live_socket or options.remote:
            page = page.replace(b"</head>", f'<meta name="trade-paper-token" content="{token}">'.encode() + b"</head>", 1)
        if options.execution:
            page = page.replace(b"</head>", b'<meta name="trade-plane" content="execution"></head>', 1)
        if options.remote and not options.live_socket:  # this page's Live is a remote machine's (exec_remote; ide/web
            # lib/plane.ts)
            page = page.replace(b"</head>", b'<meta name="trade-live" content="remote"></head>', 1)
        return page

    page, assets = (b"", {}) if options.dev_assets else (dressed(_page()), render.built_assets())
    zipped_page = gzip.compress(page, 6, mtime=0)
    page_tag = f'"{hashlib.sha256(page).hexdigest()[:32]}'
    # Each forwarded prefix: its service and the code of its absence.
    targets = {prefix: (urlsplit(url), code) for prefix, url, code in (
        (PAPER, options.paper, "PAPER_UNAVAILABLE"),
        (OVERVIEW, options.overview, "OVERVIEW_UNAVAILABLE"),
        (SETUP, options.setup, "SETUP_UNAVAILABLE"),
        (DEV, options.dev_assets, "DEV_ASSETS_UNAVAILABLE")) if url}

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
            target, absent = targets[DEV]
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
            target, absent = targets[DEV]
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
            if self.command != "HEAD":
                self.wfile.write(body)

        def json(self, status: int, value: dict, renew: bool = False) -> None:
            self.send(status, json.dumps(value, ensure_ascii=False).encode(), JSON, renew)

        def admitted(self) -> bool:
            # An OAuth callback or external link may navigate to the page shell. Graphs,
            # subresources and actions still cannot be fetched cross-site.
            navigation = (self.command == "GET" and self.path.partition("?")[0] == "/"
                          and self.headers.get("Sec-Fetch-Mode") == "navigate"
                          and self.headers.get("Sec-Fetch-Dest") == "document")
            if not trusted(self, hosts, () if navigation else ("cross-site",)):
                self.refuse(403, _failure("FORBIDDEN", "requests come from the page itself"))
                return False
            if not self.path.startswith("/"):  # the routes read the path from its first character
                self.refuse(400, _failure("BAD_REQUEST", "a request names its path alone"))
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
            target, absent = targets[prefix]
            body = None  # the overview and the dev server take GETs only, whose length do_GET checked
            if prefix in (PAPER, SETUP):
                try:
                    body = live_proxy.admit(self, token, PAPER_TOKEN)
                except live_proxy.Refused as refused:
                    # A same-origin page may still hold the previous release's nonce. Only this
                    # pre-forward rejection can renew it; upstream refusals must never be retried.
                    self.refuse(refused.status, _failure(*refused.words(ACTION)), renew=refused.renew)
                    return
            headers = {name: value for name in FORWARDED_HEADERS if (value := self.headers.get(name))}
            headers["Host"] = target.netloc
            # A Paper start answers once its recovery check has ended, which the daemon alone limits (#6902).
            upstream = http.client.HTTPConnection(target.hostname or "127.0.0.1", target.port,
                                                  timeout=None if prefix == PAPER and self.command == "POST" else 900)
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
                for name in ("Content-Type", "Cache-Control", "X-Content-Type-Options"):
                    if value := response.getheader(name):
                        # http.client keeps an obs-folded value's line breaks; re-sent, they would start new headers.
                        self.send_header(name, value.replace("\r", "").replace("\n", ""))
                self.send_header("Connection", "close")  # the body ends when the connection does
                # Each chunk is flushed so a stream still arrives as it goes.
                zipper = None
                if kind in ("application/json", "text/event-stream") and self.takes_gzip():
                    zipper = zlib.compressobj(6, wbits=31)
                    self.send_header("Content-Encoding", "gzip")
                    self.send_header("Vary", "Accept-Encoding")
                self.end_headers()
                while chunk := response.read1(65536):
                    self.wfile.write(zipper.compress(chunk) + zipper.flush(zlib.Z_SYNC_FLUSH) if zipper else chunk)
                if zipper:
                    self.wfile.write(zipper.flush())
            except (OSError, http.client.HTTPException):
                # The page went away (a stopped answer), and closing upstream stops the service's answer too; or the service
                # cut its answer short, and so is the page's.
                pass
            finally:
                upstream.close()
                self.close_connection = True

        def handle_any(self) -> None:
            """Every method: the page's checks, then Live and the remote machines (each admits its own
            methods), then a GET or another method."""
            if not self.admitted():
                return
            if live_proxy.matches(self.path):
                live_proxy.forward(self, options.live_socket, options.live_router, token, PAPER_TOKEN)
            elif exec_remote.matches(self.path):
                exec_remote.forward(self, fleet, token, PAPER_TOKEN, options.admission)
            elif self.command == "GET":
                self.get()
            else:
                self.action()

        def __getattr__(self, name: str):
            """http.server looks a method up as `do_<method>` and answers one it does not find itself, unchecked."""
            if name.startswith("do_"):
                return self.handle_any
            raise AttributeError(name)

        def action(self) -> None:
            if self.path.startswith(OVERVIEW) and OVERVIEW in targets:
                self.refuse(405, _failure("METHOD_NOT_ALLOWED", "the overview only answers GET"))
            elif prefix := next((p for p in (PAPER, SETUP) if self.path.startswith(p)), None):
                self.forward(prefix)
            else:
                self.refuse(404, _failure("NOT_FOUND", self.path))

        def get(self) -> None:
            try:
                body_length(self)
            except ValueError as exc:
                return self.refuse(400, _failure("BAD_REQUEST", str(exc)))
            if prefix := next((p for p in (PAPER, OVERVIEW, SETUP) if self.path.startswith(p)), None):
                return self.forward(prefix)
            url = urlsplit(self.path)
            if DEV in targets and self.headers.get("Upgrade", "").lower() == "websocket":
                return self.tunnel()
            if DEV in targets and url.path != "/" and not url.path.startswith("/api/"):
                return self.forward(DEV)
            query = {name: values[0] for name, values in parse_qs(url.query).items() if values and values[0]}
            if options.execution and url.path in RESEARCH_READS:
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
            if url.path == "/api/market-import" and options.market_import is not None:
                self.json(*market_import(options.market_import, datetime.now(UTC)))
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
                    read = {"/api/lines": "lines", "/api/history": "history", "/api/readings": "readings"}[url.path]
                    self.send(200, hub.kept(read, at or hub.current_head()), JSON)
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
            (null while unknown), whether this one was withdrawn with no newer one of its line, and the ledger's state or
            the refusal reading it."""
            runs = {"version": hub.version, "build": hub.build, **hub.released(hub.version)}
            try:
                found = hub.service()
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
            # contain malformed input; never put them in access logs, nor a request line that could not be read.
            if not self.command:
                self.log_message("unreadable request line %s", int(code))
            elif int(code) >= 400 and not _live(self.path) and (code, self.command, self.path) != (502, "GET", SETUP):
                super().log_request(code, size)

        def log_error(self, format: str, *args) -> None:
            pass  # http.server's own refusals, which quote the request line: log_request tells of each

        def log_message(self, format: str, *args) -> None:
            sys.stderr.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {format % args}\n")

    return Handler


def serve(product: Product, build: str, host: str, port: int, hosts: list[str], options: Options) -> None:
    hub = Hub(product, build, mirror=mirror_head(options.research) if options.research else None,
              version=options.version, released=Released().about)
    server = Server((host, port), handler(hub, frozenset(hosts or [f"127.0.0.1:{port}", f"localhost:{port}"]), options))
    for target in (hub.watch, hub.work, hub.work):
        threading.Thread(target=target, daemon=True).start()
    print(f"research graph of {product.ledger} at http://127.0.0.1:{port}/", file=sys.stderr, flush=True)
    server.serve_forever()
