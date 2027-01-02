"""What `ide.py serve` holds of one ledger (Hub): its head, the open pages, the queue of graphs to draw or spare, up
to `CACHED` views, and up to `KEPT` bytes of other reads, the ledger and market state among them for
`STATUS_SECONDS`."""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
import contextlib
from dataclasses import dataclass, field
import json
import threading
import time
from typing import NamedTuple

from . import layout
from .pinned import Pinned
from .product import COMMIT, Product, ProductError, _failure


CACHED = 8
# What the product's reads other than graphs may keep in memory, as the JSON a page is sent, least recently used dropped first.
KEPT = 64 * 2**20
# `/api/about`'s ledger state (its `behind_seconds` moves with time) is read again after this many seconds or a new head.
STATUS_SECONDS = 30


def _stamped(view: dict, commit: str, same: dict) -> dict:
    """A view drawn at another commit as the one at `commit`, with what `same` adds to its summary (its trial counts)."""
    scope = view["scope"]
    return {**view, "widgets": [{**w, **same} if w["type"] == "summary" else w for w in view["widgets"]],
            "scope": {**scope, "ledger_commit": commit, "drawn_commit": scope.get("drawn_commit") or scope["ledger_commit"]}}


@dataclass(eq=False)
class Client:
    """One open page: its line, `since` and `at` (full hashes), the commit of the graph its browser kept (when this
    build drew it) and the latest state not yet sent."""

    line: str | None
    since: str | None
    at: str | None
    have: str | None = None
    pending: dict | None = None
    sent: dict | None = None
    ready: threading.Event = field(default_factory=threading.Event)

    def take(self, timeout: float) -> dict | None:
        self.ready.wait(timeout)
        self.ready.clear()
        message, self.pending = self.pending, None
        return message


class ViewKey(NamedTuple):
    """What a view is drawn for. A Hub serves one ledger with one build, so only these vary."""

    commit: str
    line: str | None
    since: str | None


class Job(NamedTuple):
    """A graph asked for. With `have`, the commit of a graph a page's browser kept, it is a question: whether that graph
    holds at `key`'s commit. Without, a draw, spared when the live graph this server holds of the line holds."""

    key: ViewKey
    pinned: bool  # asked for an `at`: drawn on the history it names, never spared
    have: str | None = None


@dataclass(frozen=True)
class CompletedView:
    view: dict
    live: bool  # historical `at` renders must not replace a line's newest completed live graph


class Hub:
    """Heads, the jobs that draw or spare graphs, kept views and reads, and the open pages' states."""

    def __init__(self, product: Product, build: str, poll: float = 5.0, mirror: Callable[[], str] | None = None,
                 version: str | None = None, released: Callable[[str | None], dict] = lambda version: {"released": None, "withdrawn": False}):
        self.product, self.build, self.poll, self.mirror, self.version = product, build, poll, mirror, version
        self.released = released
        self.reads = Pinned(KEPT)
        self.lock = threading.Condition()
        self.refreshing = threading.Lock()
        self.head: str | None = None
        self.checked = 0.0
        self.fault: dict | None = None  # the last failed head read; cleared by a good one
        self.views: OrderedDict[ViewKey, CompletedView] = OrderedDict()  # completion order, not access order
        self.failed: dict[ViewKey, dict] = {}
        self.jobs: list[Job] = []  # oldest first
        self.running: list[Job] = []
        self.clients: list[Client] = []
        # A kept graph's answers at the head: None when it must be drawn, else what the unchanged state adds. A new head forgets them.
        self.same: dict[tuple[ViewKey, str], dict | None] = {}
        self.history_epoch = 0  # moves when the head's history replaces the one read before; a draw begun before it is dropped

    def kept(self, name: str, *arguments) -> bytes:
        """The JSON of the product's read `name` (a Product method) for `arguments`, kept."""
        if name == "history":  # planned on the market as it is (`market state`), read for up to STATUS_SECONDS
            arguments += (self.reads.get(("market", int(time.monotonic() // STATUS_SECONDS)), self.product.market_state),)
        return self.reads.get((name, *arguments), lambda: getattr(self.product, name)(*arguments))

    # States

    def _client_key(self, client: Client) -> ViewKey | None:
        commit = client.at or self.head
        return None if commit is None else ViewKey(commit, client.line, client.since)

    @staticmethod
    def _scope(key: ViewKey) -> tuple:
        return key[1:]  # line and since; only the commit may differ

    def _available(self, key: ViewKey | None, live: bool) -> ViewKey | None:
        if key in self.views:
            return key
        # An unnamed default can resolve to another line at the new head. Explicit `at` is exact.
        if not live or key is None or key.line is None:
            return None
        return next((old for old in reversed(self.views)
                     if self.views[old].live and self._scope(old) == self._scope(key)), None)

    def _remember(self, key: ViewKey, view: dict, pinned: bool) -> None:
        self.views[key] = CompletedView(view, live=not pinned)
        self.views.move_to_end(key)
        if len(self.views) > CACHED:
            newest = {self._scope(old): old for old, cached in self.views.items() if cached.live}
            protected = set(newest.values())
            victim = next((old for old in self.views if old != key and old not in protected), next(iter(self.views)))
            del self.views[victim]

    def state(self, key: ViewKey | None, live: bool = True, have: str | None = None) -> dict:
        message = self._progress(key, live, have)
        available = self._available(key, live)
        if available is not None and available != key:
            message["available_commit"] = available.commit
        return message

    def _progress(self, key: ViewKey | None, live: bool, have: str | None = None) -> dict:
        """A page's state. A live page (no `at`) is also told, over the view it holds, of a failed refresh."""
        fault = self.fault
        commit = key.commit if key else None
        if live and fault is not None:
            return {"state": "error", "ledger_commit": commit, "error": fault}
        if key in self.views:
            return {"state": "ready", "ledger_commit": commit}
        if key in self.failed:
            return {"state": "error", "ledger_commit": commit, "error": self.failed[key]}
        if key is not None:
            same = None if have is None else self.same.get((key, have))
            if same is not None:
                return {"state": "unchanged", "ledger_commit": commit, **same}
            if have not in (None, commit) and Job(key, False, have) in (*self.running, *self.jobs):
                return {"state": "checking", "ledger_commit": commit}
            if Job(key, False) in self.running or Job(key, True) in self.running:
                return {"state": "computing", "ledger_commit": commit}
            if Job(key, False) in self.jobs or Job(key, True) in self.jobs:
                return {"state": "queued", "ledger_commit": commit}
        if fault is not None:
            return {"state": "error", "ledger_commit": commit, "error": fault}
        return {"state": "fetching", "ledger_commit": commit}

    def _notify(self) -> None:
        for client in self.clients:
            message = self.state(self._client_key(client), client.at is None, client.have)
            if message != client.sent:
                client.sent = client.pending = message
                client.ready.set()
        self.lock.notify_all()

    def _want(self, key: ViewKey, pinned: bool, have: str | None = None) -> None:
        """Draw `key`, unless the graph a browser kept at `have` may hold there: that is asked first and spares the draw."""
        if key in self.views:
            return
        if pinned:
            have = None
        elif have is not None and (key, have) in self.same:
            if self.same[key, have] is not None:
                return
            have = None
        if all(job.key != key or job.have != have for job in (*self.running, *self.jobs)):
            if have is None:
                self.failed.pop(key, None)
            self.jobs.append(Job(key, pinned, have))

    # The head

    def _follows(self, older: str | None, newer: str) -> bool:
        """Whether `newer` continues the history `older` was read on. Only a confirmed ancestor does: a refusal, an
        unknown commit included, counts as a replaced history, which costs a draw and never shows another ledger's graph."""
        if older is None or older == newer:
            return True
        if not (COMMIT.fullmatch(older) and COMMIT.fullmatch(newer)):
            return False
        try:
            return self.product.follows(older, newer)
        except ProductError:
            return False

    def _forget(self) -> None:
        """Drop the graphs and failures of the replaced history (the caller holds the lock)."""
        self.history_epoch += 1
        self.views.clear()
        self.failed.clear()

    def _head(self) -> str:
        """The head from the mirror's controller when there is one; else, or when it gives none, from the product,
        whose refusal is what a page should see."""
        if self.mirror is not None:
            try:
                return self.mirror()
            except (OSError, ValueError):
                pass
        return self.product.commit()

    def current_head(self) -> str:
        """The head a read without `at` is answered at: the one read last while a live page keeps it fresh; else (a
        phone's) read once a poll, drawing nothing. ProductError when it cannot be read."""
        with self.lock:
            if time.monotonic() - self.checked <= self.poll and self.head is not None:
                return self.head
        return json.loads(self.reads.get(("head", int(time.monotonic() // self.poll)), self._head))

    def service(self) -> dict:
        """The ledger's state (`ledger service status`) for the head, read for up to STATUS_SECONDS."""
        with self.lock:
            head = self.head
        return json.loads(self.reads.get(("service", head, int(time.monotonic() // STATUS_SECONDS)), self.product.service))

    def refresh(self, wait: bool = False) -> None:
        """Read the head and, when it moved, fetch every open live page's graph at it."""
        if not self.refreshing.acquire(blocking=wait):
            return
        try:
            try:
                head = self._head()
                index = None
                replaced = not self._follows(self.head, head)
                if replaced:  # reads pinned to the replaced history's commits; a day's bars stay
                    self.reads.drop(lambda key: key[0] != "bars")
                if head != self.head:
                    # navigation metadata has its own error path; it must not block a valid graph
                    with contextlib.suppress(ProductError):
                        index = json.loads(self.kept("lines", head))
            except ProductError as exc:
                with self.lock:
                    self.fault, self.checked = exc.body, time.monotonic()
                    self._notify()
                return
            with self.lock:
                moved, self.head, self.fault = head != self.head, head, None
                self.checked = time.monotonic()
                if replaced:
                    self._forget()
                if moved:
                    self.same.clear()
                    pending, self.jobs = [job for job in self.jobs if job.have is None], []
                    for job in pending:
                        self._want(job.key if job.pinned else job.key._replace(commit=head), job.pinned)
                    for client in self.clients:
                        if client.at is None:
                            self._want(ViewKey(head, client.line, client.since), False, client.have)
                    # An open line no page follows yet is drawn after theirs, so choosing it finds its graph ready.
                    followed = {client.line for client in self.clients if client.at is None}
                    for line in (index or {}).get("lines", []):
                        if not line.get("closed") and line.get("name") not in followed:
                            self._want(ViewKey(head, line["name"], None), False)
                self._notify()
        finally:
            self.refreshing.release()

    def watch(self) -> None:
        """Refresh every `poll` seconds while a live page is open (at once when the first one opens)."""
        while True:
            with self.lock:
                while not any(client.at is None for client in self.clients):
                    self.lock.wait()
                due = self.checked + self.poll - time.monotonic()
            if due > 0:
                time.sleep(min(due, self.poll))
                continue
            self.refresh()

    # Jobs

    def _held(self, job: Job) -> tuple[str, dict] | None:
        """The commit and view of the live graph a draw may be spared by: the newest of the same named line at another
        commit, drawn with the market (the caller holds the lock)."""
        if job.have is not None or job.pinned or job.key.line is None or job.key.since is not None:
            return None
        older = self._available(job.key, True)
        if older is None or self.views[older].view["scope"].get("market_unread"):
            return None
        return older.commit, self.views[older].view

    def _holds(self, key: ViewKey, have: str) -> dict | None:
        """What the graph of `key`'s line drawn at `have` adds to be the one at `key`'s commit (its trial counts; nothing
        at its own commit), or None when `research unchanged` does not say it is the same, a refusal included: the draw
        then meets it and it reaches the page like any other. A refusal of the counts raises."""
        assert key.line is not None  # only a named line's graph is ever compared
        try:
            if self.product.unchanged(key.line, have, key.commit).get("unchanged") is not True:
                return None
        except ProductError:
            return None
        return {} if have == key.commit else {"trial_counts": json.loads(self.kept("counts", key.line, key.commit))["trial_counts"]}

    def _draw(self, key: ViewKey) -> dict:
        graph = self.product.graph(*key)
        graph["line"]["trial_counts"] = json.loads(self.kept("counts", graph["line"]["name"], key.commit))["trial_counts"]
        view = layout.build_view(graph)
        view["scope"] = {**(view["scope"] or {}), "build": self.build}  # what a page's kept view and answers are good for
        return view

    def _next(self) -> Job | None:
        """The oldest job that may start, an open page's first: a question any time, a draw while none runs (lock held)."""
        drawing, asked = any(job.have is None for job in self.running), {self._client_key(c) for c in self.clients}
        return min((j for j in self.jobs if j.have or not drawing), key=lambda j: j.key not in asked, default=None)

    def work(self) -> None:
        """Run jobs in `_next`'s order. `serve` runs two, so a question about a kept graph never waits behind a draw."""
        while True:
            with self.lock:
                while (job := self._next()) is None:
                    self.lock.wait()
                self.jobs.remove(job)
                self.running.append(job)
                epoch, held = self.history_epoch, self._held(job)
                self._notify()
            key, view, same, failure = job.key, None, None, None
            try:
                have = job.have or (held[0] if held else None)
                same = None if have is None else self._holds(key, have)
                if job.have is None:
                    view = self._draw(key) if same is None or held is None else _stamped(held[1], key.commit, same)
            except ProductError as exc:
                failure = exc.body
            except Exception as exc:  # a graph the layout cannot read
                failure = _failure("GRAPH_UNREADABLE", f"{type(exc).__name__}: {exc}")
            with self.lock:
                self.running.remove(job)
                if job.have is not None:  # a refusal of its counts is met by the draw too
                    if key.commit == self.head:
                        self.same[key, job.have] = same
                        self._want(key, False, job.have)
                elif epoch != self.history_epoch:
                    if job.pinned:  # drawn on the history the head left: an `at` page is answered on the new one
                        self._want(key, True)
                elif view is not None:
                    self._remember(key, view, job.pinned)
                else:
                    self.failed[key] = failure or _failure("GRAPH_UNREADABLE", "no view")
                self._notify()

    # Pages

    def resolve(self, since: str | None, at: str | None) -> tuple[str | None, str | None]:
        """Full hashes for `since` and `at` (a ProductError for an unknown reference). The head read last is its own
        hash, as a live page names it when the head moves; another full hash is read once, kept."""
        with self.lock:
            head = self.head
        def full(ref: str | None) -> str | None:
            return (ref if ref == head else json.loads(self.kept("commit", ref)) if COMMIT.fullmatch(ref)
                    else self.product.commit(ref)) if ref else None
        return full(since), full(at)

    def view(self, line: str | None, since: str | None, at: str | None, have: str | None = None) -> tuple[int, dict]:
        """(200, view), (202, state) after asking for it, or (503, failure) when there is no head. Only the
        first head is waited for; a stale one is refreshed in the background, and the page hears of a new head
        through its events."""
        if at is None and self.head is None:
            self.refresh(wait=True)
        elif at is None and time.monotonic() - self.checked > self.poll:
            threading.Thread(target=self.refresh, daemon=True).start()
        with self.lock:
            commit = at or self.head
            if commit is None:
                return 503, self.fault or _failure("LEDGER_UNAVAILABLE", "the head could not be read")
            key = ViewKey(commit, line, since)
            self._want(key, at is not None, have)
            self._notify()
            available = self._available(key, at is None)
            if available is not None:
                return 200, self.views[available].view
            return 202, self.state(key, at is None, have)

    def join(self, client: Client) -> None:
        with self.lock:
            self.clients.append(client)
            key = self._client_key(client)
            if key is not None:
                self._want(key, client.at is not None, client.have)
            self._notify()

    def leave(self, client: Client) -> None:
        with self.lock:
            self.clients.remove(client)


