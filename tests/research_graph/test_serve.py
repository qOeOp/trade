"""If these fail, the served research graph no longer follows the ledger: a page asking for a graph gets
it once it is drawn, an open page is told when the head moves and gets the latest graph only, a
slow or failed head read never takes the last view away, another site cannot make the browser fetch graphs, a trial's report and a contract's daily bars are read once each and their refusals reach
the page, only the page itself, with its token, can start a paper run, only reads reach the Market page's
overview, the market-import service's status reaches the page as it is, stale by the healthcheck's rule, and a browser that takes gzip gets it without a stream losing its timing. The product is a stand-in; no ledger or network is used."""

import copy
from datetime import UTC, datetime, timedelta
import gzip
import http.client
import io
import json
import re
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import zlib

from research_graph import cli, serve
from research_graph import product as graph_product
from research_graph.hub import CACHED, Job, ViewKey
from cli.common import _print
from shared.errors import Refusal
from tests.research_graph.test_research_graph import GRAPH
from tests.helpers import http_service, refused, serving

ROOT = Path(__file__).resolve().parents[2]

PAGE = b"<html><head></head>page</html>"
SCRIPT = b"console.log(1);" * 100  # a built page's hashed script, large enough to gzip


def setUpModule():
    """A stand-in page, so no test here installs and builds ide/web; test_research_graph.WebRenderTests
    tests the build."""
    page = mock.patch.object(serve, "_page", return_value=PAGE)
    page.start()
    unittest.addModuleCleanup(page.stop)
    dist = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(dist.cleanup)
    (Path(dist.name) / "assets").mkdir()
    (Path(dist.name) / "assets/index-1a2b.js").write_bytes(SCRIPT)
    (Path(dist.name) / "assets/icon-3c.svg").write_bytes(b"<svg/>")
    built = mock.patch.object(serve.render, "PAGE", Path(dist.name) / "index.html")
    built.start()
    unittest.addModuleCleanup(built.stop)


class FakeProduct:
    """`commit` answers the head (or a ref named in `refs`), waiting for `hold` when it is set and refusing
    with `failure` when that is; `graph` waits for `release` when it is set."""

    ledger = "copy"

    def __init__(self):
        self.head = "a" * 32
        self.refs: dict[str, str] = {}
        self.drawn: list[str] = []
        self.release: threading.Event | None = None
        self.hold: threading.Event | None = None
        self.reading = threading.Event()
        self.failure: dict | None = None
        self.reports: list[tuple[int, str]] = []
        self.read_bars: list[tuple[str, str, str, str]] = []
        self.read_local: list[str] = []
        self.same = False  # `research unchanged`: its answer, or a refusal to raise
        self.asked: list[tuple[str, str, str]] = []
        self.compared: list[tuple[int, int, str]] = []
        self.stated: list[tuple[str, str]] = []
        self.tested: list[tuple[str, str]] = []
        self.trial_counts: dict | None = {"research_trials": 3, "all_purpose_trials": 9}
        self.counted: list[tuple[str, str]] = []
        self.counts_failure: dict | None = None  # `research counts` refuses with this
        self.listed = [{"name": "historical", "closed": True}, {"name": "current", "closed": False}]  # `line list --all`
        self.replaced = False  # the head's history no longer holds the commits read before
        self.market = {"market_day": "2026-05-31", "files": "f1"}  # `market state`
        self.followed: list[tuple[str, str]] = []
        self.resolved: list[str] = []  # refs `commit` was asked for (each a `ledger sql`)

    def follows(self, older, newer):
        self.followed.append((older, newer))
        return not self.replaced

    def counts(self, line, commit):
        self.counted.append((line, commit))
        if self.counts_failure is not None:
            raise serve.ProductError(self.counts_failure)
        return {"trial_counts": self.trial_counts, "ledger_commit": commit}

    def testing(self, line, commit):
        self.tested.append((line, commit))
        if line == "unknown":
            raise serve.ProductError({"code": "LINE_UNKNOWN", "message": "no line unknown"})
        return {"ledger_commit": commit, "multiple_testing": None,
                "deflated_sharpe": {"3": {"effective_trials": 0.5, "trials_with_sweeps": 0.1}}}

    def unchanged(self, line, since, commit):
        self.asked.append((line, since, commit))
        if isinstance(self.same, dict):
            raise serve.ProductError(self.same)
        return {"unchanged": self.same}

    def commit(self, ref=None):
        if ref is None:
            self.reading.set()
            if self.hold is not None:
                self.hold.wait(5)
            if self.failure is not None:
                raise serve.ProductError(self.failure)
            return self.head
        self.resolved.append(ref)
        if ref not in self.refs:
            raise serve.ProductError({"code": "UNKNOWN_REF", "message": ref})
        return self.refs[ref]

    def trial(self, trial_id, commit):
        self.reports.append((trial_id, commit))
        if trial_id == 7:
            raise serve.ProductError({"code": "RUN_NOT_PASSED", "message": "run 7 is failed"})
        return {"trial_id": trial_id, "ledger_commit": commit, "tables": {"daily_returns": []}}

    def comparison(self, registration, trial_id, commit):
        self.compared.append((registration, trial_id, commit))
        if trial_id == 7:
            raise serve.ProductError({"code": "MARKET_UNREACHABLE", "message": "no market"})
        return {"comparison": {"vs_trial": 1}}

    def state(self, line, commit):
        self.stated.append((line, commit))
        if line == "unknown":
            raise serve.ProductError({"code": "LINE_UNKNOWN", "message": "no research line unknown"})
        return {"ledger_commit": commit, "gates": [], "review_every": 5, "unreviewed_trials": [3]}

    def bars(self, symbol, start, end, market_day):
        self.read_bars.append((symbol, start, end, market_day))
        if symbol == "NOPEUSDT":
            raise serve.ProductError({"code": "UNKNOWN_SYMBOL", "message": "no NOPEUSDT at the market day"})
        return {"market_day": market_day, "symbol": symbol, "timeframe": "1d", "bars": {"count": 0, "rows": []}}

    def local(self, day):
        self.read_local.append(day)
        return {"market_day": day, "contracts": [{"symbol": "BTCUSDT", "first_open_ms": 0, "last_open_ms": 60_000}]}

    def readings(self, commit):
        return {"ledger_commit": commit, "lines": [{"name": "line-a", "closed": False, "recommendation": {
            "recommended": "a@1", "eligible": True, "annual_return": 0.25, "max_drawdown": 0.1}}]}

    def lines(self, commit):
        return {"ledger_commit": commit, "lines": self.listed}

    def history(self, commit, market):
        return {"ledger_commit": commit, "short_days": 90, "lines": [{"line": "historical", "rows": [], "market": json.loads(market)}]}

    def market_state(self):
        return self.market

    def graph(self, commit, line, since):
        if self.release is not None:
            self.release.wait(5)
        self.drawn.append(commit)
        graph = copy.deepcopy(GRAPH)
        graph["scope"] = {**graph["scope"], "ledger_commit": commit}
        if line is not None:
            graph["line"]["name"] = line
        return graph


def started(test, handler):
    """The IDE's server on a loopback port answering with `handler` until `test` ends."""
    return serving(test.addCleanup, serve.Server(("127.0.0.1", 0), handler))


def page_server(test, hub=None, **options):
    """The IDE's service with a stand-in page and these serve.Options, answering as `here:1`."""
    with mock.patch.object(serve, "_page", return_value=PAGE):
        return started(test, serve.handler(hub or serve.Hub(FakeProduct(), "build"), frozenset({"here:1"}),
                                           serve.Options(**options)))


def ask(test, server, method, path, body=None, **headers):
    """`server`'s response to one request, its connection closed when `test` ends."""
    conn = http.client.HTTPConnection(*server.server_address, timeout=5)
    test.addCleanup(conn.close)
    conn.request(method, path, body=body, headers={"Host": "here:1", **headers})
    return conn.getresponse()


def stream_events(handler, more: threading.Event) -> None:
    """End an answer's headers and send its body as two events, each but the last once `more` is set."""
    handler.send_header("Transfer-Encoding", "chunked")
    handler.end_headers()
    for piece in (b"data: one\n\n", b"data: two\n\n"):
        handler.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
        handler.wfile.flush()
        more.wait(5)
    handler.wfile.write(b"0\r\n\r\n")


def page_token(test, server) -> str:
    """The token `server` put in its page, which an action must carry."""
    return re.search(r'name="trade-paper-token" content="([^"]+)"', ask(test, server, "GET", "/").read().decode())[1]


def url_of(server) -> str:
    return "http://{}:{}".format(*server.server_address)


def until(condition, seconds=5.0):
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("not reached in time")
        time.sleep(0.01)


class HubTests(unittest.TestCase):
    def setUp(self):
        self.product = FakeProduct()
        self.product.listed = [{"name": "historical", "closed": True}]  # no open line to draw ahead of a page
        self.hub = serve.Hub(self.product, "build", poll=0.05)
        for _ in range(2):  # as `serve` runs them
            threading.Thread(target=self.hub.work, daemon=True).start()

    def states(self, client):
        found = []
        while (message := client.take(0)) is not None:
            found.append(message)
        return found

    def test_a_page_gets_its_graph_once_it_is_drawn(self):
        status, body = self.hub.view(None, None, None)
        self.assertEqual(status, 202)
        self.assertIn(body["state"], ("queued", "computing", "ready"))
        until(lambda: self.hub.view(None, None, None)[0] == 200)
        status, view = self.hub.view(None, None, None)
        self.assertEqual(view["scope"]["ledger_commit"], "a" * 32)
        self.assertEqual(self.product.drawn, ["a" * 32], "a cached view is not drawn again")

    def test_an_open_line_no_page_follows_is_drawn_when_the_head_moves(self):
        self.product.listed = [{"name": "historical", "closed": True}, {"name": "current", "closed": False},
                               {"name": "followed", "closed": False}]
        self.product.same = True
        self.hub.join(serve.Client("followed", None, None, have="0" * 32))
        self.hub.refresh(wait=True)
        until(lambda: ViewKey("a" * 32, "current", None) in self.hub.views and not self.hub.running)
        self.assertEqual(self.hub.view("current", None, None)[0], 200, "choosing the open line finds its graph ready")
        drawn = {key.line for key in self.hub.views}
        self.assertNotIn("historical", drawn, "a closed line is drawn only when a page asks")
        self.assertNotIn("followed", drawn, "a followed line keeps its page's kept-graph check")

    def test_a_page_at_the_head_is_drawn_before_the_open_lines(self):
        self.product.listed = [{"name": "current", "closed": False}]
        self.hub.join(serve.Client("asked", None, None))
        self.hub.refresh(wait=True)
        until(lambda: len(self.hub.views) == 2)
        self.assertEqual([key.line for key in self.hub.views], ["asked", "current"])

    def test_a_line_a_page_asks_for_after_the_head_moves_is_drawn_before_the_open_lines(self):
        self.product.listed = [{"name": f"open-{n}", "closed": False} for n in range(4)]
        self.product.release = threading.Event()
        self.addCleanup(self.product.release.set)
        lines, draw = [], self.product.graph
        self.product.graph = lambda commit, line, since: lines.append(line) or draw(commit, line, since)
        self.hub.refresh(wait=True)
        until(lambda: len(self.hub.running) == 1)
        self.hub.join(serve.Client("asked", None, None))
        self.product.release.set()
        until(lambda: len(self.product.drawn) == 5)
        self.assertEqual(lines[1], "asked", "the asked line waits only for the draw already running")

    def test_a_slow_head_read_does_not_hold_a_page(self):
        until(lambda: self.hub.view(None, None, None)[0] == 200)
        self.product.hold, self.product.head = threading.Event(), "b" * 32
        self.addCleanup(self.product.hold.set)
        self.product.reading.clear()
        threading.Thread(target=self.hub.refresh, daemon=True).start()
        self.product.reading.wait(5)
        time.sleep(0.1)  # the head was read longer than `poll` ago
        started = time.monotonic()
        status, view = self.hub.view(None, None, None)
        self.assertLess(time.monotonic() - started, 1, "the page does not wait for the head read")
        self.assertEqual((status, view["scope"]["ledger_commit"]), (200, "a" * 32), "it gets the last view")
        self.product.hold.set()
        until(lambda: self.hub.view(None, None, None)[1].get("scope", {}).get("ledger_commit") == "b" * 32)

    def test_live_fallback_never_changes_line_scope_or_explicit_snapshot(self):
        until(lambda: self.hub.view("line-a", None, None)[0] == 200)
        self.product.release = threading.Event()
        self.addCleanup(self.product.release.set)
        self.product.head = "b" * 32
        self.hub.refresh(wait=True)
        self.assertEqual(self.hub.view("line-a", None, None)[0], 200)
        self.assertEqual(self.hub.view("line-b", None, None)[0], 202)
        self.assertEqual(self.hub.view("line-a", "s" * 32, None)[0], 202)
        self.assertEqual(self.hub.view("line-a", None, "b" * 32)[0], 202)
        self.assertEqual(self.hub.view(None, None, None)[0], 202, "an unnamed default may have changed lines")

    def test_a_busy_line_does_not_starve_a_pending_line_when_the_head_moves(self):
        first, later = threading.Event(), threading.Event()
        started = []
        draw = self.product.graph

        def graph(commit, line, since):
            started.append((commit, line))
            (first if commit == "a" * 32 else later).wait(5)
            return draw(commit, line, since)

        self.product.graph = graph
        self.addCleanup(later.set)
        self.addCleanup(first.set)
        self.hub.refresh(wait=True)
        self.hub.join(serve.Client("busy", None, None))
        until(lambda: len(started) == 1)
        self.hub.join(serve.Client("new-line", None, None))
        self.product.head = "b" * 32
        self.hub.refresh(wait=True)
        self.product.head = "c" * 32
        self.hub.refresh(wait=True)
        first.set()
        until(lambda: len(started) == 2)
        self.assertEqual(started[1], ("c" * 32, "new-line"), "keep the pending line's place while coalescing heads")

    def test_hot_line_versions_do_not_evict_every_other_line(self):
        until(lambda: self.hub.view("quiet", None, None)[0] == 200)
        for n in range(CACHED + 2):
            self.product.head = f"{n:032x}"
            self.hub.refresh(wait=True)
            until(lambda: self.hub.view("busy", None, None)[0] == 200
                  and self.hub.view("busy", None, None)[1]["scope"]["ledger_commit"] == self.product.head)
        code, view = self.hub.view("quiet", None, None)
        self.assertEqual(code, 200, "switching back still has that line's last completed graph")
        self.assertEqual(view["scope"]["ledger_commit"], "a" * 32)
        self.assertLessEqual(len(self.hub.views), CACHED)

    def test_reading_or_drawing_a_pinned_old_snapshot_does_not_rewind_live_fallback(self):
        until(lambda: self.hub.view("line-a", None, None)[0] == 200)
        self.product.head = "b" * 32
        self.hub.refresh(wait=True)
        until(lambda: self.hub.view("line-a", None, None)[1].get("scope", {}).get("ledger_commit") == "b" * 32)
        self.assertEqual(self.hub.view("line-a", None, "a" * 32)[0], 200)
        until(lambda: self.hub.view("line-a", None, "0" * 32)[0] == 200)
        self.product.release = threading.Event()
        self.addCleanup(self.product.release.set)
        self.product.head = "c" * 32
        self.hub.refresh(wait=True)
        self.assertEqual(self.hub.view("line-a", None, None)[1]["scope"]["ledger_commit"], "b" * 32)

    def test_a_failed_refresh_is_told_over_the_last_view(self):
        client = serve.Client(None, None, None)
        self.hub.refresh(wait=True)
        self.hub.join(client)
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "a" * 32})
        self.product.failure = {"code": "LEDGER_UNAVAILABLE", "message": "the service does not answer"}
        self.hub.refresh(wait=True)
        self.assertEqual((client.sent["state"], client.sent["ledger_commit"], client.sent["error"]["code"]),
                         ("error", "a" * 32, "LEDGER_UNAVAILABLE"))
        self.assertEqual(self.hub.view(None, None, None)[0], 200, "the last view is kept")
        self.product.failure = None
        self.hub.refresh(wait=True)
        self.assertEqual(client.sent, {"state": "ready", "ledger_commit": "a" * 32}, "a good refresh clears it")

    def test_a_replaced_history_drops_the_graphs_and_reads_of_the_old_one(self):
        client = serve.Client("gone", None, None)
        self.hub.refresh(wait=True)
        self.hub.join(client)
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "a" * 32})
        self.hub.kept("trial", 1, "a" * 32)
        self.product.release = threading.Event()
        self.addCleanup(self.product.release.set)
        self.hub.join(serve.Client("other", None, None))  # a draw on the old history, in flight
        until(lambda: Job(ViewKey("a" * 32, "other", None), False) in self.hub.running)
        self.product.same, self.product.replaced, self.product.head = True, True, "b" * 32
        self.hub.refresh(wait=True)
        status, body = self.hub.view("gone", None, None)
        self.assertEqual(status, 202, "no graph of the old ledger is served at the new head")
        self.assertNotIn("available_commit", body)
        self.assertEqual(self.product.followed, [("a" * 32, "b" * 32)])
        self.assertEqual([key for key in self.hub.reads.values if "a" * 32 in key], [], "reads pinned to the old commits are dropped")
        self.product.release.set()
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "b" * 32})
        self.assertEqual(self.product.asked, [], "the old graph is not compared with the new head, it is drawn")
        self.assertNotIn(ViewKey("a" * 32, "other", None), self.hub.views, "the draw begun on the old history is dropped")
        self.assertEqual(self.hub.view("gone", None, None)[1]["scope"]["ledger_commit"], "b" * 32)

    def test_a_head_that_advances_keeps_the_graphs_and_asks_once(self):
        client = serve.Client("line", None, None)
        self.hub.refresh(wait=True)
        self.hub.join(client)
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "a" * 32})
        self.product.same, self.product.head = True, "b" * 32
        self.hub.refresh(wait=True)
        self.hub.refresh(wait=True)
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "b" * 32})
        self.assertEqual(self.product.followed, [("a" * 32, "b" * 32)], "one ancestry read per head move")
        self.assertEqual(self.product.drawn, ["a" * 32])
        self.assertIn(ViewKey("a" * 32, "line", None), self.hub.views)

    def drawn_page(self, line="line", **options):
        client = serve.Client(line, None, None, **options)
        self.hub.refresh(wait=True)
        self.hub.join(client)
        return client

    def test_an_unchanged_line_is_not_drawn_again_and_a_changed_one_is(self):
        client = self.drawn_page()
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "a" * 32})
        self.product.same, self.product.head = True, "b" * 32
        self.hub.refresh(wait=True)
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "b" * 32})
        self.assertEqual(self.product.drawn, ["a" * 32])
        self.assertEqual(self.product.asked, [("line", "a" * 32, "b" * 32)])
        scope = self.hub.view("line", None, None)[1]["scope"]
        self.assertEqual((scope["ledger_commit"], scope["drawn_commit"], scope["build"]), ("b" * 32, "a" * 32, "build"))
        self.assertEqual(self.summary()["trial_counts"], self.product.trial_counts)
        self.assertEqual(self.product.counted, [("line", "a" * 32), ("line", "b" * 32)])
        self.product.trial_counts = {"research_trials": 4, "all_purpose_trials": 12}
        self.product.head = "d" * 32  # a trial elsewhere: the graph holds and its counts move
        self.hub.refresh(wait=True)
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "d" * 32})
        self.assertEqual((self.product.drawn, self.summary()["trial_counts"]), (["a" * 32], self.product.trial_counts))
        self.product.same, self.product.head = False, "c" * 32
        self.hub.refresh(wait=True)
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "c" * 32})
        self.assertEqual(self.product.drawn, ["a" * 32, "c" * 32])
        self.assertEqual(self.product.asked[-1], ("line", "d" * 32, "c" * 32))
        scope = self.hub.view("line", None, None)[1]["scope"]
        self.assertEqual((scope["ledger_commit"], scope.get("drawn_commit")), ("c" * 32, None))

    def test_a_graph_drawn_without_the_market_is_drawn_again(self):
        real = self.product.graph

        def degraded(commit, line, since):
            graph = real(commit, line, since)
            graph["scope"]["market_unread"] = "MARKET_DAY_UNRESOLVED: no such market day"
            return graph

        self.product.graph, self.product.same = degraded, True
        client = self.drawn_page()
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "a" * 32})
        self.product.graph, self.product.head = real, "b" * 32
        self.hub.refresh(wait=True)
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "b" * 32})
        self.assertEqual(self.product.asked, [])
        self.assertIsNone(self.hub.view("line", None, None)[1]["scope"].get("market_unread"))

    def test_a_refused_check_draws_so_the_refusal_reaches_the_page(self):
        client = self.drawn_page()
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "a" * 32})
        self.product.same, self.product.head = {"code": "SCHEMA_MISMATCH", "message": "other schema"}, "b" * 32
        self.hub.refresh(wait=True)
        until(lambda: self.product.drawn == ["a" * 32, "b" * 32])

    def test_only_a_named_line_at_the_head_is_ever_compared(self):
        self.product.same = True
        for line, since in ((None, None), ("line", "s" * 32)):
            client = serve.Client(line, since, None)
            self.hub.refresh(wait=True)
            self.hub.join(client)
            self.product.head = "b" * 32 if line is None else "c" * 32
            until(lambda: client.sent["state"] == "ready")
            self.hub.refresh(wait=True)
            until(lambda: client.sent == {"state": "ready", "ledger_commit": self.product.head})
            self.hub.leave(client)
        self.product.refs["old"] = "e" * 32
        _, at = self.hub.resolve(None, "old")
        pinned = serve.Client("line", None, at)
        self.hub.join(pinned)
        until(lambda: pinned.sent["state"] == "ready")
        self.assertEqual(self.product.asked, [])

    def summary(self):
        return next(w for w in self.hub.view("line", None, None)[1]["widgets"] if w["type"] == "summary")

    def test_counts_that_refuse_refuse_the_graph_they_would_be_shown_on(self):
        refusal = {"code": "LEDGER_CORRUPT", "message": "a capture fails its hash"}
        client = self.drawn_page()
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "a" * 32})
        self.product.same, self.product.head, self.product.counts_failure = True, "b" * 32, refusal
        self.hub.refresh(wait=True)
        until(lambda: client.sent == {"state": "error", "ledger_commit": "b" * 32, "error": refusal, "available_commit": "a" * 32})
        self.product.head = "c" * 32
        keeper = self.drawn_page(have="k" * 32)
        until(lambda: keeper.sent == {"state": "error", "ledger_commit": "c" * 32, "error": refusal, "available_commit": "a" * 32})

    def test_counts_that_refuse_refuse_a_first_draw(self):
        refusal = {"code": "LEDGER_CORRUPT", "message": "a capture fails its hash"}
        self.product.counts_failure = refusal
        client = self.drawn_page()
        until(lambda: client.sent == {"state": "error", "ledger_commit": "a" * 32, "error": refusal})

    def test_a_page_is_told_the_check_is_running_and_its_own_commit_needs_no_counts(self):
        answered, ask = threading.Event(), self.product.unchanged
        self.addCleanup(answered.set)
        self.product.unchanged = lambda *asked: answered.wait(5) and ask(*asked)
        self.product.same = True
        keeper = self.drawn_page(have="k" * 32)
        until(lambda: self.hub.running)
        self.assertEqual(keeper.sent, {"state": "checking", "ledger_commit": "a" * 32})
        answered.set()
        until(lambda: keeper.sent["state"] == "unchanged")
        current = self.drawn_page(have="a" * 32)
        until(lambda: current.sent == {"state": "unchanged", "ledger_commit": "a" * 32})
        self.assertEqual(self.product.counted, [("line", "a" * 32)])

    def test_a_kept_graph_that_holds_spares_the_draw(self):
        self.product.same = True
        client = self.drawn_page(have="k" * 32)
        counts = self.product.trial_counts
        until(lambda: client.sent == {"state": "unchanged", "ledger_commit": "a" * 32, "trial_counts": counts})
        self.assertEqual(self.product.drawn, [])
        self.assertEqual(self.product.asked, [("line", "k" * 32, "a" * 32)])
        self.product.head = "b" * 32  # the head moves on and it still holds
        self.hub.refresh(wait=True)
        until(lambda: client.sent == {"state": "unchanged", "ledger_commit": "b" * 32, "trial_counts": counts})
        self.assertEqual(self.product.drawn, [])

    def test_a_refused_check_of_a_kept_graph_draws_and_the_refusal_reaches_the_page(self):
        self.product.same = {"code": "LEDGER_CORRUPT", "message": "stored bytes differ"}
        real, refusal = self.product.graph, {"code": "LEDGER_CORRUPT", "message": "stored bytes differ"}

        def refused(commit, line, since):
            raise serve.ProductError(refusal)

        self.product.graph = refused
        client = self.drawn_page(have="k" * 32)
        until(lambda: client.sent == {"state": "error", "ledger_commit": "a" * 32, "error": refusal})
        self.product.graph = real

    def test_a_check_never_waits_behind_a_draw_and_one_draw_runs_at_a_time(self):
        self.product.same, self.product.release = True, threading.Event()
        self.addCleanup(self.product.release.set)
        drawing = self.drawn_page(line="busy")
        until(lambda: self.hub.running)
        waiting = self.drawn_page(line="next")
        keeper = self.drawn_page(have="k" * 32)
        until(lambda: keeper.sent["state"] == "unchanged")
        self.assertEqual((drawing.sent["state"], waiting.sent["state"]), ("computing", "queued"))

    def test_a_page_at_a_commit_keeps_it(self):
        self.product.refs["line/x"] = "e" * 32
        _, at = self.hub.resolve(None, "line/x")
        client = serve.Client(None, None, at)
        self.hub.join(client)
        until(lambda: client.sent == {"state": "ready", "ledger_commit": "e" * 32})
        self.product.head = "f" * 32
        self.hub.refresh(wait=True)
        self.assertEqual(client.sent["ledger_commit"], "e" * 32)
        with self.assertRaises(serve.ProductError):
            self.hub.resolve("nowhere", None)

    def test_the_head_a_live_page_names_is_its_own_hash_and_any_other_is_still_read(self):
        self.hub.refresh(wait=True)
        self.assertEqual(self.hub.resolve("a" * 32, "a" * 32), ("a" * 32, "a" * 32), "no `ledger sql` for the head")
        with self.assertRaises(serve.ProductError):
            self.hub.resolve(None, "b" * 32)
        self.product.refs["e" * 32] = self.product.refs["line/x"] = "e" * 32
        for _ in range(3):  # a pinned page's view, events and lines
            self.assertEqual(self.hub.resolve("line/x", "e" * 32), ("e" * 32, "e" * 32))
        self.assertEqual(self.product.resolved, ["b" * 32, "line/x", "e" * 32, "line/x", "line/x"], "a commit is read once, a name each time")
        self.product.replaced, self.product.head = True, "f" * 32
        self.hub.refresh(wait=True)
        self.hub.resolve(None, "e" * 32)
        self.assertEqual(self.product.resolved[-1], "e" * 32, "a replaced history may not hold it: read again")


class ReleasedTests(unittest.TestCase):
    def test_the_newest_release_not_withdrawn_is_read_once_an_interval_and_a_failed_read_keeps_the_last(self):
        def listed(*versions):
            return json.dumps({"releases": [{"version": version, "withdrawn": withdrawn}
                                            for version, withdrawn in versions]}).encode()
        answers = [listed(("0.4.2", False), ("0.4.3", False), ("0.4.4", True)), OSError("offline"), b"{}",
                   listed(("0.4.3", True))]
        calls = []

        def opener(request, timeout):
            calls.append(request.full_url)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return io.BytesIO(answer)

        released = serve.Released("https://example.invalid/list", every=0, opener=opener)
        self.assertEqual([released() for _ in range(4)], ["0.4.3"] * 3 + [None], "none is left")
        self.assertEqual(len(calls), 4)
        answers.append(listed(("1.0.0", False)))
        hourly = serve.Released("https://example.invalid/list", every=3600, opener=opener)
        self.assertEqual((hourly(), hourly()), ("1.0.0", "1.0.0"))
        self.assertEqual(len(calls), 5, "the second read waits for the interval")

    def test_a_version_withdrawn_with_no_newer_one_of_its_line_is_said_to_be(self):
        listed: dict[str, bool] = {}
        released = serve.Released("https://example.invalid/list", every=0, opener=lambda *_, **__: io.BytesIO(json.dumps(
            {"releases": [{"version": version, "withdrawn": gone} for version, gone in listed.items()]}).encode()))
        self.assertEqual(released.about(None), {"released": None, "withdrawn": False}, "nothing listed")
        for versions, runs, withdrawn in (({"0.9.4": False, "0.9.5": True, "0.10.0": False}, "0.9.5", True),
                                          ({"0.9.5": True, "0.9.10": False, "0.10.0": False}, "0.9.5", False),
                                          ({"0.9.5": True, "0.9.6": True, "0.10.0": False}, "0.9.5", True),
                                          ({"1.2.0": True, "1.3.0": False}, "1.2.0", False), ({"1.2.0": True, "2.0.0": False}, "1.2.0", True),
                                          ({"0.9.5": False, "0.10.0": False}, "0.9.5", False), ({"0.10.0": False}, "0.9.5", False),
                                          ({"0.9.5": True}, None, False), ({"0.9.5": True}, "dev", False)):
            with self.subTest(versions=versions, runs=runs):
                listed.clear()
                listed.update(versions)
                self.assertIs(released.about(runs)["withdrawn"], withdrawn)


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.hub = serve.Hub(FakeProduct(), "build", poll=0.05, version="1.2.3")
        threading.Thread(target=self.hub.work, daemon=True).start()
        self.server = page_server(self, self.hub)

    def get(self, path, **headers):
        return ask(self, self.server, "GET", path, **headers)

    def test_about_names_the_version_the_build_and_the_ledger_or_the_refusal_reading_it(self):
        asked = []
        self.hub.product.service = lambda: asked.append(1) or {"running": True, "remote": "https://r/o/l", "ledger_commit": "abc", "pid": 7}
        for _ in range(2):  # every open page asks each minute: one status read serves them for STATUS_SECONDS
            self.assertEqual(json.loads(self.get("/api/about").read()),
                             {"version": "1.2.3", "build": "build", "released": None, "withdrawn": False, "ledger": {"running": True, "remote": "https://r/o/l", "unpublished": False,
                                                           "behind_seconds": None, "diverged": False, "commit": "abc"}})
        self.assertEqual(len(asked), 1)
        self.hub.product.service = lambda: {"running": False, "address": None}
        self.hub.reads.drop(lambda key: key[0] == "service")
        self.assertEqual(json.loads(self.get("/api/about").read())["ledger"],
                         {"running": False, "remote": None, "unpublished": False, "behind_seconds": None,
                          "diverged": False, "commit": None})

        def refused():
            raise serve.ProductError({"code": "LEDGER_UNKNOWN", "message": "no accounts"})
        self.hub.product.service = refused
        self.hub.reads.drop(lambda key: key[0] == "service")
        answer = self.get("/api/about")
        self.assertEqual((answer.status, json.loads(answer.read())),
                         (200, {"version": "1.2.3", "build": "build", "released": None, "withdrawn": False, "ledger": None,
                                "refusal": {"code": "LEDGER_UNKNOWN", "message": "no accounts"}}))

    def test_a_browser_keeps_the_page_and_asks_for_it_again_at_each_open(self):
        first = self.get("/", **{"Accept-Encoding": "gzip, br"})
        self.assertEqual((first.headers["Content-Encoding"], first.headers["Cache-Control"]), ("gzip", "private, no-cache"))
        self.assertEqual(gzip.decompress(first.read()), PAGE)
        again = self.get("/", **{"Accept-Encoding": "gzip, br", "If-None-Match": f'W/{first.headers["ETag"]}'})
        self.assertEqual((again.status, again.read()), (304, b""))
        plain = self.get("/", **{"If-None-Match": first.headers["ETag"]})
        self.assertEqual((plain.status, plain.read()), (200, PAGE), "another encoding is another page")
        self.assertEqual(self.get("/", Host="elsewhere:1", **{"If-None-Match": first.headers["ETag"]}).status, 403)

    def test_the_files_the_page_names_are_kept_for_good_and_nothing_else_is_served_from_assets(self):
        script = self.get("/assets/index-1a2b.js", **{"Accept-Encoding": "gzip"})
        self.assertEqual((script.status, script.headers["Content-Type"], script.headers["Cache-Control"]),
                         (200, "text/javascript; charset=utf-8", "private, max-age=31536000, immutable"))
        self.assertEqual(gzip.decompress(script.read()), SCRIPT)
        icon = self.get("/assets/icon-3c.svg", **{"Accept-Encoding": "gzip"})
        self.assertEqual((icon.headers["Content-Type"], icon.headers.get("Content-Encoding"), icon.read()),
                         ("image/svg+xml", None, b"<svg/>"))
        for path in ("/assets/missing.js", "/assets/../serve.py", "/assets/"):
            with self.subTest(path=path):
                missing = self.get(path)
                self.assertEqual((missing.status, json.loads(missing.read())["code"]), (404, "NOT_FOUND"))
        self.assertEqual(self.get("/assets/index-1a2b.js", Host="elsewhere:1").status, 403)

    def test_a_large_answer_is_gzipped_only_for_a_browser_that_takes_it(self):
        self.assertEqual([serve._takes_gzip(h) for h in ("gzip, br", "br", None, "GZIP;q=0.5", "gzip;q=0")],
                         [True, False, False, True, False])
        path = "/" + "x" * 2000
        zipped = self.get(path, **{"Accept-Encoding": "gzip"})
        self.assertEqual(zipped.headers["Content-Encoding"], "gzip")
        self.assertEqual(zipped.headers["Cache-Control"], "no-store")
        self.assertEqual(json.loads(gzip.decompress(zipped.read()))["code"], "NOT_FOUND")
        plain = self.get(path)
        self.assertNotIn("Content-Encoding", plain.headers)
        self.assertEqual(json.loads(plain.read())["code"], "NOT_FOUND")
        small = self.get("/x", **{"Accept-Encoding": "gzip"})
        self.assertNotIn("Content-Encoding", small.headers)
        self.assertEqual(json.loads(small.read())["code"], "NOT_FOUND")

    def test_only_the_page_itself_reads_graphs(self):
        self.assertEqual(self.get("/").read(), PAGE)
        self.assertEqual(self.get("/api/view", Host="elsewhere:1").status, 403)
        self.assertEqual(self.get("/api/view", **{"Sec-Fetch-Site": "cross-site"}).status, 403)
        response = self.get("/api/view")
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)
        self.assertIn(response.status, (200, 202))
        self.assertEqual(self.get("/api/view?since=nowhere").status, 400)

    def test_external_document_navigation_can_open_the_page_shell(self):
        headers = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                   "Sec-Fetch-Dest": "document"}
        for path in ("/", "/?line=published"):
            response = self.get(path, **headers)
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), PAGE)
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)

    def test_document_navigation_exception_cannot_fetch_data_or_send_actions(self):
        headers = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                   "Sec-Fetch-Dest": "document"}
        for path in ("/api/view", "/api/events", "/api/paper/runs", "/api/research/sync", "/favicon.ico"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path, **headers).status, 403)
        self.assertEqual(self.get("/", Host="elsewhere:1", **headers).status, 403)
        self.assertEqual(self.get("/", **{"Sec-Fetch-Site": "cross-site"}).status, 403)
        for key, value in (("Sec-Fetch-Mode", "cors"), ("Sec-Fetch-Dest", "iframe")):
            with self.subTest(header=key):
                self.assertEqual(self.get("/", **{**headers, key: value}).status, 403)
        self.assertEqual(ask(self, self.server, "POST", "/", b"{}", **headers).status, 403)

    def raw(self, request: bytes) -> tuple[bytes, str]:
        """What the server answers to these bytes, and what it logs."""
        with mock.patch.object(sys, "stderr", io.StringIO()) as log, socket.create_connection(self.server.server_address, timeout=5) as page:
            page.sendall(request)
            page.shutdown(socket.SHUT_WR)
            answer = b"".join(iter(lambda: page.recv(65536), b""))
            until(lambda: log.getvalue() or b" 200 " in answer)
            return answer, log.getvalue()

    def test_every_method_meets_the_pages_checks(self):
        for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE", "PROPFIND"):
            for path in ("/", "/api/paper/runs", "/api/live"):
                for headers in ({"Host": "elsewhere:1"}, {"Sec-Fetch-Site": "cross-site"}):
                    with self.subTest(method=method, path=path, headers=headers):
                        answer = ask(self, self.server, method, path, **headers)
                        self.assertEqual((answer.status, answer.headers["Content-Type"], answer.headers["Cache-Control"]),
                                         (403, serve.JSON, "no-store"))
            if method not in ("GET", "POST"):
                with self.subTest(method=method, admitted=True):
                    self.assertEqual(ask(self, self.server, method, "/").status, 404)
        answer, _ = self.raw(b"HEAD / HTTP/1.1\r\nHost: here:1\r\n\r\n")
        self.assertTrue(answer.endswith(b"\r\n\r\n"), "a HEAD's answer has no body")

    def test_a_target_that_is_not_a_path_is_refused_after_the_pages_checks(self):
        for host, status in ((b"here:1", b"400"), (b"elsewhere:1", b"403")):
            for target in (b"http://here:1/api/about", b"http://[x/", b"*"):
                with self.subTest(target=target, host=host):
                    answer, _ = self.raw(b"GET " + target + b" HTTP/1.1\r\nHost: " + host + b"\r\n\r\n")
                    self.assertEqual(answer.split(b" ")[1], status)

    def test_an_unreadable_request_line_is_answered_and_not_quoted_in_the_log(self):
        for line, code in ((b"GET /api/live/SECRET HTTP/2.0", "505"), (b"GET /api/live/SECRET x HTTP/1.1", "400"),
                           (b"GET /SECRET" + b"x" * 70000 + b" HTTP/1.1", "414")):
            with self.subTest(code=code):
                answer, log = self.raw(line + b"\r\n\r\n")
                self.assertIn(code.encode(), answer)
                self.assertRegex(log, rf"\A\S+ unreadable request line {code}\n\Z")

    def test_a_live_path_is_never_logged(self):
        for path, logged in (("/api/live/runs/SECRET", False), ("/api/exec/remote/box/live/runs/SECRET", False),
                             ("/api/exec/live/candidates/SECRET", False), ("http://here:1/api/live/SECRET", False),
                             ("http:/api/live/SECRET", False),
                             ("/api/exec/remote/box/paper/runs/SECRET", True), ("/api/lively/SECRET", True),
                             ("/api/paper/SECRET?next=/api/live", True)):
            with self.subTest(path), mock.patch.object(sys, "stderr", io.StringIO()) as log:
                self.assertGreaterEqual(self.get(path).status, 400)
                self.assertEqual("SECRET" in log.getvalue(), logged)

    def test_readings_are_the_line_list_with_its_recommendations_read_once_a_commit_and_draw_nothing(self):
        with mock.patch.object(self.hub.product, "readings", wraps=self.hub.product.readings) as read:
            for _ in range(2):
                body = json.loads(self.get("/api/readings").read())
            self.assertEqual((body["ledger_commit"], body["lines"][0]["recommendation"]["recommended"], read.call_count),
                             ("a" * 32, "a@1", 1))
        self.assertEqual(self.hub.product.drawn, [], "F3: no graph is drawn for the phone's readings")
        self.assertEqual(self.get("/api/readings?at=missing").status, 400)
        self.assertEqual(self.get("/api/readings", **{"Sec-Fetch-Site": "cross-site"}).status, 403)
        self.hub.refresh(wait=True)
        self.hub.product.head = "c" * 32  # the head moved while no page follows a graph (a phone's readings)
        time.sleep(0.1)  # past the poll: no live page keeps the head read last fresh
        self.assertEqual(json.loads(self.get("/api/readings").read())["ledger_commit"], "c" * 32)
        time.sleep(0.1)
        self.assertEqual(self.hub.head, "a" * 32, "no graph's head moved")
        self.assertNotIn("c" * 32, self.hub.product.drawn, "no graph drawn at the head they read")

    def test_the_line_index_includes_closed_lines_and_honors_the_snapshot(self):
        self.hub.product.refs["before"] = "b" * 32
        response = self.get("/api/lines?at=before")
        self.assertEqual(response.status, 200)
        body = json.loads(response.read())
        self.assertEqual(body["ledger_commit"], "b" * 32)
        self.assertEqual([item["closed"] for item in body["lines"]], [True, False])
        self.assertEqual(self.get("/api/lines?at=missing").status, 400)
        self.assertEqual(self.get("/api/lines", Host="elsewhere:1").status, 403)
        self.assertEqual(self.get("/api/lines", **{"Sec-Fetch-Site": "cross-site"}).status, 403)

    def test_the_history_page_reads_research_history_at_the_head_or_the_snapshot_once_a_commit_and_market(self):
        self.hub.product.refs["before"] = "b" * 32
        with mock.patch.object(self.hub.product, "history", wraps=self.hub.product.history) as read:
            for _ in range(2):
                body = json.loads(self.get("/api/history?at=before").read())
            self.assertEqual((body["ledger_commit"], body["lines"][0]["line"], read.call_count), ("b" * 32, "historical", 1))
            # An import changes what the test is planned on (a holdout cut, a backfilled month) without a ledger commit (#4172).
            self.hub.product.market = {"market_day": "2026-05-31", "files": "f2"}
            self.hub.reads.drop(lambda key: key[0] == "market")  # STATUS_SECONDS later
            body = json.loads(self.get("/api/history?at=before").read())
            self.assertEqual((body["lines"][0]["market"]["files"], read.call_count), ("f2", 2))
            self.assertEqual(self.get("/api/history?at=missing").status, 400)
        self.assertEqual(self.get("/api/history", **{"Sec-Fetch-Site": "cross-site"}).status, 403)

    def test_the_events_start_with_the_current_state(self):
        response = self.get("/api/events")
        self.assertEqual(response.headers["Content-Type"], "text/event-stream")
        first = json.loads(response.fp.readline().decode().removeprefix("data: "))
        self.assertIn(first["state"], ("fetching", "queued", "computing", "ready"))

    def test_a_kept_graph_counts_only_from_this_build_on_a_named_live_page(self):
        threading.Thread(target=self.hub.work, daemon=True).start()  # as `serve` runs two
        self.hub.product.same = True
        have, other = "k" * 32, "x" * 31
        self.hub.product.refs["z" * 32] = "z" * 32
        for query, counted in ((f"line=a&have={have}&build=build", True), (f"line=b&have={have}&build=older", False),
                               (f"have={have}&build=build", False), (f"line=c&have={other}&build=build", False),
                               (f"line=d&have={have}&build=build&at={'z' * 32}", False)):
            with self.subTest(query):
                before = len(self.hub.product.asked)
                self.get(f"/api/view?{query}").read()
                if counted:
                    until(lambda: len(self.hub.product.asked) > before)
                else:
                    time.sleep(0.05)
                    self.assertEqual(len(self.hub.product.asked), before)

    def test_line_navigation_is_warmed_and_reuses_the_snapshot_index(self):
        with mock.patch.object(self.hub.product, "lines", wraps=self.hub.product.lines) as read:
            self.hub.refresh(wait=True)
            self.assertEqual(read.call_count, 1, "the index is ready before a first graph can be shown")
            for _ in range(3):
                response = self.get("/api/lines")
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())["ledger_commit"], "a" * 32)
            self.assertEqual(read.call_count, 1)
            self.hub.product.head = "b" * 32
            self.hub.refresh(wait=True)
            self.assertEqual(read.call_count, 2)
            self.assertEqual(json.loads(self.get("/api/lines").read())["ledger_commit"], "b" * 32)
            self.assertEqual(read.call_count, 2)

    def test_an_index_failure_does_not_block_a_valid_graph(self):
        with mock.patch.object(self.hub.product, "lines", side_effect=serve.ProductError(
                {"code": "LINE_CORRUPT", "message": "an unrelated line is unreadable"})):
            until(lambda: self.hub.view("valid-line", None, None)[0] == 200)
            response = self.get("/api/lines")
            self.assertEqual(response.status, 400)
            self.assertEqual(json.loads(response.read())["code"], "LINE_CORRUPT")

    def test_a_trial_report_is_read_once_per_commit_and_its_refusal_reaches_the_page(self):
        at = "c" * 32
        for _ in range(2):
            response = self.get(f"/api/trial?trial_id=3&at={at}")
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())["ledger_commit"], at)
        self.assertEqual(self.hub.product.reports, [(3, at)])
        response = self.get(f"/api/trial?trial_id=7&at={at}")
        self.assertEqual((response.status, json.loads(response.read())["code"]), (400, "RUN_NOT_PASSED"))
        for query in ("trial_id=3", f"trial_id=x&at={at}", f"trial_id=%C2%B2&at={at}", "trial_id=3&at=main"):
            self.assertEqual(self.get(f"/api/trial?{query}").status, 400, query)
        self.assertEqual(self.get(f"/api/trial?trial_id=3&at={at}", **{"Sec-Fetch-Site": "cross-site"}).status, 403)
        self.assertEqual(self.hub.product.reports, [(3, at), (7, at)])

    def test_a_comparison_is_read_once_per_commit_and_its_refusal_reaches_the_page(self):
        at = "c" * 32
        for _ in range(2):
            response = self.get(f"/api/comparison?registration=12&trial_id=3&at={at}")
            self.assertEqual((response.status, json.loads(response.read())), (200, {"comparison": {"vs_trial": 1}}))
        self.assertEqual(self.hub.product.compared, [(12, 3, at)])
        response = self.get(f"/api/comparison?registration=12&trial_id=7&at={at}")
        self.assertEqual((response.status, json.loads(response.read())["code"]), (400, "MARKET_UNREACHABLE"))
        for query in ("registration=12&trial_id=3", f"trial_id=3&at={at}", f"registration=registration-a&trial_id=3&at={at}",
                      f"registration=12&trial_id=x&at={at}", f"registration=%C2%B2&trial_id=3&at={at}"):
            self.assertEqual(self.get(f"/api/comparison?{query}").status, 400, query)

    def test_a_line_reading_is_read_once_per_commit_and_its_refusal_reaches_the_page(self):
        at = "c" * 32
        product = self.hub.product
        for kind, asked, key, found in (("state", product.stated, "unreviewed_trials", [3]), (
                "testing", product.tested, "deflated_sharpe", {"3": {"effective_trials": 0.5, "trials_with_sweeps": 0.1}})):
            with self.subTest(kind):
                for _ in range(2):
                    response = self.get(f"/api/{kind}?line=line-a&at={at}")
                    self.assertEqual((response.status, json.loads(response.read())[key]), (200, found))
                self.assertEqual(asked, [("line-a", at)])
                response = self.get(f"/api/{kind}?line=unknown&at={at}")
                self.assertEqual((response.status, json.loads(response.read())["code"]), (400, "LINE_UNKNOWN"))
                for query in (f"at={at}", "line=line-a", "line=line-a&at=main"):
                    self.assertEqual(self.get(f"/api/{kind}?{query}").status, 400, query)

    def test_the_line_state_reads_research_state_without_an_image_and_keeps_what_the_menu_reads(self):
        product = serve.Product.__new__(serve.Product)
        product.ledger = "copy"
        full = {"ledger_commit": "c", "gates": [], "review_every": 5, "unreviewed_trials": [],
                "interpretations": [{"body": "long"}], "line": {"name": "line-a"}}
        with mock.patch.object(serve.Product, "run", return_value=full) as run:
            found = product.state("line-a", "c" * 32)
        self.assertEqual(run.call_args.args, ("research", "state", "--ledger=copy", "--line=line-a", f"--at={'c' * 32}",
                                              "--without-image"))
        self.assertEqual(set(found), set(graph_product.STATE_KEYS))

    def test_daily_bars_at_a_market_day_are_read_once_per_contract_and_days_and_their_refusal_reaches_the_page(self):
        at, days = "2026-10-15", "start=2026-09-01&end=2026-10-01"  # a line's market_day: a DATE, never a hash
        for _ in range(2):
            response = self.get(f"/api/bars?symbol=BTCUSDT&timeframe=1d&{days}&at={at}")
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())["market_day"], at)
        self.assertEqual(self.hub.product.read_bars, [("BTCUSDT", "2026-09-01", "2026-10-01", at)])
        response = self.get(f"/api/bars?symbol=NOPEUSDT&timeframe=1d&{days}&at={at}")
        self.assertEqual((response.status, json.loads(response.read())["code"]), (400, "UNKNOWN_SYMBOL"))
        # A contract named as the market holds it, a non-ASCII coin included, reaches the product's own check.
        from engine import config
        self.assertEqual(serve.SYMBOL.pattern, config.SYMBOL.pattern)
        response = self.get(f"/api/bars?symbol=%E5%B8%81%E5%AE%89%E4%BA%BA%E7%94%9FUSDT&timeframe=1d&{days}&at={at}")
        self.assertEqual((response.status, json.loads(response.read())["symbol"]), (200, "币安人生USDT"))
        for query in (f"symbol=BTCUSDT&timeframe=1m&{days}&at={at}", f"symbol=BTCUSDT&{days}&at={at}",
                      f"symbol=btc;rm&timeframe=1d&{days}&at={at}", f"symbol=BTCUSDT&timeframe=1d&{days}&at=main",
                      f"symbol=BTCUSDT&timeframe=1d&{days}&at=head", f"symbol=BTCUSDT&timeframe=1d&{days}&at={'d' * 32}",
                      f"symbol=BTCUSDT&timeframe=1d&{days}&at=2026-02-30", f"symbol=BTCUSDT&timeframe=1d&{days}&at=2026-10",
                      f"symbol=BTCUSDT&timeframe=1d&{days}&at=2026-10-15T00:00:00Z", f"symbol=BTCUSDT&timeframe=1d&{days}",
                      f"symbol=BTCUSDT&timeframe=1d&start=2026-10-01&end=2026-09-01&at={at}",
                      f"symbol=BTCUSDT&timeframe=1d&start=2026-09-01T12:00:00Z&end=2026-10-01&at={at}",
                      f"symbol=BTCUSDT&timeframe=1d&start=2026-02-30&end=2026-10-01&at={at}"):
            self.assertEqual(self.get(f"/api/bars?{query}").status, 400, query)
        self.assertEqual(self.get(f"/api/bars?symbol=BTCUSDT&timeframe=1d&{days}&at={at}", **{"Sec-Fetch-Site": "cross-site"}).status, 403)
        self.assertEqual(len(self.hub.product.read_bars), 3)

    def test_the_market_directory_contracts_are_read_once_a_utc_day_for_yesterday(self):
        for _ in range(2):
            response = self.get("/api/market/local")
            self.assertEqual((response.status, json.loads(response.read())["contracts"][0]["symbol"]), (200, "BTCUSDT"))
        yesterday = (datetime.now(UTC) - timedelta(days=1)).date().isoformat()
        self.assertEqual(self.hub.product.read_local, [yesterday])

    def test_the_users_pages_read_the_holdout(self):
        product = serve.Product.__new__(serve.Product)
        product.ledger, product.market = "research", None
        with mock.patch.object(serve.Product, "run", return_value={}) as run:
            product.history("a" * 32, b"")
            product.graph("a" * 32, "line", None)
        self.assertEqual([call.args[:3] for call in run.call_args_list],
                         [("research", "history", "--holdout"), ("research", "graph", "--holdout")])

    def test_the_market_directory_contracts_are_market_coverage_data_bounds_of_the_day_s_members(self):
        product = serve.Product.__new__(serve.Product)
        product.market = None
        bounds = {"first_open_ms": 1683304200000, "last_open_ms": 1795219140000}
        # market coverage's rows as diagnose_coverage gives them, cut to what this read uses
        found = {"market_day": "2026-11-20", "coverage": [
            {"symbol": "BTCUSDT", "listing_delisting": {"data_bounds_proxy": {"last": bounds, "mark": bounds}}},
            {"symbol": "NEWUSDT", "listing_delisting": {"data_bounds_proxy": {"last": None, "mark": None}}}]}
        with mock.patch.object(serve.Product, "run", return_value=found) as run:
            self.assertEqual(product.local("2026-11-20"), {"market_day": "2026-11-20", "contracts": [{"symbol": "BTCUSDT", **bounds}]})
        self.assertEqual(run.call_args.args, ("market", "coverage", "--start=2026-11-20T00:00:00Z", "--end=2026-11-20T00:01:00Z"))


# A stand-in product command line in a checkout of its own: `python -m cli.main <what> ...` answers JSON, refuses after a
# warning (the product's own refusal text, `refusal` beside the marks), crashes, is killed by the kernel (SIGKILL), or runs until `release` exists while it marks itself running.
STAND_IN = """import json, os, signal, sys, time
from pathlib import Path
what, mark = sys.argv[1], Path(sys.argv[-1])
if what == "research":  # held like any other read, priced as the command named
    what = "hold"
    sys.argv[2] = sys.argv[3]
if what == "hold":
    mine = mark / str(os.getpid())
    mine.touch()
    while not (mark / "release").exists():
        time.sleep(0.01)
    mine.unlink()
    print(json.dumps({"read": sys.argv[2]}))
elif what == "refuse":
    sys.stderr.write("warning: something first\\n" + (mark / "refusal").read_text())
    sys.exit(2)
elif what == "crash":
    sys.stderr.write('Traceback (most recent call last):\\n{"code": "X"} is not JSON here\\nKeyError: 1\\n')
    sys.exit(1)
elif what == "killed":
    os.kill(os.getpid(), signal.SIGKILL)
"""
MiB = 2**20


def stand_in() -> Path:
    root = Path(tempfile.mkdtemp())
    (root / "cli").mkdir()
    (root / "cli" / "__init__.py").write_text("")
    (root / "cli" / "main.py").write_text(STAND_IN)
    (root / ".venv" / "bin").mkdir(parents=True)
    (root / ".venv" / "bin" / "python").symlink_to(sys.executable)
    return root


class ProductReadsTests(unittest.TestCase):
    def setUp(self):
        self.root, self.marks = stand_in(), Path(tempfile.mkdtemp())

    def running(self) -> int:
        return sum(1 for mark in self.marks.iterdir() if mark.name.isdigit())

    def burst(self, product: serve.Product, reads: list[tuple[str, ...]], expected: int) -> list[dict]:
        """Start every read at once; see `expected` running together and no more, then let them all answer."""
        answers: list[dict] = []
        threads = [threading.Thread(target=lambda r=r: answers.append(product.run(*r))) for r in reads]
        try:
            for thread in threads:
                thread.start()
            deadline = time.monotonic() + 10
            while self.running() < expected and time.monotonic() < deadline:
                time.sleep(0.01)
            time.sleep(0.3)  # a read past the room would start here
            self.assertEqual(self.running(), expected)
        finally:  # a failed check still lets every held read answer, or the test waits out the product's timeout
            (self.marks / "release").touch()
            for thread in threads:
                thread.join(10)
        return answers

    def test_reads_start_only_while_the_containers_memory_has_room_for_their_peak_and_every_read_is_answered(self):
        # The production Web container: 1.5 GiB, its server and overview holding 420 MiB when no read runs.
        held: list[tuple[int, int]] = []

        def memory() -> tuple[int, int]:
            held.append((product.using, self.running()))
            return 1536 * MiB, 420 * MiB
        product = serve.Product(self.root, "copy", memory=memory)
        heavy = [("hold", str(n), "research", "comparison", str(self.marks)) for n in range(6)]
        answers = self.burst(product, heavy, 2)
        self.assertEqual(sorted(answer["read"] for answer in answers), [str(n) for n in range(6)])
        # What the container holds is read only while no read runs: before the first, and again whenever every
        # running read has ended before a waiting one takes its turn (how often depends on that order).
        self.assertTrue(held)
        self.assertEqual(set(held), {(0, 0)})

    def test_a_light_read_does_not_wait_behind_heavy_ones(self):
        product = serve.Product(self.root, "copy", memory=lambda: (1536 * MiB, 420 * MiB))
        heavy = [("hold", str(n), "research", "graph", str(self.marks)) for n in range(4)]
        with mock.patch.object(graph_product, "LIGHT_READS", (("hold", "light"),)):
            answers = self.burst(product, [*heavy, ("hold", "light", str(self.marks))], 3)
        self.assertEqual(len(answers), 5)

    def test_history_reads_run_one_at_a_time_in_the_production_container(self):
        # #4821: two `research history` reads at once (767 MiB anon each) OOM-killed the production Web container.
        product = serve.Product(self.root, "copy", memory=lambda: (1536 * MiB, 444 * MiB))
        answers = self.burst(product, [("research", "history", str(n), str(self.marks)) for n in range(2)], 1)
        self.assertEqual(sorted(answer["read"] for answer in answers), ["0", "1"])

    def test_a_graph_runs_beside_another_read_only_where_its_larger_peak_fits(self):
        # #6999: a draw holds up to 781 MiB where a comparison holds 300; 1400 MiB has room for two comparisons, not for both.
        for limit, together in ((1400, 1), (1600, 2)):
            with self.subTest(limit=limit):
                self.marks = Path(tempfile.mkdtemp())
                product = serve.Product(self.root, "copy", memory=lambda: (limit * MiB, 100 * MiB))
                reads = [("research", what, str(n), str(self.marks)) for n, what in enumerate(("graph", "comparison"))]
                answers = self.burst(product, reads, together)
                self.assertEqual(sorted(answer["read"] for answer in answers), ["0", "1"])

    def test_one_read_runs_at_a_time_when_the_container_has_no_room_for_one(self):
        product = serve.Product(self.root, "copy", memory=lambda: (1024 * MiB, 900 * MiB))
        answers = self.burst(product, [("hold", str(n), str(self.marks)) for n in range(3)], 1)
        self.assertEqual(len(answers), 3)

    def test_the_containers_limit_and_what_it_holds_are_read_from_its_cgroup(self):
        cgroup = Path(tempfile.mkdtemp())
        (cgroup / "memory.max").write_text("1610612736\n")
        (cgroup / "memory.stat").write_text("anon 190889984\nfile 412061696\nkernel 7540736\nkernel_stack 294912\n"
                                            "pagetables 3723264\nsec_pagetables 0\npercpu 2736\nsock 0\n")
        self.assertEqual(graph_product.container_memory(cgroup), (1610612736, 190889984 + 7540736))
        (cgroup / "memory.max").write_text("max\n")
        self.assertEqual(graph_product.container_memory(cgroup)[1], 0)
        self.assertGreater(graph_product.container_memory(cgroup)[0], 0)

    def test_a_read_the_kernel_kills_is_out_of_memory_a_refusal_keeps_its_code_and_any_other_failure_is_product_failed(self):
        _print(printed := io.StringIO(), Refusal("LEDGER_UNAVAILABLE", "the ledger service is not answering").as_dict())
        (self.marks / "refusal").write_text(printed.getvalue())
        product = serve.Product(self.root, "copy")
        for what, code in (("killed", "OUT_OF_MEMORY"), ("refuse", "LEDGER_UNAVAILABLE"), ("crash", "PRODUCT_FAILED")):
            with self.subTest(what):
                caught = refused(product.run, what, str(self.marks), error=serve.ProductError)
            self.assertEqual(caught.body["code"], code)


class MarketImportTests(unittest.TestCase):
    def setUp(self):
        self.status = Path(tempfile.mkdtemp()) / "status.json"
        self.servers = {}
        for name, path in (("with", self.status), ("without", None)):
            self.servers[name] = page_server(self, market_import=path)

    def get(self, server="with", **headers):
        response = ask(self, self.servers[server], "GET", "/api/market-import", **headers)
        return response, json.loads(response.read())

    def test_the_status_reaches_the_page_stale_after_the_healthchecks_limit(self):
        from market import health
        self.assertEqual(serve.STALE, health.STALE)
        now = datetime.now(UTC)
        for age, running, stale in ((25, None, False), (27, None, True),  # hours; a round in progress, as check()
                                    (30, 6, False), (50, 27, True)):
            status = {"at": (now - timedelta(hours=age)).isoformat(),
                      "kinds": {"bars": {"scope": {"state": "caught_up"}}}}
            if running is not None:
                status["running_since"] = (now - timedelta(hours=running)).isoformat()
            self.status.write_text(json.dumps(status))
            self.assertEqual(health.check(self.status, now, list().append), int(stale))
            response, body = self.get()
            self.assertEqual(response.status, 200)
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)
            self.assertEqual((body["status"], body["stale"]), (status, stale))

    def test_a_missing_or_broken_file_is_refused_and_without_one_there_is_no_path(self):
        self.assertEqual(self.get()[1]["code"], "MARKET_IMPORT_UNAVAILABLE")
        for text in ("{", "[]", '{"at": "yesterday"}', '{"kinds": {}}'):
            self.status.write_text(text)
            response, body = self.get()
            self.assertEqual((response.status, body["code"]), (503, "MARKET_IMPORT_UNREADABLE"), text)
        self.assertEqual(self.get("without")[0].status, 404)

    def test_another_site_cannot_read_it(self):
        self.status.write_text(json.dumps({"at": datetime.now(UTC).isoformat()}))
        self.assertEqual(self.get(Host="elsewhere:1")[0].status, 403)
        self.assertEqual(self.get(**{"Sec-Fetch-Site": "cross-site"})[0].status, 403)


class StreamForwardTests(unittest.TestCase):
    """A stand-in paper service records what reaches it and streams its answer in two pieces."""

    def setUp(self):
        self.seen: list[dict] = []
        seen = self.seen
        release = self.release = threading.Event()

        class Paper(serve.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                seen.append({"path": self.path, "host": self.headers["Host"], "body": body})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                if self.path == "/api/paper/folded":
                    self.send_header("Cache-Control", "no-store\r\n Set-Cookie: injected=1")
                stream_events(self, release)

            def log_message(self, *args):
                pass
        self.paper = started(self, Paper)
        self.server = page_server(self, paper=url_of(self.paper))

    def post(self, path, body, **headers):
        return ask(self, self.server, "POST", path, body, **{
            "Content-Type": "application/json", "Sec-Fetch-Site": "same-origin",
            serve.PAPER_TOKEN: page_token(self, self.server), **headers})

    def test_a_request_reaches_the_service_and_its_answer_streams_back(self):
        response = self.post("/api/paper/runs", b'{"q": 1}')
        self.assertEqual(response.status, 200)
        self.assertEqual(response.fp.readline(), b"data: one\n", "the first piece arrives before the answer ends")
        self.release.set()
        self.assertEqual(response.read(), b"\ndata: two\n\n")
        host = "{}:{}".format(*self.paper.server_address)
        self.assertEqual(self.seen, [{"path": "/api/paper/runs", "host": host, "body": b'{"q": 1}'}])

    def test_a_folded_service_header_cannot_add_a_header_to_the_answer(self):
        self.release.set()
        response = self.post("/api/paper/folded", b"{}")
        self.assertIsNone(response.getheader("Set-Cookie"))
        self.assertEqual(response.getheader("Cache-Control"), "no-store Set-Cookie: injected=1")
        response.read()

    def test_another_site_cannot_reach_the_service(self):
        self.assertEqual(self.post("/api/paper/runs", b"{}", **{"Sec-Fetch-Site": "cross-site"}).status, 403)
        self.assertEqual(self.post("/api/paper/runs", b"{}", Host="elsewhere:1").status, 403)
        for headers in ({"Sec-Fetch-Site": "same-site"}, {serve.PAPER_TOKEN: "x"}, {serve.PAPER_TOKEN: ""}):
            self.assertEqual(self.post("/api/paper/runs", b"{}", **headers).status, 403, headers)
        self.assertEqual(self.post("/api/view", b"{}").status, 404, "only forwarded paths take a body")
        self.assertEqual(self.seen, [])


class DevAssetsTests(unittest.TestCase):
    """A stand-in Vite dev server: the page comes from it with the token put in here, its modules and its
    hot-update WebSocket go to it under its own Host, and the API stays this service's."""

    def setUp(self):
        self.seen: list[tuple[str, str | None]] = []
        seen = self.seen

        class Vite(serve.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                seen.append((self.path, self.headers.get("Host")))
                if self.headers.get("Upgrade") == "websocket":
                    self.wfile.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
                    self.wfile.write(self.rfile.read(4))  # echo one frame's worth of bytes
                    self.close_connection = True
                    return
                page = not self.path.startswith("/src/")  # Vite answers any other path with its index.html
                body = b"<html><head><script src=/@vite/client></script></head></html>" if page else b"export {}"
                self.send_response(200)
                self.send_header("Content-Type", "text/html" if page else "text/javascript")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass
        self.vite = started(self, Vite)
        self.vite_host = "{}:{}".format(*self.vite.server_address)
        self.server = page_server(self, paper="http://127.0.0.1:1", dev_assets=f"http://{self.vite_host}")

    def get(self, path, **headers):
        response = ask(self, self.server, "GET", path, **headers)
        return response.status, response.read()

    def test_the_dev_page_carries_the_token_and_its_modules_come_from_vite(self):
        status, page = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"/@vite/client", page)
        self.assertRegex(page, rb'name="trade-paper-token" content="[^"]+"')
        self.assertEqual(self.get("/src/main.tsx"), (200, b"export {}"))
        self.assertEqual(self.get("/api/nothing")[0], 404, "the API stays this service's")
        self.assertEqual(self.get("/src/main.tsx", Host="elsewhere:1")[0], 403)
        self.assertEqual(self.seen, [("/", self.vite_host), ("/src/main.tsx", self.vite_host)])
        self.assertEqual(self.get("/nowhere")[0], 404, "Vite's page for an unknown path comes without the token")

    def test_the_hot_update_socket_reaches_vite(self):
        with socket.create_connection(self.server.server_address, timeout=5) as client:
            client.sendall(b"GET /?token=t HTTP/1.1\r\nHost: here:1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           b"Sec-WebSocket-Protocol: vite-hmr\r\n\r\n")
            answer = b""
            while not answer.endswith(b"\r\n\r\n"):
                answer += client.recv(1)
            self.assertTrue(answer.startswith(b"HTTP/1.1 101"))
            client.sendall(b"ping")
            self.assertEqual(client.recv(4), b"ping")
        self.assertEqual(self.seen, [("/?token=t", self.vite_host)])


class DevAssetsOptionTests(unittest.TestCase):
    def test_dev_assets_are_refused_off_loopback(self):
        for argv in (["--dev-assets", "http://example.com:5173"], ["--dev-assets", "http://127.0.0.1:5173", "--host", "0.0.0.0"],
                     ["--dev-assets", "https://127.0.0.1:5173"]):
            with self.subTest(argv=argv), mock.patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit):
                cli.main(["serve", "--ledger", "x", *argv])


class PaperForwardTests(unittest.TestCase):
    """A stand-in paper daemon records what reaches it."""

    def setUp(self):
        self.seen: list[dict] = []

        def answer(method, path, body, headers):
            self.seen.append({"method": method, "path": path, "body": body, "token": headers.get(serve.PAPER_TOKEN)})
            return 200, {}
        self.server = page_server(self, paper=url_of(http_service(self.addCleanup, answer)))

    def call(self, method, path, body=None, **headers):
        return ask(self, self.server, method, path, body, **{"Content-Type": "application/json", **headers})

    def test_only_the_page_with_its_token_starts_a_run(self):
        token = page_token(self, self.server)
        refused = [self.call("POST", "/api/paper/runs", b"{}", **{"Sec-Fetch-Site": "same-origin"}),
                   self.call("POST", "/api/paper/runs", b"{}", **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: "x"}),
                   self.call("POST", "/api/paper/runs", b"{}", **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: "\xe9\xff"}),
                   self.call("POST", "/api/paper/runs", b"{}", **{"Sec-Fetch-Site": "same-site", serve.PAPER_TOKEN: token})]
        self.assertEqual([response.status for response in refused], [403, 403, 403, 403])
        self.assertEqual(self.seen, [])
        sent = self.call("POST", "/api/paper/runs", b'{"candidate": "a@1"}',
                         **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: token})
        self.assertEqual(sent.status, 200)
        self.assertEqual(self.call("GET", "/api/paper/runs").status, 200)
        self.assertEqual(self.seen, [{"method": "POST", "path": "/api/paper/runs", "body": b'{"candidate": "a@1"}', "token": None},
                                     {"method": "GET", "path": "/api/paper/runs", "body": b"", "token": None}])

    def test_a_start_is_waited_for_however_long_its_recovery_check_takes(self):
        """#6902: the daemon limits it; an answer lost here loses why a start was refused."""
        token, connection, waits = page_token(self, self.server), serve.http.client.HTTPConnection, []

        def upstream(*args, timeout, **kwargs):
            waits.append(timeout)
            return connection(*args, timeout=timeout, **kwargs)
        ours = {"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: token}
        with mock.patch.object(serve.http.client, "HTTPConnection", side_effect=lambda *args, **kwargs: (
                upstream if str(args[1]) != str(self.server.server_address[1]) else connection)(*args, **kwargs)):
            self.assertEqual((self.call("POST", "/api/paper/runs", b"{}", **ours).status, self.call("GET", "/api/paper/runs").status), (200, 200))
        self.assertEqual(waits, [None, 900])

    def test_a_length_that_is_not_plain_digits_is_refused_without_forwarding(self):
        token = page_token(self, self.server)
        oversized = b'{"x": "' + b"a" * serve.live_proxy.MAX_BODY + b'"}'  # -1 would read it all, past the limit
        for length, body in (("-1", oversized), ("abc", b"{}"), ("+2", b"{}"), ("9" * 5000, b"{}")):
            with self.subTest(length), socket.create_connection(self.server.server_address, timeout=5) as raw:
                raw.sendall(f"POST /api/paper/runs HTTP/1.1\r\nHost: here:1\r\nContent-Type: application/json\r\n"
                            f"Sec-Fetch-Site: same-origin\r\n{serve.PAPER_TOKEN}: {token}\r\nConnection: close\r\n"
                            f"Content-Length: {length}\r\n\r\n".encode() + body)
                raw.shutdown(socket.SHUT_WR)
                self.assertTrue(raw.makefile("rb").read().startswith(b"HTTP/1.1 400 "))
        # #5048: a GET with a body on a kept-alive connection is refused (400) and closed for both page and proxy routes.
        smuggled = b"GET / HTTP/1.1\r\nHost: here:1\r\nConnection: close\r\n\r\n"
        for path in ("/", "/api/paper/runs"):
            with self.subTest(path), socket.create_connection(self.server.server_address, timeout=5) as raw:
                raw.sendall(f"GET {path} HTTP/1.1\r\nHost: here:1\r\n"
                            f"Content-Length: {len(smuggled)}\r\n\r\n".encode() + smuggled)
                raw.shutdown(socket.SHUT_WR)
                answered = raw.makefile("rb").read()
            self.assertTrue(answered.startswith(b"HTTP/1.1 400 "))
            self.assertEqual(answered.count(b"HTTP/1.1 "), 1)
        self.assertEqual(self.seen, [])

    def test_an_action_live_would_refuse_is_refused_without_forwarding(self):
        """#5727: a Paper or setup action passes the same admission as a Live one."""
        token = page_token(self, self.server)
        action = {"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: token}
        for method in ("PUT", "PATCH", "DELETE"):
            with self.subTest(method):
                refused = self.call(method, "/api/paper/runs", b"{}", **action)
                self.assertEqual((refused.status, json.loads(refused.read())["code"]), (405, "METHOD_NOT_ALLOWED"))
        for head, body, status in ((b"Content-Length: 10\r\n", b"{}", 400), (b"", b"", 411)):
            with self.subTest(head), socket.create_connection(self.server.server_address, timeout=5) as raw:
                raw.sendall(b"POST /api/paper/runs HTTP/1.1\r\nHost: here:1\r\nSec-Fetch-Site: same-origin\r\n"
                            + f"{serve.PAPER_TOKEN}: {token}\r\nConnection: close\r\n".encode() + head + b"\r\n" + body)
                raw.shutdown(socket.SHUT_WR)
                self.assertTrue(raw.makefile("rb").read().startswith(b"HTTP/1.1 %d " % status))
        self.assertEqual(self.seen, [])

    def test_a_stale_page_can_renew_only_a_same_origin_pre_forward_nonce_refusal(self):
        token = page_token(self, self.server)
        stale = self.call("POST", "/api/paper/runs", b'{"op_id":"original"}',
                          **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: "previous-release"})
        self.assertEqual(stale.status, 403)
        self.assertEqual(stale.getheader(serve.PAPER_TOKEN), token)
        self.assertEqual(self.seen, [])
        sent = self.call("POST", "/api/paper/runs", b'{"op_id":"original"}',
                         **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: stale.getheader(serve.PAPER_TOKEN)})
        self.assertEqual(sent.status, 200)
        self.assertEqual(sent.getheader(serve.PAPER_TOKEN), None)
        for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                        {"Sec-Fetch-Site": "same-origin", "Host": "elsewhere:1"}):
            refused = self.call("POST", "/api/paper/runs", b"{}", **headers)
            self.assertEqual(refused.status, 403)
            self.assertIsNone(refused.getheader(serve.PAPER_TOKEN))
        self.assertEqual(len(self.seen), 1)



class SetupForwardTests(unittest.TestCase):
    """The first-start port is reached like a paper action, and only with a setup URL."""

    def setUp(self):
        self.seen: list[str] = []

        def answer(method, path, body, headers):
            self.seen.append(f"{method} {path} {headers.get('Host')} {body.decode()}")
            return 202, {}
        self.setup = http_service(self.addCleanup, answer)
        self.upstream = f"127.0.0.1:{self.setup.server_address[1]}"
        self.server, self.without = page_server(self, setup=f"http://{self.upstream}"), page_server(self)

    def call(self, method, path, body=None, server=None, **headers):
        return ask(self, server or self.server, method, path, body, **headers)

    def test_only_the_page_with_its_token_starts_the_ledger(self):
        token = page_token(self, self.server)
        refused = [self.call("POST", serve.SETUP, b"{}", **{"Sec-Fetch-Site": "same-origin"}),
                   self.call("POST", serve.SETUP, b"{}", **{"Sec-Fetch-Site": "same-site", serve.PAPER_TOKEN: token}),
                   self.call("POST", serve.SETUP, b"{}", **{"Sec-Fetch-Site": "cross-site", serve.PAPER_TOKEN: token})]
        self.assertEqual([response.status for response in refused], [403, 403, 403])
        self.assertEqual(self.seen, [])
        sent = self.call("POST", serve.SETUP, b'{"repository": "o/r"}',
                         **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: token})
        self.assertEqual(sent.status, 202)
        self.assertEqual(self.call("GET", serve.SETUP).status, 202)
        self.assertEqual(self.seen, [f'POST {serve.SETUP} {self.upstream} {{"repository": "o/r"}}',
                                     f"GET {serve.SETUP} {self.upstream} "])

    def test_a_port_that_closed_is_told_apart_from_no_port_at_all(self):
        self.setup.shutdown()
        self.setup.server_close()
        with mock.patch.object(sys, "stderr", io.StringIO()) as log:
            gone = self.call("GET", serve.SETUP)
            self.assertEqual((gone.status, json.loads(gone.read())["code"]), (502, "SETUP_UNAVAILABLE"))
            self.assertEqual(self.call("GET", serve.SETUP, server=self.without).status, 404)
            token = page_token(self, self.server)
            sent = self.call("POST", serve.SETUP, b"{}", **{"Sec-Fetch-Site": "same-origin", serve.PAPER_TOKEN: token})
            self.assertEqual(sent.status, 502)  # the operator's start, unanswered: logged
        self.assertEqual([line.split('"')[1] for line in log.getvalue().splitlines()],
                         [f"GET {serve.SETUP} HTTP/1.1", f"POST {serve.SETUP} HTTP/1.1"])
        self.assertEqual(self.call("POST", serve.SETUP, b"{}", server=self.without, **{"Sec-Fetch-Site": "same-origin"}).status, 404)


class ExecutionPlaneTests(unittest.TestCase):
    """The release host's Web (--execution-plane) refuses the research graph, its reads and the market's held contracts in words, draws nothing, and
    still lists the lines and their recommendations for picking a version to run."""

    def setUp(self):
        self.hub = serve.Hub(FakeProduct(), "build", poll=0.05)
        threading.Thread(target=self.hub.work, daemon=True).start()
        self.server = page_server(self, self.hub, execution=True)

    def test_research_reads_are_refused_and_lines_and_readings_answer(self):
        for path in sorted(serve.RESEARCH_READS | {"/api/market/local"}) + ["/api/view?line=line"]:
            with self.subTest(path=path):
                answer = ask(self, self.server, "GET", path)
                self.assertEqual((answer.status, json.loads(answer.read())["code"]), (409, "RESEARCH_ON_WORKSTATION"))
        sync = ask(self, self.server, "POST", "/api/research/sync", b"{}", **{"Sec-Fetch-Site": "same-origin"})
        self.assertEqual(sync.status, 404, "no page starts a mirror's sync")
        self.hub.poll = 60
        with mock.patch.object(self.hub.product, "commit", wraps=self.hub.product.commit) as head:
            for path in ("/api/lines", "/api/readings", "/api/lines"):
                self.assertEqual(ask(self, self.server, "GET", path).status, 200, path)
        self.assertEqual(head.call_count, 1, "#4986: the head is read once a poll, not once a request")
        page = ask(self, self.server, "GET", "/").read().decode()
        self.assertIn('<meta name="trade-plane" content="execution">', page)
        self.assertEqual(self.hub.product.drawn, [])


class MalformedAnswerTests(unittest.TestCase):
    """A service that answers something other than HTTP (or stops inside an answer) is a 502, or a short answer, not a
    dropped connection (#3691)."""

    def answered(self, data: bytes) -> tuple[int, bytes]:
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)

        def answer():
            conn, _ = listener.accept()
            with conn:
                conn.recv(65536)
                conn.sendall(data)

        threading.Thread(target=answer, daemon=True).start()
        server = page_server(self, setup=f"http://127.0.0.1:{listener.getsockname()[1]}")
        conn = http.client.HTTPConnection(*server.server_address, timeout=5)
        self.addCleanup(conn.close)
        with mock.patch.object(server, "handle_error") as failed:
            conn.request("GET", serve.SETUP, headers={"Host": "here:1"})
            response = conn.getresponse()
            found = response.status, response.read()
            conn.close()
            self.assertEqual(failed.call_count, 0)
        return found

    def test_an_answer_that_is_not_http_is_a_502(self):
        for data in (b"not http\r\n\r\n", b""):
            status, body = self.answered(data)
            self.assertEqual((status, json.loads(body)["code"]), (502, "SETUP_UNAVAILABLE"), data)

    def test_an_answer_cut_short_ends_the_page_answer(self):
        self.assertEqual(self.answered(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nTransfer-Encoding: chunked\r\n\r\n"
                                       b"4\r\nhalf\r\n"), (200, b"half"))


class OverviewForwardTests(unittest.TestCase):
    """A stand-in overview records what reaches it."""

    def setUp(self):
        self.seen: list[str] = []
        seen = self.seen
        self.more = more = threading.Event()

        class Overview(serve.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                seen.append(f"{self.command} {self.path}")
                self.send_response(200)
                if self.path.endswith("/stream"):
                    self.send_header("Content-Type", "text/event-stream")
                    stream_events(self, more)
                    return
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", "11")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

            do_POST = do_DELETE = do_GET

            def log_message(self, *args):
                pass
        self.overview = started(self, Overview)
        self.server = page_server(self, overview=url_of(self.overview))

    def call(self, method, path, **headers):
        return ask(self, self.server, method, path, b"{}" if method != "GET" else None, **headers)

    def test_a_forwarded_answer_is_gzipped_and_a_stream_still_arrives_as_it_goes(self):
        answer = self.call("GET", "/api/overview/snapshot", **{"Accept-Encoding": "gzip"})
        self.assertEqual(answer.headers["Content-Encoding"], "gzip")
        self.assertEqual(gzip.decompress(answer.read()), b'{"ok":true}')
        plain = self.call("GET", "/api/overview/snapshot")
        self.assertNotIn("Content-Encoding", plain.headers)
        self.assertEqual(plain.read(), b'{"ok":true}')

        stream = self.call("GET", "/api/overview/stream", **{"Accept-Encoding": "gzip"})
        self.assertEqual(stream.headers["Content-Encoding"], "gzip")
        reader, seen = zlib.decompressobj(31), b""
        while b"data: one\n\n" not in seen:
            seen += reader.decompress(stream.read1(65536))
        self.assertFalse(self.more.is_set(), "the first event arrived before the second was sent")
        self.more.set()
        while chunk := stream.read1(65536):
            seen += reader.decompress(chunk)
        self.assertEqual(seen, b"data: one\n\ndata: two\n\n")

    def test_only_the_pages_reads_reach_the_overview(self):
        self.assertEqual(self.call("GET", "/api/overview/snapshot").status, 200)
        refused = [self.call(method, "/api/overview/snapshot", **{"Sec-Fetch-Site": "same-origin"}).status for method in ("POST", "DELETE")]
        self.assertEqual(refused, [405, 405])
        self.assertEqual(self.call("GET", "/api/overview/snapshot", **{"Sec-Fetch-Site": "cross-site"}).status, 403)
        self.assertEqual(self.seen, ["GET /api/overview/snapshot"])
