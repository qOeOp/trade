"""The entry gate's scheduling and judgments (engine.live_connection), without a venue or a native node."""

from concurrent.futures import Future
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from nautilus_trader.common import SocketState
from nautilus_trader.model import BarType, InstrumentId, OrderSide, OrderStatus, OrderType, PositionSide, Quantity, TimeInForce

from engine import boundary, live, live_bars, live_commands as commands, live_comparison, live_connection, live_held, live_observation, live_refetch, live_session, live_settlement, live_source
from engine.live_errors import LiveRefusal
from engine.membership import Membership
from engine.live_records import strategy_ids
from tests.engine.test_live_venue import ERROR_ANSWER, answering_200, fixture, venue_clock
from tests.engine.helpers import native_cache_mock, order_indexes, subscribe
from tests.helpers import refused

SYMBOL = "BTCUSDT"
BAR = BarType.from_str(f"{SYMBOL}-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL")
HOUR = BarType.from_str(f"{SYMBOL}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL")


def manifest(binding: str) -> dict:
    return {"run_id": "gate", "symbols": [SYMBOL], "account_id": "BINANCE-001", "trader_id": "LIVE-001",
            "credential_binding": binding, "source": {"source_sha256": "0" * 64},
            "config": {"environment": "live", "duration_seconds": 3600, "leverage": "50", "drawdown_brake": "0.15"}}


class Cache:
    def __init__(self, positions=(), orders=()):
        self._positions, self._orders = list(positions), list(orders)

    def positions_open(self, instrument_id=None, **_):
        return list(self._positions)

    def orders(self, instrument_id=None, **_):
        return list(self._orders)

    def __getattr__(self, name):
        try:
            return order_indexes(self.orders)[name]
        except KeyError:
            raise AttributeError(name) from None


# How Binance holds the native client ID 6ba7b810-9dad-41d1-80b4-00c04fd430c8: rc7's adapter sends it encoded
# (tests/live_loopback/test_unknown_submit.py decodes what the adapter really sends).
ENCODED = "x-aHRE4BCj-U3H8pGALtjy3FZcL6z1EWU4"


def order(venue_id, status=OrderStatus.ACCEPTED, strategy=None, closed=False, former=()):
    ids = [*former, *([] if venue_id is None else [venue_id])]
    return SimpleNamespace(venue_order_id=venue_id, venue_order_ids=ids, status=status, is_closed=closed, client_order_id="O-" + str(venue_id),
                           strategy_id=strategy, is_reduce_only=False)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.snapshot, _ = fixture()
        self.snapshot["clock"] = venue_clock()  # a comparison's read bounds the clock too
        self.binding = self.snapshot["credential_binding"]
        self.session = live.Session(manifest(self.binding), Path(self.temp.name), "run", account_verified=True)
        self.session.node = mock.Mock()
        self.strategy = strategy_ids(self.session.manifest)[SYMBOL]

    def events(self):
        return [json.loads(row) for row in (self.session.output / "events.jsonl").read_text().splitlines()]

    def socket(self, state, endpoint="user-stream"):
        live_connection.on_socket_state(self.session, SimpleNamespace(client_id="BINANCE", endpoint=endpoint,
                                                                     state=state))

    def test_compare_agrees_and_names_each_disagreement(self):
        position = SimpleNamespace(strategy_id=self.strategy, side=PositionSide.LONG, id="P-1",
                                   quantity=SimpleNamespace(as_decimal=lambda: Decimal("0.002")))
        stop = order("71", strategy=self.strategy)
        snapshot = dict(self.snapshot, positions=[{"symbol": SYMBOL, "positionSide": "LONG", "positionAmt": "0.002"},
                                                  {"symbol": SYMBOL, "positionSide": "SHORT", "positionAmt": "0"}],
                        orders=[], algo_orders=[{"symbol": SYMBOL, "algoId": 71, "actualOrderId": None}])
        with mock.patch("engine.live_venue.time.time_ns", return_value=snapshot["observed_ns"]):
            self.assertEqual(live_comparison.compare(snapshot, Cache([position], [stop]), self.session.manifest), {})
            # A triggered conditional order lists its actual order: either ID matches.
            triggered = dict(snapshot, algo_orders=[{"symbol": SYMBOL, "algoId": 70, "actualOrderId": 71}])
            self.assertEqual(live_comparison.compare(triggered, Cache([position], [stop]), self.session.manifest), {})
            found = live_comparison.compare(dict(snapshot, orders=[{"symbol": SYMBOL, "orderId": 5}]),
                                            Cache([], [stop, order(None, OrderStatus.SUBMITTED, self.strategy),
                                                       order("9", OrderStatus.FILLED, self.strategy, closed=True)]),
                                            self.session.manifest)
        self.assertEqual(found["foreign"], {SYMBOL: [["5"]]})
        self.assertIn("positions", found)
        self.assertEqual(found["in_flight"], {SYMBOL: ["O-None"]})
        self.assertNotIn("native_only", found)
        with mock.patch("engine.live_venue.time.time_ns", return_value=snapshot["observed_ns"]):
            gone = live_comparison.compare(dict(snapshot, algo_orders=[]), Cache([position], [stop]), self.session.manifest)
            foreign = live_comparison.compare(dict(snapshot, positions=[
                *snapshot["positions"], {"symbol": "ETHUSDT", "positionSide": "LONG", "positionAmt": "1"}]),
                Cache([position], [stop]), self.session.manifest)
        self.assertEqual(gone, {"native_only": {SYMBOL: ["71"]}})
        with mock.patch("engine.live_venue.time.time_ns", return_value=snapshot["observed_ns"] + 31 * 10**9):
            slow = live_comparison.compare(snapshot, Cache([position], [stop]), self.session.manifest)
        self.assertEqual(slow, {"observation": ["LIVE_OBSERVATION_STALE"]})  # read again; not a held reason
        self.assertEqual(foreign, {"foreign": {"ETHUSDT": ["position"]}})

    def test_an_order_of_the_run_that_changed_after_the_read_is_not_unknown(self):
        self.session.sources = {SYMBOL: mock.Mock()}
        self.session.cancel_entries = mock.Mock()
        entry = order(None, OrderStatus.SUBMITTED, self.strategy)
        entry.client_order_id = "6ba7b810-9dad-41d1-80b4-00c04fd430c8"
        row = {"symbol": SYMBOL, "orderId": 9}
        flying = {"in_flight": {SYMBOL: ["O-9"]}}
        for name, held, at_venue, found in (
                ("canceled", order("9", OrderStatus.CANCELED, closed=True), row, {"stale_orders": {SYMBOL: [["9"]]}}),
                ("filled", order("9", OrderStatus.FILLED, closed=True), row, {"stale_orders": {SYMBOL: [["9"]]}}),
                ("filled under its triggered ID", order("12", OrderStatus.FILLED, closed=True, former=["9"]),
                 {"symbol": SYMBOL, "algoId": 9}, {"stale_orders": {SYMBOL: [["9"]]}}),
                ("working under a new ID", order("12", former=["9"], strategy=self.strategy), row,
                 {"stale_orders": {SYMBOL: [["9"]]}, "native_only": {SYMBOL: ["12"]}}),
                ("being canceled", order("9", OrderStatus.PENDING_CANCEL), row, flying),
                ("being updated", order("9", OrderStatus.PENDING_UPDATE), row, flying),
                ("submitted, not yet acknowledged", entry,
                 dict(row, clientOrderId=ENCODED),
                 {"in_flight": {SYMBOL: [entry.client_order_id]}})):
            with self.subTest(name), mock.patch.object(live_connection.Strategy, "cancel_all_orders") as cancel_all, \
                    mock.patch.object(live_connection.Strategy, "query_order"), \
                    mock.patch("engine.live_venue.time.time_ns", return_value=self.snapshot["observed_ns"]):
                self.session.connection = live_connection.Connection()
                snapshot = dict(self.snapshot, orders=[at_venue] if "orderId" in at_venue else [],
                                algo_orders=[] if "orderId" in at_venue else [at_venue])
                self.assertEqual(live_comparison.compare(snapshot, Cache([], [held]), self.session.manifest), found)
                live_connection.judge(self.session, Cache([], [held]), snapshot)
                # What check_protection reads a stop's trigger from (#5482): regular orders only, not conditional ones.
                self.assertEqual(self.session.matching, {"9"} if "orderId" in at_venue else set())
                cancel_all.assert_not_called()
                self.assertEqual(self.session.connection.closed, {})
                self.assertTrue(self.session.connection.suspect)
                # Read again, still at Binance: an in-flight one only closes entries until it settles.
                live_connection.judge(self.session, Cache([], [held]), snapshot)
                self.assertEqual(cancel_all.called, "stale_orders" in found)
                self.assertEqual(set(self.session.connection.closed),
                                 {"unknown_orders" if "stale_orders" in found else "unverified"})
                # Control: an order the cache does not hold at all closes entries at the first read, beside such a one, and nothing is canceled.
                self.session.connection = live_connection.Connection()
                cancel_all.reset_mock()
                live_connection.judge(self.session, Cache([], [held]), dict(
                    snapshot, orders=[*snapshot["orders"], {"symbol": SYMBOL, "orderId": 5, "clientOrderId": "web_5"}]))
                cancel_all.assert_not_called()
                self.assertEqual((self.events()[-1]["reason"], self.events()[-1]["foreign"]), ("foreign", {SYMBOL: [["5"]]}))
                self.assertEqual(self.session.connection.suspect, "stale_orders" in found)  # read again soon

    def test_a_working_order_two_reads_running_do_not_list_is_asked_for(self):
        """#6603: a stop that ended while the user stream was down stayed accepted in the cache, and counted as coverage."""
        self.session.sources = {SYMBOL: mock.Mock()}
        self.session.cancel_entries = mock.Mock()
        stop, other = order("71", strategy=self.strategy), order("72", strategy=self.strategy)
        for one in (stop, other):
            one.order_type, one.side, one.is_reduce_only = OrderType.STOP_MARKET, OrderSide.SELL, True
            one.leaves_qty, one.filled_qty = Quantity.from_str("0.001"), Quantity.from_str("0.000")
        gone = {"native_only": {SYMBOL: ["71"]}}
        moved = {"positions": [{"symbol": SYMBOL, "native": {"LONG": "0.002", "SHORT": "0"}, "venue": {"LONG": "0.001", "SHORT": "0"}}]}
        for name, reads, asked in (("one read", [gone], 0), ("two", [gone, gone], 1), ("until it is settled", [gone] * 4, 3),
                                   ("listed between", [gone, {}, gone], 0),
                                   ("an incomplete read between", [gone, {"response": ["LIVE_ACCOUNT_RESPONSE"]}, gone], 1),
                                   ("another order", [{"native_only": {SYMBOL: ["70"]}}, gone], 0),
                                   ("the position differs too", [gone, gone | moved], 1)):
            with self.subTest(name), mock.patch.object(live_connection.Strategy, "query_order") as query:
                self.session.connection = live_connection.Connection()
                for found in reads:
                    with mock.patch.object(live_connection, "compare", return_value=dict(found)):
                        live_connection.judge(self.session, Cache([], [stop, other]), dict(self.snapshot))
                self.assertEqual(query.call_args_list, [mock.call(self.session.sources[SYMBOL], stop)] * asked)
                self.assertEqual(self.session.missing, {SYMBOL: {"71"}} if asked else {})

    def test_a_submitted_stop_is_not_at_binance_once_two_complete_reads_running_begun_after_it_do_not_list_it(self):
        """#6736: Binance answered the stop with a 429 or 5xx, and rc7 leaves it SUBMITTED."""
        self.session.sources = {SYMBOL: mock.Mock()}
        self.session.cancel_entries = mock.Mock()
        native = "6ba7b810-9dad-41d1-80b4-00c04fd430c8"
        flying = {"in_flight": {SYMBOL: [native]}}
        stop, old = order(None, OrderStatus.SUBMITTED, self.strategy), order("70", OrderStatus.PENDING_CANCEL, self.strategy)
        stop.client_order_id = native
        for one in (stop, old):
            one.order_type, one.is_reduce_only = OrderType.STOP_MARKET, True
        target = order("72", OrderStatus.PENDING_CANCEL, self.strategy)
        target.order_type, target.is_reduce_only = OrderType.LIMIT, True
        sent = 1000  # when the run first saw it SUBMITTED, in seconds of the monotonic clock
        listed = {"algo_orders": [{"symbol": SYMBOL, "algoId": 71, "clientAlgoId": ENCODED}]}
        with_old = {"algo_orders": [{"symbol": SYMBOL, "algoId": 70, "clientAlgoId": "web_1"}]}
        cases = (
            ("two", [(1, flying, {}), (12, flying, {})], True),
            ("one", [(12, flying, {})], False),
            ("the first begun before the submission", [(-1, flying, {}), (10, flying, {})], False),
            ("both within a second", [(1, flying, {}), (2, flying, {})], False),
            ("listed at the second", [(1, flying, {}), (12, flying, listed)], False),
            ("listed between", [(1, flying, {}), (12, flying, listed), (23, flying, {})], False),
            ("listed after", [(1, flying, {}), (12, flying, {}), (23, flying, listed)], False),
            ("settled after", [(1, flying, {}), (12, flying, {}), (23, {}, listed)], False),
            ("a slow read", [(1, flying, {}), (12, flying | {"observation": ["LIVE_OBSERVATION_STALE"]}, {})], False),
            ("a slow read, then a complete one", [(1, flying, {}), (12, flying | {"observation": ["LIVE_OBSERVATION_STALE"]}, {}),
                                                (23, flying, {})], True),
            ("an incomplete read", [(1, flying, {}), (12, {"response": ["LIVE_ACCOUNT_RESPONSE"]}, {})], False),
            ("Binance holds another quantity", [(1, flying, {}), (12, flying | {"positions": [
                {"symbol": SYMBOL, "native": {"LONG": "0.002", "SHORT": "0"}, "venue": {"LONG": "0.001", "SHORT": "0"}}]}, {})], False),
            ("an order Binance knows by another ID", [(1, flying, {}), (12, flying | {"stale_orders": {SYMBOL: [["9"]]}}, {})], False),
            ("an earlier stop's cancel is in flight", [(at, {"in_flight": {SYMBOL: [native, "O-70"]}}, with_old) for at in (1, 12)], False),
            ("a target's cancel is in flight", [(at, {"in_flight": {SYMBOL: [native, "O-72"]}}, {"orders": [
                {"symbol": SYMBOL, "orderId": 72, "clientOrderId": "web_2"}]}) for at in (1, 12)], True),
            ("an earlier stop's cancel is in flight, it is gone", [(at, {"in_flight": {SYMBOL: [native, "O-70"]}}, {}) for at in (1, 12)], True),
        )
        for name, reads, unplaced in cases:
            with self.subTest(name):
                self.session.connection, self.session.unplaced = live_connection.Connection(), set()
                self.session.submitted = {native: [float(sent), float(sent)]}
                for at, found, rows in reads:
                    with mock.patch.object(live_connection, "compare", return_value=dict(found)), \
                            mock.patch.object(live_connection.Strategy, "cancel_all_orders"):
                        live_connection.judge(self.session, Cache([], [stop, old, target]), dict(
                            self.snapshot, orders=[], algo_orders=[], monotonic_ns=(sent + at) * 10**9) | rows)
                self.assertEqual(self.session.unplaced, {native} if unplaced else set())
        for name, change in (("an entry", {"is_reduce_only": False}), ("a target", {"order_type": OrderType.LIMIT}),
                             ("accepted, its cancel in flight", {"status": OrderStatus.PENDING_CANCEL})):
            with self.subTest(name), mock.patch.multiple(stop, **change), \
                    mock.patch.object(live_connection, "compare", return_value=dict(flying)):
                self.session.connection, self.session.unplaced = live_connection.Connection(), set()
                for at in (1, 12):
                    live_connection.judge(self.session, Cache([], [stop]), dict(
                        self.snapshot, orders=[], algo_orders=[], monotonic_ns=(sent + at) * 10**9))
                self.assertEqual(self.session.unplaced, set())

    def test_a_failed_read_does_not_count_as_one_without_the_stop(self):
        state = self.session.connection
        state.unlisted, state.last_compare = {"O-1": 5}, 0.0
        state.observation = live_observation.AccountObservation("compare", Future(), time.monotonic())
        state.observation.result.set_exception(LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "HTTP 503"))
        live_connection.tick(self.session, SimpleNamespace(cache=Cache()), time.monotonic())
        self.assertEqual((state.unlisted, self.session.unplaced), ({"O-1": 5}, set()))
        self.assertEqual(self.events()[-1]["found"], {"observation": ["LIVE_ACCOUNT_UNAVAILABLE"]})

    def test_a_position_closed_at_binance_needs_no_stop_while_the_others_cover_what_binance_holds(self):
        """Its stop ended unheard and was canceled, so the answer closes nothing in the cache, and healthy positions of
        the run would be closed for it. One whose stop's end was heard is judged as ever."""
        self.session.sources = {SYMBOL: mock.Mock()}
        self.session.cancel_entries = mock.Mock()
        stops = {"P-1": order("71", strategy=self.strategy), "P-2": order("72", strategy=self.strategy)}
        for one in stops.values():
            one.order_type, one.side, one.is_reduce_only = OrderType.STOP_MARKET, OrderSide.SELL, True
            one.leaves_qty, one.filled_qty = Quantity.from_str("0.001"), Quantity.from_str("0.000")
        positions = [SimpleNamespace(id=name, side=PositionSide.LONG) for name in stops]

        def read(held, missed, working):
            found = {"positions": [{"symbol": SYMBOL, "native": {"LONG": "0.002", "SHORT": "0"},
                                    "venue": {"LONG": held, "SHORT": "0"}}]} if held != "0.002" else {}
            found |= {"native_only": {SYMBOL: missed}} if missed else {}
            with mock.patch.object(live_connection, "compare", return_value=found), \
                    mock.patch.object(live_connection.protection, "orders_of", side_effect=lambda _, name: [stops[name]]), \
                    mock.patch.object(live_connection.Strategy, "query_order"):
                live_connection.judge(self.session, Cache(positions, [stops[name] for name in working]), dict(self.snapshot))
            return self.session.closed_at_venue
        both, answered = ("P-1", "P-2"), ("P-2",)
        self.assertEqual(read("0.001", ["71"], both), set(), "one read")
        self.assertEqual(read("0.001", ["71"], both), {"P-1"})
        self.assertEqual(read("0.001", [], answered), {"P-1"}, "after the answer")
        self.assertEqual(read("0.0015", [], answered), set(), "Binance holds more than the other stop covers")
        self.assertEqual(read("0.001", [], answered), set(), "heard, as this read finds it")
        read("0.002", ["71"], both)
        self.assertEqual(read("0.002", ["71"], both), set(), "Binance holds both")

    def test_a_stale_order_must_show_in_two_reads_running_and_a_rejected_one_is_unknown_at_once(self):
        self.session.sources = {SYMBOL: mock.Mock()}
        self.session.cancel_entries = mock.Mock()
        closed = [order(number, OrderStatus.CANCELED, closed=True) for number in ("8", "9")]
        with mock.patch.object(live_connection.Strategy, "cancel_all_orders") as cancel_all, \
                mock.patch("engine.live_venue.time.time_ns", return_value=self.snapshot["observed_ns"]):
            for number in ("8", "9", None, "8"):  # another order each time, or gone between
                live_connection.judge(self.session, Cache([], closed), dict(
                    self.snapshot, orders=[{"symbol": SYMBOL, "orderId": number}] if number else []))
            cancel_all.assert_not_called()
            # An incomplete read says nothing: the next complete one still settles it.
            live_connection.judge(self.session, Cache([], closed), dict(self.snapshot, orders=[{}]))
            live_connection.judge(self.session, Cache([], closed), dict(
                self.snapshot, orders=[{"symbol": SYMBOL, "orderId": "8"}]))
            cancel_all.assert_called_once()
            self.session.connection = live_connection.Connection()
            rejected = order(None, OrderStatus.REJECTED, closed=True)  # never acknowledged, judged rejected locally
            rejected.client_order_id = "6ba7b810-9dad-41d1-80b4-00c04fd430c8"
            live_connection.judge(self.session, Cache([], [rejected]), dict(self.snapshot, orders=[
                {"symbol": SYMBOL, "orderId": 9, "clientOrderId": ENCODED}]))
            self.assertEqual(cancel_all.call_count, 2)

    def pending(self, ts_init, gtd_seconds=None, bar_type=None):
        tif = TimeInForce.GTD if gtd_seconds is not None else TimeInForce.GTC
        expires = ts_init + (gtd_seconds or 0) * 10**9  # a LimitOrder has both; every other order type, expire_time only
        entry = SimpleNamespace(client_order_id="O-1", ts_init=ts_init, side=OrderSide.BUY, order_type=OrderType.LIMIT,
                                has_price=True, price="90.00", has_trigger_price=False, quantity="0.003",
                                time_in_force=tif, expire_time_ns=expires, expire_time=expires,
                                instrument_id=BAR.instrument_id)
        return live_session.PendingEntry(entry, mock.Mock(), None, bar_type and SimpleNamespace(bar_type=bar_type))

    def test_a_closed_gate_holds_entries_only_for_recoverable_reasons(self):
        self.socket(SocketState.DISCONNECTED)
        self.assertFalse(live_connection.entries_open(self.session))
        self.assertTrue(live_connection.holdable(self.session))
        self.assertFalse(self.session.stopping)
        # An entry waiting for its account check when the gate closes is held: its check is dropped, it stays queued.
        session = live.Session(manifest(self.binding), self.session.output, "run", account_verified=True)
        session.node = mock.Mock()
        now = time.time_ns()
        queued = self.pending(now, gtd_seconds=640)
        session.pending_entries.append(queued)
        session.account_observation = observation = mock.Mock()
        live_connection.close_entries(session, "disconnected")
        observation.result.cancel.assert_called_once()
        self.assertIsNone(session.account_observation)
        self.assertEqual(session.pending_entries, [queued])
        self.assertEqual(queued.deadline_ns, now + 39 * 10**9)  # GTD 640 s: sent with 601 s left at the latest
        self.assertFalse(session.stopping)
        commands.dispatch_entry(session)  # nothing is sent and nothing ends while the gate is closed
        queued.submit.assert_not_called()
        self.assertFalse(session.stopping)
        held = [row for row in self.events() if row["event"] == "entry_held"]
        self.assertEqual((held[0]["client_order_id"], held[0]["reasons"], held[0]["side"], held[0]["type"]),
                         ("O-1", ["disconnected"], "BUY", "LIMIT"))
        # A reason no check clears refuses the held entries: the run ends, and the refusal is journaled.
        live_connection.close_entries(session, "unknown_orders")
        self.assertEqual(session.pending_entries, [])
        self.assertTrue(session.failed and session.stopping)
        refused = [row for row in self.events() if row["event"] == "entry_refused"][-1]
        self.assertEqual((refused["code"], refused["detail"]), ("LIVE_CONNECTION_UNVERIFIED", "unknown_orders"))
        self.assertIsNotNone(refused["held_ns"])
        # A new entry at a gate closed for such a reason is refused at once (engine.live_source).
        self.assertFalse(live_connection.holdable(session) or live_connection.deniable(session))

    def late(self, session, late=True):
        session.cache_guard = session.cache_guard or mock.Mock()
        session.cache_guard.health.return_value = not late
        return session.check_storage()

    def test_a_late_answer_of_the_native_cache_holds_entries_without_a_deadline_and_reopens_at_once(self):
        pending, now = self.pending(time.time_ns(), bar_type=BAR), time.monotonic()
        self.session.pending_entries.append(pending)
        self.assertTrue(self.late(self.session), "late is no failure")
        self.assertEqual((live_connection.reasons(self.session), pending.held, pending.deadline_ns),
                         ({"persistence_late"}, True, None))
        self.assertFalse(live_connection.held_bar(self.session, SimpleNamespace(bar_type=BAR)))  # the next bar goes on
        with mock.patch.object(live_observation, "start_observation") as start:
            self.session.connection.observation = read = mock.Mock()
            live_connection.tick(self.session, SimpleNamespace(cache=Cache()), now)
            self.assertIsNone(self.session.connection.observation)  # nothing is judged on a cache not confirmed
            read.result.cancel.assert_called_once()
            commands.dispatch_entry(self.session)
            start.assert_not_called()
            self.assertTrue(self.late(self.session, False))
            start.assert_called_once_with(self.session, "entry")
        self.assertEqual((self.session.connection.closed, self.session.pending_entries), ({}, [pending]))
        self.assertFalse(self.session.stopping or self.session.failed)
        self.assertEqual([row["event"] for row in self.events()], ["storage_late", "entry_held", "storage_answered"])

    def test_a_cache_late_again_and_again_denies_the_entry_alone_after_a_minute(self):
        pending = self.pending(time.time_ns())
        self.session.pending_entries.append(pending)
        self.session.entry_gate = mock.Mock()
        for late in (True, False, True):
            with mock.patch.object(live_observation, "start_observation"):
                self.late(self.session, late)
        observer, waits = SimpleNamespace(cache=Cache()), self.session.connection.unsent_since
        live_connection.tick(self.session, observer, waits + 59.9)  # (waits + 60) - waits may round to over 60
        self.session.entry_gate.deny_order.assert_not_called()
        with mock.patch.object(live_connection.time, "monotonic", return_value=waits + 60.1):
            live_connection.tick(self.session, observer, waits + 60.1)
        self.session.entry_gate.deny_order.assert_called_once_with(pending.order, "it waited over a minute for the native cache or the start's first data")
        self.assertEqual(self.session.pending_entries, [])
        self.assertEqual(self.session.connection.unsent_since, waits + 60.1)  # the next one waits its own minute
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_an_entry_denied_for_another_reason_restarts_the_next_ones_minute(self):
        first, second = self.pending(time.time_ns()), self.pending(time.time_ns())
        self.session.pending_entries.extend((first, second))
        self.session.entry_gate = mock.Mock()
        self.late(self.session)
        waits = self.session.connection.unsent_since
        with mock.patch.object(live_connection.time, "monotonic", return_value=waits + 55):
            live_connection.deny_staged(self.session, "contract_status", only=lambda pending: pending is first)
        live_connection.tick(self.session, SimpleNamespace(cache=Cache()), waits + 61)
        self.session.entry_gate.deny_order.assert_called_once_with(first.order, mock.ANY)
        self.assertEqual(self.session.pending_entries, [second])

    def test_a_late_answer_lifts_no_other_reason_and_gives_way_to_its_deadline(self):
        pending = self.pending(time.time_ns())
        self.session.pending_entries.append(pending)
        self.late(self.session)
        self.socket(SocketState.DISCONNECTED)
        self.assertEqual(pending.deadline_ns, pending.order.ts_init + live_connection.HOLD_NS)
        self.assertTrue(self.late(self.session, False))
        self.assertEqual(set(self.session.connection.closed), {"disconnected"})
        self.assertEqual([row["event"] for row in self.events()], ["storage_late", "entry_held", "entries_closed", "storage_answered"])

    def test_a_late_answer_keeps_an_agreeing_comparison_and_the_next_is_asked_at_once(self):
        state = self.session.connection
        state.closed, state.agreed, state.last_compare, state.observation = {"unverified": 0.0}, 1, 100.0, mock.Mock()
        self.late(self.session)
        live_connection.tick(self.session, SimpleNamespace(cache=Cache()), 101.0)
        self.late(self.session, False)
        with mock.patch.object(live_observation, "observe_account") as read:
            live_connection.tick(self.session, SimpleNamespace(cache=Cache()), 102.0)
        read.assert_called_once_with(self.session, "compare")
        self.assertEqual((state.agreed, set(state.closed)), (1, {"unverified"}))

    def test_a_late_answer_drops_a_starts_own_read_before_it_grows_stale(self):
        self.session.account_verified, self.session.account_observation = False, (read := mock.Mock(purpose="connected"))
        self.late(self.session)
        read.result.cancel.assert_called_once()
        self.assertIsNone(self.session.account_observation)  # the Observer asks again

    def test_two_stalls_deny_nothing_while_entries_go_out_between_them(self):
        self.session.pending_entries.append(self.pending(time.time_ns()))
        self.late(self.session)
        self.session.pending_entries.clear()
        commands.dispatch_entry(self.session)  # the queue emptied
        self.session.pending_entries.append(self.pending(time.time_ns()))
        with mock.patch.object(live_observation, "start_observation"):
            self.late(self.session, False)
        with mock.patch.object(live_connection.time, "monotonic", return_value=time.monotonic() + 61):
            self.late(self.session)
            live_connection.tick(self.session, SimpleNamespace(cache=Cache()), time.monotonic())
        self.assertEqual(len(self.session.pending_entries), 1)

    def test_an_entry_whose_own_check_finds_the_answer_late_is_held_unsent(self):
        pending = self.pending(time.time_ns())
        self.session.pending_entries.append(pending)
        read: Future = Future()
        read.set_result(self.snapshot)
        self.session.account_observation = live_observation.AccountObservation("entry", read, time.monotonic(), time.monotonic())
        with mock.patch.object(commands, "require_admission"), mock.patch.object(live_connection, "contract"), \
                mock.patch.object(commands.live_terms, "terms"), mock.patch.object(commands, "require_entry", side_effect=lambda *_: self.late(self.session)):
            commands.dispatch_entry(self.session)
        self.assertEqual((self.session.pending_entries, self.session.account_observation), ([pending], None))
        pending.submit.assert_not_called()
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_a_claim_on_what_the_cache_kept_waits_for_the_late_answer(self):
        self.session.cache_guard = mock.Mock()
        self.session.cache_guard.health.side_effect = [False, False, True]
        self.assertTrue(self.session.settle_storage())
        self.session.persistence_late = self.session.journal_failed = True  # both on one disk: no wait without end
        self.assertFalse(self.session.settle_storage())
        self.session.journal_failed = False
        self.session.cache_guard.health.side_effect = [False, LiveRefusal("LIVE_CACHE_HEALTH", "silent")]
        self.assertFalse(self.session.settle_storage())
        self.assertTrue(self.session.persistence_failed and self.session.stopping)

    def test_without_a_native_denial_a_held_entry_ends_the_run_at_its_deadline_or_at_the_next_bar_of_its_type(self):
        self.socket(SocketState.DISCONNECTED)
        now = time.time_ns()
        entry = self.pending(now, bar_type=BAR)
        live_connection.hold(self.session, entry)
        self.assertEqual(entry.deadline_ns, now + 60 * 10**9)
        self.assertIsNone(self.session.account_observation)  # no observation while the gate is closed
        other = BarType.from_str(f"{SYMBOL}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL")
        self.assertFalse(live_connection.held_bar(self.session, SimpleNamespace(bar_type=other)))
        self.assertTrue(live_connection.held_bar(self.session, SimpleNamespace(bar_type=BAR)))
        self.assertTrue(self.session.stopping and self.session.failed)
        self.assertEqual([row["detail"] for row in self.events() if row["event"] == "entry_refused"], ["entry_hold_bar"])

        session = live.Session(manifest(self.binding), self.session.output, "run", account_verified=True)
        session.node = mock.Mock()
        session.connection.closed["disconnected"] = 0.0
        live_connection.hold(session, self.pending(now))
        observer = SimpleNamespace(cache=Cache())
        with mock.patch("engine.live_connection.time.time_ns", return_value=now + 60 * 10**9):
            live_connection.tick(session, observer, 1.0)
        self.assertFalse(session.stopping)
        with mock.patch("engine.live_connection.time.time_ns", return_value=now + 60 * 10**9 + 1):
            live_connection.tick(session, observer, 2.0)
        self.assertTrue(session.stopping and session.failed)
        self.assertEqual([row["detail"] for row in self.events() if row["event"] == "entry_refused"][-1],
                         "entry_hold_expired")

    def test_a_held_entry_at_its_limit_is_denied_alone_and_the_run_goes_on(self):
        """#6605: before the source sees the next bar of the type it decided on, and at the deadline."""
        self.session.entry_gate = gate = mock.Mock()
        now, hour = time.time_ns(), BarType.from_str(f"{SYMBOL}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL")
        self.socket(SocketState.DISCONNECTED)
        minute, slower, queued = self.pending(now, bar_type=BAR), self.pending(now + 5, bar_type=hour), self.pending(now, bar_type=BAR)
        for entry in (minute, slower):
            live_connection.hold(self.session, entry)
        self.session.pending_entries.append(queued)  # never held: it waits on for its read (#6597)
        self.assertFalse(live_connection.held_bar(self.session, SimpleNamespace(bar_type=BAR)))  # the source gets the bar
        gate.deny_order.assert_called_once_with(minute.order, "entry_hold_bar")
        self.assertEqual(self.session.pending_entries, [slower, queued])
        with mock.patch("engine.live_connection.time.time_ns", return_value=slower.deadline_ns + 1):
            live_connection.tick(self.session, SimpleNamespace(cache=Cache()), 1.0)
        self.assertEqual(gate.deny_order.call_args.args, (slower.order, "entry_hold_expired"))
        self.assertEqual(self.session.pending_entries, [queued])
        self.assertEqual([row["detail"] for row in self.events() if row["event"] == "entry_denied"],
                         ["entry_hold_bar", "entry_hold_expired"])
        self.assertFalse(self.session.stopping or self.session.failed)
        gate.deny_order.side_effect = RuntimeError("native")  # not denied: the run ends and the source sees no bar
        live_connection.hold(self.session, queued)
        self.assertTrue(live_connection.held_bar(self.session, SimpleNamespace(bar_type=BAR)))
        self.assertTrue(self.session.stopping and self.session.failed)

    def test_without_a_native_denial_the_bar_bound_ends_the_run_before_the_source_sees_the_bar(self):
        seen = []
        on_bar = live_source._gated("on_bar", lambda source, bar: seen.append((bar, self.session.deciding)))
        source = SimpleNamespace(_live=self.session, _live_symbol=SYMBOL)
        self.session.evidence = mock.Mock()
        bar = SimpleNamespace(bar_type=BAR)
        with mock.patch.object(live_bars, "bar", return_value=False):
            on_bar(source, bar)  # the source decides on this bar: an entry it submits now carries it
            self.assertEqual(seen, [(bar, bar)])
            self.assertIsNone(self.session.deciding)
            self.socket(SocketState.DISCONNECTED)
            live_connection.hold(self.session, self.pending(time.time_ns(), bar_type=BAR))
            on_bar(source, bar)
        self.assertEqual(len(seen), 1)
        self.assertTrue(self.session.stopping and self.session.failed)

    def test_each_bar_the_boundary_hands_is_decided_on_as_its_own_type_and_none_after_a_stop(self):
        """#5117: a close's hour decided on as the hour, not as the minute that brought it, and a source timer due with
        them on no bar; the minute's alert hands nothing once a stop was asked for, a source timer included."""
        from nautilus_trader.trading import Strategy
        seen, alerts = [], {}
        clock = SimpleNamespace(set_time_alert_ns=lambda name, at, callback: alerts.setdefault(at, callback),
                                cancel_timer=lambda name: alerts.pop(int(name.removeprefix("boundary-"))))
        hour = BarType.from_str(f"{SYMBOL}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL")
        ordered = live_source._ordered({"on_bar": lambda source, bar: seen.append((bar.ts_init, self.session.deciding.bar_type))})
        on_bar = live_source._gated("on_bar", ordered["on_bar"])
        source = type("Source", (), {})()
        source._live, source._live_symbol = self.session, SYMBOL
        self.session.evidence = mock.Mock()
        close = 1000 * 3_600_000_000_000
        with mock.patch.object(Strategy, "clock", SimpleNamespace(__get__=lambda *_: clock)), \
                mock.patch.object(live_bars, "bar", return_value=False), \
                mock.patch.object(live_connection, "held_bar", return_value=False), \
                mock.patch.object(live_bars, "flat_after_gap", return_value=False):
            for kind in (BAR, hour):
                subscribe(source, str(kind), close - 1)
            timers = live_source.LiveClock(clock, source)
            timers.set_time_alert_ns("own", close, lambda event: seen.append(("timer", self.session.deciding)))
            on_bar(source, SimpleNamespace(bar_type=hour, ts_event=close - 1_000_000, ts_init=1))
            alerts.pop(close)(SimpleNamespace(ts_event=close))  # the source's timer, due with the close's bars
            on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=close - 1_000_000, ts_init=2))
            self.assertEqual(seen, [(2, BAR), (1, hour), ("timer", None)])
            self.assertIsNone(self.session.deciding)
            later = close + 3_600_000_000_000  # its hour is waited for
            on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=later - 1_000_000, ts_init=3))
            timers.set_time_alert_ns("own", later + 1, lambda event: seen.append(("timer", "after the stop")))
            alerts.pop(later + 1)(SimpleNamespace(ts_event=later + 1))  # waits with the close's minute
            with mock.patch.object(self.session, "observe_stop_intent", return_value=True):
                alerts.pop(later + 60_000_000_000)(None)
        self.assertEqual(seen, [(2, BAR), (1, hour), ("timer", None)], "the alert hands nothing after the stop")

    def test_a_bar_handed_after_the_one_that_held_an_entry_ends_the_run_before_the_source_sees_it(self):
        """#5117: the held-bar bound applies when engine.boundary hands a bar, not only when one arrives: the minute
        that releases an earlier close's minute was checked before that minute held an entry."""
        from nautilus_trader.trading import Strategy
        seen = []

        def decide(source, bar):
            seen.append(bar.ts_init)
            self.socket(SocketState.DISCONNECTED)
            live_connection.hold(self.session, self.pending(time.time_ns(), bar_type=BAR))
        clock = SimpleNamespace(set_time_alert_ns=mock.Mock(), cancel_timer=mock.Mock())
        on_bar = live_source._gated("on_bar", live_source._ordered({"on_bar": decide})["on_bar"])
        source = type("Source", (), {})()
        source._live, source._live_symbol = self.session, SYMBOL
        self.session.evidence = mock.Mock()
        close = 1000 * 3_600_000_000_000
        with mock.patch.object(Strategy, "clock", SimpleNamespace(__get__=lambda *_: clock)), \
                mock.patch.object(live_bars, "bar", return_value=False), \
                mock.patch.object(live_bars, "flat_after_gap", return_value=False):
            for kind in (BAR, BarType.from_str(f"{SYMBOL}-PERP.BINANCE-1-HOUR-LAST-EXTERNAL")):
                subscribe(source, str(kind), close - 1)
            for at in (1, 2):  # the close's hour never comes: the next minute hands the close's minute, then itself
                ended = close + (at - 1) * 60_000_000_000
                on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=ended - 1_000_000, ts_init=at))
        self.assertEqual(seen, [1])
        self.assertTrue(self.session.stopping and self.session.failed)

    def test_reopening_checks_held_entries_in_order_and_sends_by_the_deadline(self):
        session = self.session
        now = time.time_ns()
        session.connection.closed["unverified"] = 0.0
        first, second = self.pending(now), self.pending(now)
        live_connection.hold(session, first)
        live_connection.hold(session, second)
        with mock.patch.object(live_observation, "start_observation") as start:
            live_connection.open_entries(session)
        start.assert_called_once_with(session, "entry")  # one at a time, the head first
        live_connection.require_send_time(first)
        with mock.patch("engine.live_connection.time.time_ns", return_value=first.deadline_ns + 1):
            with self.assertRaisesRegex(LiveRefusal, "LIVE_CONNECTION_UNVERIFIED.*entry_hold_expired"):
                live_connection.require_send_time(first)
        # Every GTD entry, held or not, leaves with more than Binance's 600 s and one for the way before it expires: one at rule 5's minimum
        # lead (605 s from its submit) is sent after a one-second account check (#4212).
        with self.assertRaisesRegex(LiveRefusal, "LIVE_ORDER_UNSUPPORTED"):
            live_connection.require_send_time(self.pending(now - 59 * 10**9, gtd_seconds=660))  # Binance would get it too late
        live_connection.require_send_time(self.pending(now - 58 * 10**9, gtd_seconds=660))
        live_connection.require_send_time(self.pending(now - 10**9, gtd_seconds=605))
        held = self.pending(now - 10**9, gtd_seconds=605)
        held.deadline_ns = live_connection.deadline(held.order)
        live_connection.require_send_time(held)

    def test_reconnect_starts_a_check_and_a_long_outage_is_noticed(self):
        self.session.account_reader = mock.Mock()
        self.socket(SocketState.DISCONNECTED, "market")
        self.socket(SocketState.DISCONNECTED, "user")
        self.socket(SocketState.CONNECTED, "market")
        self.assertEqual(set(self.session.connection.closed), {"disconnected"})  # one socket is still down
        observer = SimpleNamespace(cache=Cache())
        since = self.session.connection.disconnected["BINANCE user"]
        live_connection.tick(self.session, observer, since + 61)
        live_connection.tick(self.session, observer, since + 62)
        self.assertEqual([row["socket"] for row in self.events() if row["event"] == "connection_lost"],
                         ["BINANCE user"])  # once, for the socket still down after a minute
        self.assertIsNone(self.session.connection.observation)  # no comparison while a socket is down
        self.session.connection.phantom_ns = 1  # a flat read from before the outage counts no more (#6679)
        # A whole number: the check is due exactly COMPARE_RETRY_SECONDS later, and adding and subtracting 10 from an
        # arbitrary float (the host's uptime) can land below 10.
        with mock.patch.object(live_connection.time, "monotonic", return_value=1000.0):
            self.socket(SocketState.CONNECTED, "user")
        self.assertEqual(set(self.session.connection.closed), {"unverified"})
        self.assertFalse(self.session.connection.bar_since_reconnect)
        self.assertIsNone(self.session.connection.phantom_ns)
        held = self.session.connection.closed["unverified"]
        self.assertEqual(held, 1000.0)
        with mock.patch.object(live_observation, "observe_account") as observe:
            self.session.connection.last_compare = held
            live_connection.tick(self.session, observer, held + 5)
            observe.assert_not_called()
            live_connection.tick(self.session, observer, held + 10)
            observe.assert_called_once()
        self.session.connection.observation = None
        live_connection.tick(self.session, observer, held + 601)
        self.assertEqual([row["event"] for row in self.events()].count("entries_held"), 1)
        # The same socket's next long outage is a notice again (#4924).
        with mock.patch.object(live_connection.time, "monotonic", return_value=2000.0):
            self.socket(SocketState.DISCONNECTED, "user")
        self.session.connection.observation = None
        live_connection.tick(self.session, observer, 2061.0)
        self.assertEqual([row["socket"] for row in self.events() if row["event"] == "connection_lost"],
                         ["BINANCE user", "BINANCE user"])

    def test_after_a_reconnect_a_bar_or_every_trading_contracts_mark_price_is_waited_for(self):
        state, self.session.manifest["symbols"] = self.session.connection, [SYMBOL, "ETHUSDT", "SOLUSDT"]
        observer, observe = SimpleNamespace(cache=Cache()), mock.patch.object(live_observation, "observe_account")
        with mock.patch.object(live_connection.time, "monotonic", return_value=1000.0):
            self.socket(SocketState.DISCONNECTED)
            self.socket(SocketState.CONNECTED)
        marks, state.last_compare = self.session.marks, 0.0
        for marked, trading, expected in (
                ({}, None, False),
                ({SYMBOL: 1003.0, "ETHUSDT": 1003.0}, None, False),
                ({SYMBOL: 1003.0, "ETHUSDT": 1003.0, "SOLUSDT": 999.0}, None, False),
                ({SYMBOL: 1003.0, "ETHUSDT": 1003.0, "SOLUSDT": 1001.5}, None, False),  # perhaps queued before the drop
                ({SYMBOL: 1003.0, "ETHUSDT": 1003.0, "SOLUSDT": 1003.0}, None, True),
                ({SYMBOL: 1003.0, "ETHUSDT": 1003.0}, {SYMBOL, "ETHUSDT"}, True),
                ({}, set(), False)):  # no contract trades: nothing shows that data comes
            with self.subTest(marked=marked, trading=trading), observe as read:
                marks.clear()
                marks.update({symbol: (at, None) for symbol, at in marked.items()})
                state.trading, state.last_compare, state.observation = None if trading is None else frozenset(trading), 0.0, None
                self.assertEqual(live_connection.fed(self.session), expected)
                live_connection.tick(self.session, observer, 1004.0)
                self.assertEqual(read.called, expected)  # without them the first check waits
                state.last_compare, state.observation = 0.0, None
                live_connection.tick(self.session, observer, 1006.0)
                self.assertTrue(read.called)  # but not for long
        marks.clear()
        state.trading, state.bar_since_reconnect = None, True
        self.assertTrue(live_connection.fed(self.session))

    def test_a_kline_due_since_a_drop_over_its_close_keeps_entries_closed_though_prices_come(self):
        close = 30_000_000 * 60 * 10**9
        source = SimpleNamespace(_runner_klines={"bars": {str(BAR), str(HOUR)}, "flows": set()})
        with mock.patch.object(live_connection.time, "monotonic", return_value=1000.0):
            self.socket(SocketState.DISCONNECTED)
            self.socket(SocketState.CONNECTED)
        self.session.sources = {SYMBOL: source}
        self.session.marks[SYMBOL] = (1003.0, None)
        for minute, hour, at, expected in (
                (close, close, 35, True), (close - 60 * 10**9, close, 35, False), (close, close - 3600 * 10**9, 35, False),
                (close, close, 61, False)):
            source._runner_closes = {"came": {str(BAR): minute, str(HOUR): hour}}
            with self.subTest(minute=minute, hour=hour, at=at), \
                    mock.patch.object(live_connection.time, "time_ns", return_value=close + at * 10**9):
                self.assertEqual(live_connection.fed(self.session), expected)
                self.assertTrue(boundary.current(source, close + at * 10**9, lambda _: False))  # it sends none of a contract that does not trade

    def test_a_read_begun_before_the_reconnect_is_not_the_first_of_the_two(self):
        with mock.patch.object(live_connection.time, "monotonic", return_value=1000.0):
            self.socket(SocketState.DISCONNECTED)
            self.socket(SocketState.CONNECTED)
        self.session.connection.bar_since_reconnect = True
        with mock.patch.object(live_connection, "compare", return_value={}):
            for begun, agreed in ((999, None), (1001, 1001 * 10**9)):
                live_connection.judge(self.session, Cache(), dict(self.snapshot, monotonic_ns=begun * 10**9))
                self.assertEqual(self.session.connection.agreed, agreed)

    def test_a_contract_not_trading_is_read_every_minute_and_reopens_after_two_agreeing_reads(self):
        def read(status, observed_ns):
            snapshot = json.loads(json.dumps(self.snapshot))
            snapshot["symbols"][SYMBOL]["instrument"]["status"] = status
            return dict(snapshot, observed_ns=observed_ns, monotonic_ns=observed_ns)
        state = self.session.connection
        with mock.patch.object(live_connection, "compare", return_value={}):
            for snapshot in (read("not a status", 0), dict(self.snapshot, symbols={}), read("SETTLING", 1),
                             read("SETTLING", 2)):
                live_connection.judge(self.session, Cache(), snapshot)
            self.assertEqual((set(state.closed), set(state.halted)), (set(), {SYMBOL}))
            self.assertFalse(live_connection.entries_open(self.session, SYMBOL))
            self.assertTrue(live_connection.entries_open(self.session, "ETHUSDT"))  # that contract alone
            self.assertEqual([(row["symbol"], row["status"]) for row in self.events() if row["event"] == "entries_closed"],
                             [(SYMBOL, "SETTLING")])
            state.last_compare = 0
            with mock.patch.object(live_observation, "observe_account") as observe:
                live_connection.tick(self.session, SimpleNamespace(cache=Cache()), 59)
                observe.assert_not_called()
                live_connection.tick(self.session, SimpleNamespace(cache=Cache()), 60)
                observe.assert_called_once()
            state.observation = None
            live_connection.judge(self.session, Cache(), read("TRADING", 10 * 10**9))
            self.assertEqual(set(state.closed), {"unverified"})  # the check that follows a reconnect
            live_connection.judge(self.session, Cache(), read("TRADING", 41 * 10**9))
        self.assertTrue(live_connection.entries_open(self.session))
        self.assertEqual([row["event"] for row in self.events() if row["event"].startswith("entries_")],
                         ["entries_closed", "entries_checking", "entries_opened"])

    def test_a_periodic_disagreement_closes_entries_only_when_it_repeats(self):
        self.session.connection.last_compare = 0
        with mock.patch.object(live_connection, "compare", return_value={"in_flight": {SYMBOL: ["O-1"]}}):
            live_connection.judge(self.session, Cache(), dict(self.snapshot))
            self.assertTrue(live_connection.entries_open(self.session))
            self.assertTrue(self.session.connection.suspect)
            live_connection.judge(self.session, Cache(), dict(self.snapshot))
        self.assertEqual(set(self.session.connection.closed), {"unverified"})
        with mock.patch.object(live_observation, "observe_account") as observe:
            live_connection.tick(self.session, SimpleNamespace(cache=Cache()), 9)
            observe.assert_not_called()
            live_connection.tick(self.session, SimpleNamespace(cache=Cache()), 10)
            observe.assert_called_once()

    def test_momentary_disagreements_on_different_contracts_do_not_add_up(self):
        """#6538: BTC's stop ended during one read and ETH's was placed during the next; entries closed and the run ended."""
        btc, eth = {"stale_orders": {SYMBOL: [["14"]]}}, {"native_only": {"ETHUSDT": ["19"]}}
        flying, held = {"in_flight": {SYMBOL: ["O-1"]}}, {"positions": [{"symbol": SYMBOL}]}
        late, clock = {"observation": ["LIVE_OBSERVATION_STALE"]}, {"clock": ["LIVE_CLOCK"]}
        for name, reads, closing in (("different contracts", [btc, eth], None),
                                     ("an agreement between", [btc, eth, {}, btc, eth], None),
                                     ("a fault after an agreement", [btc, eth, {}, flying, held], 5),
                                     ("a third in a row", [btc, eth, {"native_only": {"SOLUSDT": ["20"]}}], 3),
                                     ("one contract, two kinds", [flying, held], 2),
                                     ("one contract of several", [btc | eth, held], 2),
                                     ("the read itself, then a contract", [late, eth], 2),
                                     ("a contract, then the clock too", [btc, eth | clock], 2)):
            with self.subTest(name):
                self.session.connection = live_connection.Connection()
                closed = None
                for number, found in enumerate(reads, 1):
                    paired = len(self.session.connection.disputes) > 1
                    with mock.patch.object(live_connection, "compare", return_value=dict(found)):
                        live_connection.judge(self.session, Cache(), dict(self.snapshot))
                    self.assertEqual(self.session.connection.suspect, bool(found) or paired)  # read again soon
                    if closed is None and not live_connection.entries_open(self.session):
                        closed = number
                self.assertEqual(closed, closing)
        self.session.connection = live_connection.Connection()
        for found, soon in ((btc, True), (eth, True), ({}, True), ({}, False)):  # one more agreement ends the watch
            with mock.patch.object(live_connection, "compare", return_value=dict(found)):
                live_connection.judge(self.session, Cache(), dict(self.snapshot))
            self.assertEqual(self.session.connection.suspect, soon)

    def test_a_held_start_reads_the_account_every_30_seconds_and_ends_once_it_is_flat(self):
        self.session.mode = "held"
        flat = [LiveRefusal("LIVE_ACCOUNT_NOT_FLAT", "open"), None]
        with mock.patch.object(live_observation, "observe_account", return_value=object()) as observe, \
                mock.patch.object(live_observation, "observed_account", return_value=dict(self.snapshot)), \
                mock.patch.object(live_held, "require_flat", side_effect=flat):
            for now in (0, 1, 10, 30, 31):
                live_held.held_tick(self.session, Cache(), now)
        self.assertEqual(observe.call_count, 2)  # at 0 and at 30; each read is judged on the next tick
        self.assertTrue(self.session.held_flat)
        self.assertTrue(self.session.stopping)
        self.assertEqual([row["reason"] for row in self.events() if row["event"] == "stopping"], ["held_flat"])
        flat_event = next(row for row in self.events() if row["event"] == "venue_flat_while_held")
        self.assertTrue((self.session.output / flat_event["observation"]).exists())

    def test_an_awaited_settlement_is_read_soon_whatever_else_sets_the_pace(self):
        """#6558: the engine cannot book one its position check meets before the claim."""
        self.session.settlement.awaited = {SYMBOL}
        state, observer = self.session.connection, SimpleNamespace(cache=Cache())
        state.closed, state.agreed = {"unverified": 0.0}, 1  # a check between its two reads, 31 seconds apart
        for tick in (live_connection.tick, lambda session, observer, now: live_held.held_tick(session, observer.cache, now)):
            for young, seconds in ((False, 10.0), (True, 2.0)):  # one too new to count is read again soon
                state.last_compare, self.session.settlement.young = 0.0, young
                with self.subTest(tick=tick, young=young), mock.patch.object(live_settlement, "follow"), \
                        mock.patch.object(live_observation, "observe_account", return_value=None) as observe:
                    for now in (seconds - 1, seconds):
                        tick(self.session, observer, now)
                        self.assertEqual(observe.call_count, now == seconds)

    def test_a_settlement_too_new_to_count_is_no_disagreement(self):
        cache, compared = Cache([self.phantom_position()]), []
        with mock.patch.object(live_settlement, "prove"), mock.patch.object(live_comparison, "require_clock"), \
                mock.patch.object(live_connection, "compare", side_effect=lambda *_: compared.append(1) or {}):
            for young, count in ((True, 0), (False, 1)):
                self.session.settlement.young = young
                live_connection.judge(self.session, cache, dict(self.snapshot))
                self.assertEqual(len(compared), count)

    def test_a_held_start_flat_at_binance_asks_for_the_orders_of_a_position_its_cache_still_holds_once(self):
        """#4025: a stop's fill no process heard reaches the cache by the order's query; a close that was not the
        run's ends the hold on the next read all the same."""
        self.session.mode = "held"
        stop, done = order(7), order(6, closed=True)
        cache = Cache(positions=[object()], orders=[stop, done])
        with mock.patch.object(live_observation, "observe_account", return_value=object()), \
                mock.patch.object(live_observation, "observed_account", return_value=self.held(positions=())), \
                mock.patch.object(live_held.Strategy, "query_order") as query:
            for now in (0, 1, 30):
                live_held.held_tick(self.session, cache, now)
            self.assertEqual([found.args[1] for found in query.call_args_list], [stop])
            self.assertFalse(self.session.held_flat)
            live_held.held_tick(self.session, cache, 31)
        self.assertEqual(query.call_count, 1)
        self.assertTrue(self.session.held_flat)

    def test_a_held_start_asks_for_the_orders_again_after_a_failed_read(self):
        """#6679: their query may have failed too; reads that keep failing now and then do not keep the hold."""
        flat, failed = self.held(positions=()), LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "HTTP 503")
        last = live_connection.PHANTOM_READS
        for reads, queries in (([flat, failed, flat, flat], 2), ([flat, failed] * (last - 1) + [flat], last - 1)):
            self.session.mode, self.session.connection = "held", live_connection.Connection()
            self.session.held_flat = self.session.stopping = False
            with mock.patch.object(live_observation, "observe_account", return_value=object()), \
                    mock.patch.object(live_observation, "observed_account", side_effect=reads), \
                    mock.patch.object(live_held.Strategy, "query_order") as query:
                for number in range(len(reads)):
                    self.assertFalse(self.session.held_flat)
                    for now in (number * 30, number * 30 + 1):
                        live_held.held_tick(self.session, Cache(positions=[object()], orders=[order(7)]), now)
            self.assertEqual((query.call_count, self.session.held_flat), (queries, True))

    def test_a_held_start_flat_at_binance_asks_for_an_inherited_submitted_entry_before_it_ends(self):
        """#5248: an entry Binance filled while no process heard it is settled before the hold ends."""
        self.session.mode = "held"
        entry = order(7)
        self.session.submitted = {str(entry.client_order_id): [0.0, 0.0]}
        cache = Cache(positions=[], orders=[entry])
        with mock.patch.object(live_observation, "observe_account", return_value=object()), \
                mock.patch.object(live_observation, "observed_account", return_value=self.held(positions=())), \
                mock.patch.object(live_held.Strategy, "query_order") as query:
            for now in (0, 1):
                live_held.held_tick(self.session, cache, now)
            self.assertEqual([found.args[1] for found in query.call_args_list], [entry])
            self.assertFalse(self.session.held_flat)
            for now in (30, 31):  # not ended by a second flat read while its outcome is unknown (#6605)
                live_held.held_tick(self.session, cache, now)
            self.assertFalse(self.session.held_flat)
            self.session.submitted = {}
            for now in (60, 61):
                live_held.held_tick(self.session, cache, now)
        self.assertTrue(self.session.held_flat)

    def held(self, positions=(("LONG", "0.002"),), orders=(), algos=()):
        """An account read of a held run: Binance's Hedge rows for SYMBOL."""
        return dict(self.snapshot, orders=[{"symbol": SYMBOL, **row} for row in orders],
                    algo_orders=[{"symbol": SYMBOL, **row} for row in algos],
                    positions=[{"symbol": SYMBOL, "positionSide": side, "positionAmt": amount}
                               for side, amount in positions])

    def test_a_held_read_compares_each_side_with_the_stops_that_close_it(self):
        """20261114-24: a position is covered by the stops at Binance that close its side, of at least its size."""
        stop = {"algoId": 7, "type": "STOP_MARKET", "side": "SELL", "positionSide": "LONG", "quantity": "0.002"}
        covered = {"holding": 1, "positions": [], "entries": []}
        self.assertEqual(live_held.held_cover(self.held(algos=[stop])), covered)
        # Binance's own documents name a conditional order's type `orderType`; rc7's fixture of the same rows, `type`.
        renamed = {key if key != "type" else "orderType": value for key, value in stop.items()}
        self.assertEqual(live_held.held_cover(self.held(algos=[renamed])), covered)
        # A regular stop-limit counts by what is left of it, and one that closes the whole position by the position.
        limit = {"orderId": 8, "type": "STOP", "side": "SELL", "positionSide": "LONG", "origQty": "0.003",
                 "executedQty": "0.001"}
        self.assertEqual(live_held.held_cover(self.held(orders=[limit])), covered)
        whole = dict(stop, quantity="0", closePosition=True)
        self.assertEqual(live_held.held_cover(self.held(algos=[whole])), covered)

        def short(**changed):
            return live_held.held_cover(self.held(algos=[dict(stop, **changed)]))["positions"]

        bare = [{"symbol": SYMBOL, "side": "LONG", "position": "0.002", "stops": "0"}]
        self.assertEqual(live_held.held_cover(self.held())["positions"], bare)  # no order at all
        self.assertEqual(short(quantity="0.001"), [dict(bare[0], stops="0.001")])  # less than the position
        self.assertEqual(short(type="TAKE_PROFIT_MARKET"), bare)  # a take-profit protects nothing
        self.assertEqual(short(positionSide="SHORT", side="BUY"), bare)  # the other side's stop
        # Each side by itself: the SHORT's stop buys.
        both = self.held(positions=(("LONG", "0.002"), ("SHORT", "-0.004")), algos=[
            stop, {"algoId": 9, "type": "STOP_MARKET", "side": "BUY", "positionSide": "SHORT", "quantity": "0.003"}])
        self.assertEqual(live_held.held_cover(both), {"holding": 2, "entries": [], "positions": [
            {"symbol": SYMBOL, "side": "SHORT", "position": "0.004", "stops": "0.003"}]})
        # An order that opens or adds is an entry no stop stands behind; only orders left is no position to cover.
        entry = {"orderId": 5, "type": "LIMIT", "side": "BUY", "positionSide": "LONG", "origQty": "0.001",
                 "executedQty": "0"}
        self.assertEqual(live_held.held_cover(self.held(orders=[entry], algos=[stop])),
                         {"holding": 1, "positions": [], "entries": [{"symbol": SYMBOL, "side": "LONG"}]})
        self.assertEqual(live_held.held_cover(self.held(positions=(), algos=[stop])),
                         {"holding": 0, "positions": [], "entries": []})
        caught = refused(live_held.held_cover, self.held(algos=[{"algoId": 7}]), error=LiveRefusal)
        self.assertEqual(caught.code, "LIVE_ACCOUNT_RESPONSE")

    def test_a_held_start_journals_its_verdict_once_per_change(self):
        self.session.mode = "held"
        stop = {"algoId": 7, "type": "STOP_MARKET", "side": "SELL", "positionSide": "LONG", "quantity": "0.002"}
        entry = {"orderId": 5, "type": "LIMIT", "side": "BUY", "positionSide": "LONG", "origQty": "0.001"}

        def verdicts():
            return [(row["event"], row.get("positions"), row.get("entries"), row.get("entries_kept"),
                     row.get("unreadable")) for row in self.events() if row["event"].startswith("held_")]

        bare = [{"symbol": SYMBOL, "side": "LONG", "position": "0.002", "stops": "0"}]
        live_held.held_verdict(self.session, self.held(), "preflight-1.json")
        live_held.held_verdict(self.session, self.held())  # the same verdict again: nothing new
        self.assertEqual(verdicts(), [("held_uncovered", bare, [], False, False)])
        self.assertEqual(self.events()[-1]["observation"], "preflight-1.json")
        live_held.held_verdict(self.session, self.held(algos=[stop]))
        self.assertEqual(verdicts()[-1], ("held_covered", None, None, None, None))
        self.assertEqual(self.events()[-1]["holding"], 1)
        self.assertTrue((self.session.output / self.events()[-1]["observation"]).exists())  # the read is kept
        # An inherited entry is reported; a read begun after its cancel was asked for that still shows it says so.
        working = self.held(orders=[entry], algos=[stop])
        live_held.held_verdict(self.session, working)
        self.assertEqual(verdicts()[-1], ("held_uncovered", [], [{"symbol": SYMBOL, "side": "LONG"}], False, False))
        live_held.held_withdraw(self.session, Cache(), 0.0)
        live_held.held_verdict(self.session, working)  # begun before the cancels were asked for: nothing new
        self.assertEqual(len(verdicts()), 3)
        live_held.held_verdict(self.session, {**working, "monotonic_ns": time.monotonic_ns()})
        self.assertEqual(verdicts()[-1], ("held_uncovered", [], [{"symbol": SYMBOL, "side": "LONG"}], True, False))
        # An answer whose rows cannot be judged shows no stop either.
        live_held.held_verdict(self.session, self.held(algos=[{"algoId": 7}]))
        self.assertEqual(verdicts()[-1], ("held_uncovered", [], [], False, True))
        self.assertEqual(len(verdicts()), 5)

    def test_an_order_proven_absent_is_no_difference_until_binance_lists_it_or_a_position_differs(self):
        """#6771: then Binance is asked for it natively, which books what was not heard of it."""
        lost = SimpleNamespace(**vars(order(None, OrderStatus.SUBMITTED, self.strategy)) | {"client_order_id": "6ba7b810-9dad-41d1-80b4-00c04fd430c8"})
        cache, absent = Cache([], [lost]), {lost.client_order_id}
        snapshot = dict(self.snapshot, orders=[], algo_orders=[], positions=[])
        listed = dict(snapshot, orders=[{"symbol": SYMBOL, "orderId": 5, "clientOrderId": ENCODED}])
        self.assertIn("in_flight", live_comparison.compare(snapshot, cache, self.session.manifest))
        self.assertEqual(live_comparison.compare(snapshot, cache, self.session.manifest, absent), {})
        found = live_comparison.compare(listed, cache, self.session.manifest, absent)
        self.assertEqual((set(found), found["in_flight"]), ({"in_flight"}, {SYMBOL: [lost.client_order_id]}))
        cache = SimpleNamespace(orders_inflight=lambda instrument_id=None: [lost])
        for found, asked in (({}, 0), ({"foreign": "x"}, 0), ({"in_flight": {SYMBOL: ["x"]}}, 1), ({"positions": [{"symbol": SYMBOL}]}, 1)):
            for orders in (set(), absent):
                with self.subTest(found=found, absent=orders), mock.patch.object(live_connection.Strategy, "query_order") as query:
                    self.session.absent.orders = orders
                    live_connection.appeared(self.session, cache, found)
                    self.assertEqual(query.call_count, asked * bool(orders))

    def test_a_held_start_withdraws_the_entries_it_inherited_and_keeps_the_stops(self):
        self.session.mode = "held"
        keeper = mock.Mock()
        self.session.keepers = {SYMBOL: keeper}
        entry = SimpleNamespace(client_order_id="O-entry", strategy_id=self.strategy, is_closed=False,
                                is_reduce_only=False, status=OrderStatus.ACCEPTED)
        stop = SimpleNamespace(client_order_id="O-stop", strategy_id=self.strategy, is_closed=False,
                               is_reduce_only=True, status=OrderStatus.ACCEPTED)
        cache = Cache(orders=[entry, stop])
        self.assertIsNone(self.session.connection.withdrawn_ns)
        for now in (100.0, 101.0, 104.0):  # asked once; again only after the usual interval
            live_held.held_withdraw(self.session, cache, now)
        keeper.cancel_order.assert_called_once_with("O-entry")
        self.assertIsNotNone(self.session.connection.withdrawn_ns)
        live_held.held_withdraw(self.session, cache, 106.0)
        self.assertEqual(keeper.cancel_order.call_count, 2)
        asked = [(row["reason"], row["client_order_id"]) for row in self.events()
                 if row["event"] == "entry_cancel_requested"]
        self.assertEqual(asked, [("held", "O-entry")])
        # A request that raises is journalled once and asked again; the hold goes on.
        other = SimpleNamespace(**{**vars(entry), "client_order_id": "O-other"})
        keeper.cancel_order.side_effect = RuntimeError("no route")
        live_held.held_withdraw(self.session, Cache(orders=[other]), 200.0)
        live_held.held_withdraw(self.session, Cache(orders=[other]), 206.0)
        failed = [(row["reason"], row["client_order_id"], row["failure_type"]) for row in self.events()
                  if row["event"] == "entry_cancel_failed"]
        self.assertEqual(failed, [("held", "O-other", "RuntimeError")])
        self.assertFalse(self.session.stopping)

    def test_the_held_and_warm_up_timers_and_an_agreeing_comparison_build_no_closed_order(self):
        # Cache.orders builds each order the run ever sent; the open index answers these paths (#4780).
        self.session.mode = "held"
        self.session.keepers = {SYMBOL: mock.Mock()}
        stop = order("71", strategy=self.strategy)
        stop.is_reduce_only = True

        class Indexed(Cache):
            def orders(self, instrument_id=None, **_):
                raise AssertionError("every order the run sent was built")

            def __getattr__(self, name):
                return {"client_order_ids_open": lambda **_: [stop.client_order_id],
                        "client_order_ids_inflight": lambda **_: [], "client_order_ids_emulated": lambda **_: [],
                        "orders_total_count": lambda: 1000, "orders_closed_count": lambda: 999,
                        "order": lambda _: stop}[name]
        cache = Indexed()
        live_held.held_withdraw(self.session, cache, 100.0)
        self.session.keepers[SYMBOL].cancel_order.assert_not_called()
        self.session.mode = "run"
        self.session.connection.closed = {"bars_missing": 1}
        self.assertFalse(live_connection.rewarm_pending(self.session, cache))
        snapshot = dict(self.snapshot, positions=[], orders=[], algo_orders=[{"symbol": SYMBOL, "algoId": 71}])
        with mock.patch("engine.live_venue.time.time_ns", return_value=snapshot["observed_ns"]):
            self.assertEqual(live_comparison.compare(snapshot, cache, self.session.manifest), {})

    def test_a_held_read_that_is_not_flat_is_judged_and_a_failed_read_is_not(self):
        self.session.mode = "held"
        reads = [self.held(), LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "HTTP 503"), self.held()]
        with mock.patch.object(live_observation, "observe_account", return_value=object()), \
                mock.patch.object(live_observation, "observed_account", side_effect=reads):
            for now in (0, 1, 30, 31, 60, 61):
                live_held.held_tick(self.session, Cache(), now)
        self.assertEqual([row["event"] for row in self.events() if row["event"].startswith("held_")],
                         ["held_uncovered"])
        self.assertFalse(self.session.held_flat)

    def test_held_reads_that_fail_now_and_then_are_told_once_an_hour_also_without_the_account(self):
        self.session.mode = "held"
        empty = {**self.held(), "positions": {"code": -1000, "msg": "no account"}}  # HTTP 200
        for failed in (LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "HTTP 503"), empty):
            self.session.connection = live_connection.Connection()
            self.session.event("case", strict=False)
            reads = [failed, failed, failed, self.held()] * 60  # two hours
            with mock.patch.object(live_observation, "observe_account", return_value=object()), \
                    mock.patch.object(live_observation, "observed_account", side_effect=reads):
                for read in range(len(reads)):
                    live_held.held_tick(self.session, Cache(), 30 * read)
                    live_held.held_tick(self.session, Cache(), 30 * read + 1)
            rows = [row["unreadable"] for row in self.events() if row["event"] == "held_uncovered"]
            self.assertEqual(rows, [True, False] * 2 * sum(row["event"] == "case" for row in self.events()))

    def test_an_outage_soon_after_a_told_one_is_told_once_it_lasts(self):
        self.session.mode = "held"
        reads = [LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "HTTP 503")] * 3
        reads += [self.held(), *reads * 10]
        with mock.patch.object(live_observation, "observe_account", return_value=object()), \
                mock.patch.object(live_observation, "observed_account", side_effect=reads):
            for read in range(len(reads)):
                live_held.held_tick(self.session, Cache(), 30 * read)
                live_held.held_tick(self.session, Cache(), 30 * read + 1)
        self.assertEqual([row["unreadable"] for row in self.events() if row["event"] == "held_uncovered"], [True, False, True])

    def test_comparisons_that_cannot_be_read_for_ten_minutes_are_told_once_and_their_end(self):
        failed, state = LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "HTTP 503"), self.session.connection
        for now in range(0, 1501, 300):
            state.observation = object()
            with mock.patch.object(live_observation, "observed_account", side_effect=failed):
                live_connection.tick(self.session, SimpleNamespace(cache=Cache()), now)
        self.assertIsNone(live_observation.unread(self.session, None))
        live_observation.unread(self.session, None)
        self.assertEqual([(row["event"], row.get("seconds")) for row in self.events() if row["event"].startswith("account_")],
                         [("account_unread", 600), ("account_read", None)])

    def test_held_reads_that_keep_failing_are_told_once_and_what_the_next_good_one_shows_once_more(self):
        """#6912: two hours of failed reads left no row, no notice."""
        self.session.mode = "held"
        failed = LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "HTTP 503")
        reads = [self.held(), failed, failed, self.held(), *[failed] * 9, self.held(), self.held()]
        with mock.patch.object(live_observation, "observe_account", return_value=object()), \
                mock.patch.object(live_observation, "observed_account", side_effect=reads):
            for read in range(len(reads)):
                live_held.held_tick(self.session, Cache(), 30 * read)
                live_held.held_tick(self.session, Cache(), 30 * read + 1)
        rows = [row for row in self.events() if row["event"].startswith("held_")]
        self.assertEqual([(row["event"], row["unreadable"], row.get("code")) for row in rows],
                         [("held_uncovered", False, None), ("held_uncovered", True, "LIVE_ACCOUNT_UNAVAILABLE"),
                          ("held_uncovered", False, None)])
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_an_answer_of_the_wrong_shape_is_a_read_to_take_again_for_the_comparison_and_the_hold(self):
        """20261114-29: HTTP 200 without the field read raised KeyError past both, into the Observer's own failure
        path, which stops the node and closes nothing."""
        state = self.session.connection
        for wrong in ({"server_time": ERROR_ANSWER}, {"exchange_info": ERROR_ANSWER}):
            with self.subTest(wrong=sorted(wrong)):
                self.session.account_reader = answering_200(**wrong)
                state.last_compare = 0
                live_connection.tick(self.session, SimpleNamespace(cache=Cache()), 1000)
                state.observation.result.exception(timeout=2)
                live_connection.tick(self.session, SimpleNamespace(cache=Cache()), 1001)
                self.assertEqual((self.events()[-1]["event"], self.events()[-1]["found"]),
                                 ("comparison", {"observation": ["LIVE_ACCOUNT_RESPONSE"]}))
                self.assertIsNone(state.observation)
        self.session.mode, state.last_compare = "held", None
        live_held.held_tick(self.session, Cache(), 0)  # no clock: the signed requests' own reading of the time
        state.observation.result.exception(timeout=2)
        live_held.held_tick(self.session, Cache(), 1)
        self.assertIsNone(state.observation)
        self.assertFalse(self.session.stopping or self.session.failed)

    def phantom_position(self):
        return SimpleNamespace(strategy_id=self.strategy, side=PositionSide.LONG, id="P-1", is_open=True,
                               quantity=SimpleNamespace(as_decimal=lambda: Decimal("0.002")))

    def test_binances_positions_are_compared_with_the_instances_own_in_the_cache(self):
        """20261114-25: the difference an entry's read and the periodic comparison both judge."""
        held = [{"symbol": SYMBOL, "positionSide": "LONG", "positionAmt": "0.002"},
                {"symbol": SYMBOL, "positionSide": "SHORT", "positionAmt": "0"},
                {"symbol": "ETHUSDT", "positionSide": "LONG", "positionAmt": "1"}]  # outside the run: not judged here
        manifest, cache = self.session.manifest, Cache([self.phantom_position()])
        self.assertEqual(live_comparison.position_differences(dict(self.snapshot, positions=held), cache, manifest), [])
        gone = live_comparison.position_differences(dict(self.snapshot, positions=[]), cache, manifest)
        self.assertEqual(gone, [{"symbol": SYMBOL, "venue": {"LONG": "0", "SHORT": "0"},
                                 "native": {"LONG": "0.002", "SHORT": "0"}}])
        other = SimpleNamespace(**{**vars(self.phantom_position()), "strategy_id": "EXTERNAL"})
        self.assertEqual(live_comparison.position_differences(dict(self.snapshot, positions=[]), Cache([other]),
                                                              manifest), [])  # not the instance's own: `foreign`
        with self.assertRaises(KeyError):
            live_comparison.position_differences(dict(self.snapshot, positions=[{"symbol": SYMBOL}]), cache, manifest)

    def test_a_phantom_is_a_cache_position_while_binance_holds_nothing_at_all(self):
        cache = Cache([self.phantom_position()])
        self.assertTrue(live_connection.phantom(self.session, cache, dict(self.snapshot)))
        self.assertFalse(live_connection.phantom(self.session, Cache(), dict(self.snapshot)))
        left = dict(self.snapshot, algo_orders=[{"symbol": SYMBOL, "algoId": 7}])  # a stop left behind: not flat
        self.assertFalse(live_connection.phantom(self.session, cache, left))
        elsewhere = dict(self.snapshot, positions=[{"symbol": "ETHUSDT", "positionSide": "LONG", "positionAmt": "1"}])
        self.assertFalse(live_connection.phantom(self.session, cache, elsewhere))

    def test_two_comparisons_a_position_check_apart_end_a_run_on_a_phantom_and_one_does_not(self):
        cache = Cache([self.phantom_position()])
        self.session.connection.last_compare = 0

        def read(seconds):
            return dict(self.snapshot, monotonic_ns=self.snapshot["monotonic_ns"] + seconds * 10**9)

        with mock.patch("engine.live_venue.time.time_ns", side_effect=lambda: self.snapshot["observed_ns"]), \
                mock.patch.object(live_comparison, "require_clock"):
            live_connection.judge(self.session, cache, read(0))
            self.assertFalse(self.session.venue_flat)
            live_connection.judge(self.session, cache, read(10))  # too soon: a fill in flight could still explain it
            self.assertFalse(self.session.venue_flat or self.session.stopping)
            live_connection.judge(self.session, Cache(), read(20))  # the cache caught up: nothing was wrong
            self.assertIsNone(self.session.connection.phantom_ns)
            live_connection.judge(self.session, cache, read(30))
            live_connection.judge(self.session, cache, read(61))
        self.assertTrue(self.session.venue_flat and self.session.stopping and not self.session.failed)
        ended = [row for row in self.events() if row["event"] in ("venue_flat", "stopping")]
        self.assertEqual([(row["event"], row.get("reason")) for row in ended],
                         [("venue_flat", None), ("stopping", "venue_flat")])
        self.assertTrue((self.session.output / ended[0]["observation"]).name.startswith("final-account-"))

    def test_a_failed_comparison_starts_the_time_between_a_phantoms_two_reads_again(self):
        """#6679: native reconciliation's reads failed with it, so it had no cycle. Reads that keep failing now and then do
        not keep a run that is flat going."""
        cache, state = Cache([self.phantom_position()]), self.session.connection
        observer = SimpleNamespace(cache=cache)

        def compared(seconds, failed=False):
            state.observation, state.last_compare = object(), 0
            answer = LiveRefusal("LIVE_ACCOUNT_UNAVAILABLE", "HTTP 503") if failed else \
                dict(self.snapshot, monotonic_ns=self.snapshot["monotonic_ns"] + seconds * 10**9)
            with mock.patch.object(live_observation, "observed_account", side_effect=[answer]), \
                    mock.patch.object(live_comparison, "require_clock"):
                live_connection.tick(self.session, observer, seconds)
            return self.session.venue_flat

        self.assertEqual([compared(0), compared(20, failed=True), compared(40), compared(60), compared(71)],
                         [False, False, False, False, True])
        self.session.venue_flat, self.session.stopping = False, False
        self.session.connection = state = live_connection.Connection()
        ended = []
        for number in range(live_connection.PHANTOM_READS):
            ended.append(compared(number * 20))
            compared(number * 20 + 10, failed=True) if not ended[-1] else None
        self.assertEqual(ended, [False] * (live_connection.PHANTOM_READS - 1) + [True])

    def test_a_resumed_run_counts_its_duration_from_its_first_arming(self):
        import time
        self.session.started = time.monotonic()  # this start began just now
        self.session.armed_ns = time.time_ns() - 3599 * 10**9
        self.assertFalse(self.session.observe_stop_intent())
        self.session.armed_ns -= 2 * 10**9
        self.assertTrue(self.session.observe_stop_intent())
        self.assertEqual([row["reason"] for row in self.events() if row["event"] == "stopping"], ["duration"])
        self.session.manifest["config"]["duration_seconds"] = None  # until stopped
        fresh = live.Session(self.session.manifest, self.session.output, "run", account_verified=True)
        fresh.armed_ns = 0
        self.assertFalse(fresh.observe_stop_intent())

    def gap(self):
        self.session.cancel_entries = mock.Mock()
        minute = 60_000_000_000
        for ts in (minute, 2 * minute):
            live_bars.bar(self.session, SimpleNamespace(bar_type=BAR, ts_event=ts), SYMBOL)
        self.assertTrue(live_connection.entries_open(self.session))
        live_bars.bar(self.session, SimpleNamespace(bar_type=BAR, ts_event=4 * minute), SYMBOL)

    def first(self, seconds: int, *minutes: str) -> set[str]:
        """Why entries on BTC are closed `seconds` after T, with the first minute of `minutes` in the cache."""
        found = {f"{symbol}-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL": SimpleNamespace(ts_event=119_999_000_000) for symbol in minutes}
        live_bars.first_data(self.session, SimpleNamespace(bar=lambda kind: found.get(str(kind))), (60 + seconds) * 10**9)
        return live_connection.reasons(self.session, SYMBOL)

    def awaits(self, *symbols: str) -> None:
        self.session.cancel_entries = mock.Mock()
        self.session.connection.awaited, self.session.connection.awaiting = dict.fromkeys(symbols, 0), True

    def test_entries_wait_for_each_contracts_first_mark_price_and_minute(self):
        self.awaits(SYMBOL, "ETHUSDT")
        self.assertEqual(self.first(1, SYMBOL, "ETHUSDT"), {"first_data"})  # no source has warmed up
        self.session.begun = 60 * 10**9, 75 * 10**9
        self.session.marks = {SYMBOL: (1.0, None)}
        self.assertEqual(self.first(61, SYMBOL, "ETHUSDT"), {"first_data"})
        self.session.marks["ETHUSDT"] = (1.0, None)
        self.assertEqual(self.first(62, SYMBOL), {"first_data"})
        self.assertTrue(live_connection.holdable(self.session))
        self.assertEqual(self.first(63, SYMBOL, "ETHUSDT"), set())
        self.assertEqual(self.first(10_000), set())  # asked once a start
        self.session.cancel_entries.assert_not_called()

    def test_an_entry_that_waited_for_first_data_has_no_deadline_and_outlives_the_next_bar_in_the_queue(self):
        # With one, the entries behind a slow account read were denied at the next bar, on every healthy start.
        self.awaits(SYMBOL)
        self.session.begun, self.session.marks = (60 * 10**9, 75 * 10**9), {SYMBOL: (1.0, None)}
        live_connection.hold(self.session, waits := self.pending(time.time_ns(), bar_type=BAR))
        self.assertEqual(self.first(61, SYMBOL), set())
        live_connection.held_bar(self.session, SimpleNamespace(bar_type=BAR))
        self.assertEqual((self.session.pending_entries, waits.deadline_ns), ([waits], None))
        self.socket(SocketState.DISCONNECTED)  # a drop sets one, as for any queued entry
        self.assertIsNotNone(waits.deadline_ns)

    def test_the_minute_that_closed_at_T_is_not_the_first(self):
        self.awaits(SYMBOL)
        self.session.begun, self.session.marks = (120 * 10**9, 120 * 10**9), {SYMBOL: (1.0, None)}
        self.assertEqual(self.first(61, SYMBOL), {"first_data"})

    def test_first_data_that_never_comes_is_a_missing_bar_and_names_the_contracts(self):
        self.awaits(SYMBOL, "ETHUSDT", "ADAUSDT")
        self.session.begun, self.session.marks = (60 * 10**9, 75 * 10**9), {SYMBOL: (1.0, None), "ADAUSDT": (1.0, None)}
        limit = 15 + live_bars.FIRST_DATA_NS // 10**9  # from the latest source's start
        self.assertEqual(self.first(limit - 1, SYMBOL, "ETHUSDT"), {"first_data"})
        self.assertEqual(self.first(limit, SYMBOL, "ETHUSDT"), {"bars_missing"})
        self.assertEqual([(row["reason"], row["bar_type"]) for row in self.events()],
                         [("bars_missing", "ADAUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL")])

    def test_a_minute_read_from_rest_is_not_first_data_and_the_next_has_the_limit_from_its_close(self):
        # One lost push must not end a good start (the next comes), nor the read hide a stream that is gone (#7040).
        kind, limit = "ETHUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL", live_bars.FIRST_DATA_NS // 10**9
        for pushed in (True, False):
            with self.subTest(pushed=pushed):
                self.setUp()
                self.awaits("ETHUSDT")
                self.session.begun, self.session.marks = (60 * 10**9, 75 * 10**9), {"ETHUSDT": (1.0, None)}
                self.session.refetch = live_refetch.Refetch(fetched={kind: 120 * 10**9})
                self.assertEqual(self.first(77, "ETHUSDT"), {"first_data"})
                self.assertEqual(self.first(60 + limit - 1, "ETHUSDT"), {"first_data"})
                if pushed:
                    self.session.refetch.fetched[kind] = 0
                self.assertEqual(self.first(60 + limit, "ETHUSDT"), set() if pushed else {"bars_missing"})

    def test_the_push_of_a_minute_already_read_from_rest_shows_its_stream(self):
        kind = f"{SYMBOL}-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"
        self.awaits(SYMBOL)
        self.session.begun, self.session.marks = (60 * 10**9, 75 * 10**9), {SYMBOL: (1.0, None)}
        self.session.refetch = live_refetch.Refetch(fetched={kind: 120 * 10**9})
        minute = SimpleNamespace(bar_type=BarType.from_str(kind), ts_event=119_999_000_000)
        self.assertFalse(live_bars.bar(self.session, minute, SYMBOL))  # as read
        self.assertEqual(self.first(76, SYMBOL), {"first_data"})
        self.assertTrue(live_bars.bar(self.session, minute, SYMBOL))  # pushed a second later
        self.assertEqual(self.first(77, SYMBOL), set())

    def test_a_contract_halted_after_its_minute_was_read_from_rest_has_the_limit_once_it_trades_again(self):
        kind, limit = "ETHUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL", live_bars.FIRST_DATA_NS // 10**9
        self.awaits("ETHUSDT")
        self.session.begun, self.session.marks = (60 * 10**9, 75 * 10**9), {"ETHUSDT": (1.0, None)}
        self.session.refetch = live_refetch.Refetch(fetched={kind: 120 * 10**9})
        self.session.connection.halted["ETHUSDT"] = 0.0
        self.assertEqual(self.first(600, "ETHUSDT"), set())
        del self.session.connection.halted["ETHUSDT"]
        self.assertEqual(self.first(600 + limit - 1, "ETHUSDT"), set())
        self.assertEqual(self.first(600 + limit, "ETHUSDT"), {"bars_missing"})

    def test_a_contract_that_does_not_trade_is_not_waited_for_and_stays_closed_until_its_data_came(self):
        for how in ("halted", "ended", "unlisted"):
            with self.subTest(how):
                self.setUp()
                self.awaits(SYMBOL, "ETHUSDT")
                self.session.begun, self.session.marks = (60 * 10**9, 75 * 10**9), {"ETHUSDT": (1.0, None)}
                self.assertEqual(self.first(61, "ETHUSDT"), {"first_data"})
                state = self.session.connection  # its status changes while it is waited for
                if how == "halted":
                    state.halted[SYMBOL] = 0.0
                elif how == "ended":
                    self.session.settlement.ended.add(SYMBOL)
                else:
                    state.trading = frozenset({"ETHUSDT"})
                self.assertNotIn("first_data", self.first(62, "ETHUSDT"))
                self.assertIn("contract_status", live_connection.reasons(self.session, SYMBOL))

    def test_a_contract_that_trades_again_is_entered_once_its_data_came_and_is_a_missing_bar_if_it_never_does(self):
        limit = live_bars.FIRST_DATA_NS // 10**9
        for comes in (True, False):
            with self.subTest(comes=comes):
                self.setUp()
                self.awaits(SYMBOL, "ETHUSDT")
                self.session.begun, self.session.marks = (60 * 10**9, 75 * 10**9), {"ETHUSDT": (1.0, None)}
                state = self.session.connection
                state.halted[SYMBOL] = 0.0
                with mock.patch.object(live_connection, "deny_staged") as denied:
                    self.first(1000, "ETHUSDT")
                denied.assert_called_once_with(self.session, "contract_status", SYMBOL)
                live_connection.contract(self.session, self.snapshot)  # TRADING again
                self.assertEqual(state.halted, {})
                self.assertEqual(self.first(999 + limit, "ETHUSDT"), {"unverified", "contract_status"})
                self.assertTrue(live_connection.deniable(self.session, SYMBOL))
                self.assertEqual(live_connection.reasons(self.session, "ETHUSDT"), {"unverified"})
                if comes:
                    self.session.marks[SYMBOL] = (2.0, None)
                    self.assertEqual(self.first(1000 + limit, SYMBOL), {"unverified"})
                else:
                    self.assertEqual(self.first(1000 + limit), {"unverified", "bars_missing"})
                    self.assertTrue(live_connection.rewarm_due(self.session))

    def agree_twice(self, cache, found=None):
        with mock.patch.object(live_connection, "compare", return_value=found or {}):
            for observed in (10**12, 10**12 + 31 * 10**9):
                live_connection.judge(self.session, cache, dict(self.snapshot, monotonic_ns=observed))

    def test_a_missing_bar_withdraws_working_entries_and_never_reopens_them(self):
        self.gap()
        self.assertEqual(set(self.session.connection.closed), {"bars_missing"})
        self.session.cancel_entries.assert_called_once_with("bars_missing")  # a fill is still protected now
        position = SimpleNamespace(strategy_id=self.strategy, is_open=True)
        self.agree_twice(Cache(positions=[position]))  # agreeing reads with a position open: no restart
        self.assertEqual(set(self.session.connection.closed), {"bars_missing"})
        self.assertFalse(self.session.stopping)

    def test_a_flat_run_starts_again_to_warm_up_after_two_agreeing_reads_since_the_gap(self):
        self.gap()
        cache = Cache()
        self.assertTrue(live_connection.rewarm_pending(self.session, cache))
        with mock.patch.object(live_observation, "observe_account") as observe:
            self.session.connection.last_compare = 0
            live_connection.tick(self.session, SimpleNamespace(cache=cache), 10)
            observe.assert_called_once()  # flat: the check runs at once, as for a reconnect
        self.session.connection.observation = None
        with mock.patch.object(live_connection, "compare", return_value={}):
            live_connection.judge(self.session, cache, dict(self.snapshot, monotonic_ns=10**12))
        self.assertFalse(self.session.stopping)  # one read is not enough
        with mock.patch.object(live_connection, "compare", return_value={}):
            live_connection.judge(self.session, cache, dict(self.snapshot, monotonic_ns=10**12 + 31 * 10**9))
        self.assertTrue(self.session.rewarming and self.session.stopping)
        self.assertFalse(self.session.failed)
        self.assertEqual([row["reason"] for row in self.events() if row["event"] == "stopping"], ["rewarming"])
        self.assertFalse(any(row["event"] == "entries_opened" for row in self.events()))

    def test_an_order_the_cache_does_not_know_keeps_the_run_from_starting_again(self):
        self.gap()
        self.session.sources = {SYMBOL: mock.Mock()}
        with mock.patch.object(live_connection.Strategy, "cancel_all_orders") as cancel_all:
            self.agree_twice(Cache(), {"unknown_orders": {SYMBOL: [["V-9"]]}})
        cancel_all.assert_called()  # the existing path: every order on the contract goes
        # Also on a contract the start left out as delisted for good, traded again since.
        session = live.Session(self.session.manifest, self.session.output, "run", account_verified=True)
        session.sources, session.keepers = {"ETHUSDT": mock.Mock()}, {SYMBOL: mock.Mock()}
        session.cancel_entries = mock.Mock()
        with mock.patch.object(live_connection.Strategy, "cancel_all_orders") as cancel_all, \
                mock.patch.object(live_connection, "compare", return_value={"unknown_orders": {SYMBOL: [["V-9"]]}}):
            live_connection.judge(session, Cache(), dict(self.snapshot))
        self.assertEqual([call.args[0] for call in cancel_all.call_args_list], [session.keepers[SYMBOL]])
        self.assertEqual(set(self.session.connection.closed), {"bars_missing", "unknown_orders"})
        self.assertFalse(live_connection.rewarm_pending(self.session, Cache()))
        self.assertFalse(self.session.stopping)

    def test_what_is_not_the_runs_is_read_each_minute_told_each_hour_and_opens_entries_once_gone(self):
        state, observer = self.session.connection, SimpleNamespace(cache=Cache())
        self.session.sources, self.session.cancel_entries = {SYMBOL: mock.Mock()}, mock.Mock()
        found = {"foreign": {"ETHUSDT": ["order"]}}
        state.suspect = True
        with mock.patch.object(live_connection.Strategy, "cancel_all_orders") as cancel_all, \
                mock.patch.object(live_connection, "compare", return_value=found):
            live_connection.judge(self.session, Cache(), dict(self.snapshot))
        cancel_all.assert_not_called()
        self.assertEqual((live_connection.holdable(self.session), live_connection.deniable(self.session)), (False, True))
        state.closed["foreign"] = state.last_compare = 10_000.0
        with mock.patch.object(live_observation, "observe_account", return_value=None) as observe:
            for now, reads, told in ((10_059, 0, 0), (10_060, 1, 0), (13_599, 2, 0), (13_600, 2, 1), (13_700, 3, 1), (17_199, 4, 1), (17_200, 4, 2)):
                live_connection.tick(self.session, observer, now)
                self.assertEqual((observe.call_count, [row["reasons"] for row in self.events() if row["event"] == "entries_held"]),
                                 (reads, [["foreign"]] * told), now)
        for positions, deniable in (({"positions": []}, True), ({"positions": []}, False), ({}, True)):  # a fill under way, or not
            with mock.patch.object(live_connection, "compare", return_value=found | positions):
                live_connection.judge(self.session, Cache(), dict(self.snapshot))
            self.assertIs(live_connection.deniable(self.session), deniable)
        self.assertFalse(state.suspect)  # a brief difference just before keeps the reads a minute apart
        # An order of the run that it holds as ended is read again at once, as without what is foreign.
        with mock.patch.object(live_connection, "compare", return_value=found | {"stale_orders": {SYMBOL: [["9"]]}}):
            live_connection.judge(self.session, Cache(), dict(self.snapshot))
        with mock.patch.object(live_observation, "observe_account", return_value=None) as observe:
            state.last_compare = 20_000.0
            live_connection.tick(self.session, observer, 20_009)
            observe.assert_not_called()
            live_connection.tick(self.session, observer, 20_010)
            observe.assert_called_once()
        # Gone while something else still differs, or its absence was not read: no more notices, and the other reasons stay.
        state.closed["bars_missing"] = 0.0
        for rest, left in (({"observation": ["LIVE_OBSERVATION_STALE"]}, {"bars_missing", "foreign"}),
                           ({"native_only": {SYMBOL: ["7"]}}, {"bars_missing"})):
            with mock.patch.object(live_connection, "compare", return_value=rest):
                live_connection.judge(self.session, Cache(), dict(self.snapshot))
            self.assertEqual((set(state.closed), [row["event"] for row in self.events()].count("foreign_gone")), (left, "foreign" not in left))
        state.closed = {"foreign": 0.0}
        with mock.patch.object(live_connection, "compare", return_value={"native_only": {SYMBOL: ["7"]}}):
            live_connection.judge(self.session, Cache(), dict(self.snapshot))
        self.assertEqual((set(state.closed), self.events()[-2]["reasons"]), ({"unverified"}, ["unverified"]))
        self.agree_twice(Cache())
        self.assertEqual(state.closed, {})

    def test_only_a_flat_strategy_waits_to_warm_up_and_only_for_reasons_a_restart_clears(self):
        self.gap()
        open_order = order(1, strategy=self.strategy)
        self.assertFalse(live_connection.rewarm_pending(self.session, Cache(orders=[open_order])))
        self.assertTrue(live_connection.rewarm_pending(self.session, Cache(orders=[order(2, closed=True)])))
        self.session.connection.closed["unverified"] = 0.0
        self.assertTrue(live_connection.rewarm_pending(self.session, Cache()))
        self.session.connection.closed["foreign"] = 0.0
        self.assertFalse(live_connection.rewarm_pending(self.session, Cache()))

    def test_a_flat_source_sees_no_bar_after_the_gap_and_one_with_a_position_does(self):
        seen = []
        on_bar = live_source._gated("on_bar", lambda source, bar: seen.append(bar))
        source = SimpleNamespace(_live=self.session, _live_symbol=SYMBOL)
        self.session.evidence = mock.Mock()
        self.gap()
        bar = SimpleNamespace(bar_type=BAR, ts_event=5 * 60_000_000_000)
        with mock.patch.object(live_source, "native_cache", return_value=Cache()):
            on_bar(source, bar)
        self.assertEqual(seen, [])
        self.session.evidence.market.assert_called_once_with("bar", bar)  # still in the evidence pack
        held = Cache(positions=[SimpleNamespace(strategy_id=self.strategy, is_open=True)])
        with mock.patch.object(live_source, "native_cache", return_value=held):
            on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=6 * 60_000_000_000))
        self.assertEqual(len(seen), 1)  # its exits are managed as before

    def test_a_flat_source_with_an_order_left_sees_no_bar_after_the_gap(self):
        """Flat, an entry may only be refused after a missing bar (the user, 2026-11-13), so the source decides on no bar
        also while an order of the run is still open and no restart is due: an entry on it ended the run (#4099)."""
        seen = []
        on_bar = live_source._gated("on_bar", lambda source, bar: seen.append(bar))
        source = SimpleNamespace(_live=self.session, _live_symbol=SYMBOL)
        self.session.evidence = mock.Mock()
        self.gap()
        left = order(1, strategy=self.strategy)  # e.g. a reduce-only order whose position closed, or an entry's cancel
        flat = Cache(orders=[left])
        self.assertFalse(live_connection.rewarm_pending(self.session, flat))
        with mock.patch.object(live_source, "native_cache", return_value=flat):
            on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=5 * 60_000_000_000))
        self.assertEqual(seen, [])
        self.session.connection.halted[SYMBOL] = 0.0  # not TRADING: an entry is denied natively, flat or not
        with mock.patch.object(live_source, "native_cache", return_value=flat):
            on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=6 * 60_000_000_000))
        self.assertEqual(len(seen), 1)

    def test_a_repeated_or_revised_bar_never_reaches_the_source_twice(self):
        # Binance may push a closed kline again (audit loopback s10_dup_live): the source would decide twice on one bar.
        seen = []
        on_bar = live_source._gated("on_bar", lambda source, bar: seen.append(bar))
        source = SimpleNamespace(_live=self.session, _live_symbol=SYMBOL)
        self.session.evidence = mock.Mock()
        minute = 60_000_000_000
        first = SimpleNamespace(bar_type=BAR, ts_event=minute)
        with mock.patch.object(live_source, "native_cache", return_value=Cache()):
            on_bar(source, first)
            on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=minute))  # the same bar again, revised or not
            on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=0))  # an earlier one
            on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=2 * minute))
        self.assertEqual([bar.ts_event for bar in seen], [minute, 2 * minute])
        self.assertEqual(self.session.evidence.market.call_count, 4)  # every bar Binance sent stays in the evidence pack
        self.assertEqual([(row["received_ns"], row["after_ns"]) for row in self.events() if row["event"] == "bar_repeated"],
                         [(minute, minute), (0, minute)])
        self.assertEqual(self.session.connection.closed, {})  # neither a gap nor a reason to close entries

    def test_the_first_bar_follows_the_close_subscribed_from_and_each_instance_has_its_own(self):
        minute, bar = 60_000_000_000, lambda ts: SimpleNamespace(bar_type=BAR, ts_event=ts * minute - 1_000_000)
        for symbol in (SYMBOL, "ETHUSDT"):  # two instances subscribed to one bar type: each gets every bar
            self.assertFalse(live_bars.bar(self.session, bar(6), symbol, 5 * minute))
        self.assertEqual(self.session.connection.closed, {})
        self.assertFalse(live_bars.bar(self.session, bar(9), SYMBOL, 8 * minute))  # subscribed again at the eighth
        self.assertEqual(self.session.connection.closed, {})
        self.assertFalse(live_bars.bar(self.session, bar(7), "SOLUSDT", 5 * minute))
        [closed] = self.events_named("entries_closed")
        self.assertEqual((closed["reason"], closed["after_ns"], closed["received_ns"]),
                         ("bars_missing", 5 * minute - 1_000_000, 7 * minute - 1_000_000))

    def lost_hour(self, *, minute_came: bool = True, positions=()):
        """The minute after a close brings what waits for it: the close's own minute, its hour having never come. What
        the source was handed, with the gate's reasons then."""
        from nautilus_trader.trading import Strategy
        close, minute, stamp = 1000 * 3_600_000_000_000, 60_000_000_000, 1_000_000
        seen, alerts = [], {}
        clock = SimpleNamespace(set_time_alert_ns=lambda name, at, callback: alerts.setdefault(at, callback),
                                cancel_timer=mock.Mock())
        on_bar = live_source._ordered({"on_bar": lambda source, bar: seen.append(
            (bar.ts_event, set(self.session.connection.closed)))})["on_bar"]
        source = type("Source", (), {"_runner_boundary": live_source._LiveConfigured._runner_boundary})()
        source._live, source._live_symbol = self.session, "ETHUSDT"
        cache = Cache(positions=positions)
        cache.bar = lambda kind: SimpleNamespace(ts_event=close - stamp - (0 if minute_came else minute))
        for kind in (HOUR, "ETHUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL"):
            subscribe(source, str(kind), close - minute)
        self.session.cancel_entries = mock.Mock()
        with mock.patch.object(Strategy, "clock", SimpleNamespace(__get__=lambda *_: clock)), \
                mock.patch.object(live_bars.boundary, "native_cache", return_value=cache), \
                mock.patch.object(live_source, "native_cache", return_value=cache):
            on_bar(source, SimpleNamespace(bar_type="ETHUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL", ts_event=close - stamp))
            self.assertEqual((seen, self.session.connection.closed), ([], {}))  # waited for
            alerts.pop(close + minute)(None)
        return seen, close - stamp

    def test_a_longer_kline_that_never_came_closes_entries_before_the_source_decides_on_its_close(self):
        self.assertEqual(self.lost_hour()[0], [])  # flat: the run starts again to warm up, the source decides no more
        [closed], [lost] = self.events_named("entries_closed"), self.events_named("kline_missing")
        self.assertEqual((closed["reason"], lost["bar_type"], lost["missing_ns"] - lost["after_ns"]),
                         ("bars_missing", str(HOUR), 3_600_000_000_000))
        self.session.cancel_entries.assert_called_once_with("bars_missing")
        minute = str(BAR)
        with mock.patch.object(live_bars.boundary, "behind", return_value=[
                (kind, f"{SYMBOL}-PERP.BINANCE", 0, lost["missing_ns"] + 1_000_000) for kind in (str(HOUR), minute)]), \
                mock.patch.object(live_bars.boundary, "native_cache", return_value=mock.Mock(bar=lambda _: None)):
            live_bars.kline_lost(self.session, SimpleNamespace(_live_symbol=SYMBOL))  # another instance's, that close
            self.session.connection.bars["ETHUSDT", str(HOUR)] = lost["missing_ns"] + 3_600_000_000_000
            live_bars.boundary.behind.return_value = [(str(HOUR), f"{SYMBOL}-PERP.BINANCE", 0, lost["missing_ns"] + 3_600_001_000_000)]
            live_bars.kline_lost(self.session, SimpleNamespace(_live_symbol="ETHUSDT"))  # came, but was not handed on
        self.assertEqual([row["bar_type"] for row in self.events_named("kline_missing")], [str(HOUR), minute])  # each once
        self.assertEqual(len(self.events_named("entries_closed")), 1)

    def test_with_a_position_held_the_source_still_gets_the_close_whose_kline_never_came(self):
        held = SimpleNamespace(strategy_id=self.strategy, is_open=True)
        seen, stamp = self.lost_hour(positions=[held])
        self.assertEqual(seen, [(stamp, {"bars_missing"})])

    def test_a_kline_binance_has_none_of_is_not_missing(self):
        for name in ("minutes stopped too", "not listed as trading", "halted", "delisted for good"):
            with self.subTest(name):
                self.doCleanups()
                self.setUp()
                self.session.connection.trading = frozenset({"ETHUSDT"} if name == "not listed as trading" else {SYMBOL})
                self.session.connection.halted = {SYMBOL: 0.0} if name == "halted" else {}
                self.session.settlement.ended = {SYMBOL} if name == "delisted for good" else set()
                self.assertEqual(self.lost_hour(minute_came=name != "minutes stopped too")[0],
                                 [(1000 * 3_600_000_000_000 - 1_000_000, set())])
                self.assertNotIn("bars_missing", self.session.connection.closed)

    def test_a_stop_closes_only_what_binance_still_holds_of_each_leg(self):
        # Re-judge C-140 (doctor 20261114-25): a leg closed outside the run stays open in the native cache; a close of
        # it from there is rejected and the run ended unresolved with the orphan stop left at Binance.
        from nautilus_trader.model import Quantity
        from engine import live_lifecycle
        iid = InstrumentId.from_str(f"{SYMBOL}-PERP.BINANCE")
        owner = mock.Mock()
        self.session.owner = mock.Mock(return_value=owner)

        def position(key, side, quantity):
            return SimpleNamespace(id=key, strategy_id=self.strategy, instrument_id=iid, side=side,
                                   quantity=Quantity.from_str(quantity))
        a, b, c = position("A", PositionSide.LONG, "0.002"), position("B", PositionSide.LONG, "0.003"), \
            position("C", PositionSide.SHORT, "0.001")
        read = {"positions": [{"symbol": SYMBOL, "positionSide": "LONG", "positionAmt": "0.004"},
                              {"symbol": SYMBOL, "positionSide": "SHORT", "positionAmt": "0"}]}
        self.session.account_observation = SimpleNamespace(purpose="stop", deadline=time.monotonic() + 30,
                                                           result=SimpleNamespace(done=lambda: True, result=lambda: read,
                                                                                  cancel=lambda: None))
        self.session.stop_asked = dict.fromkeys("ABC", Decimal(0))
        held = live_lifecycle.venue_held(self.session, [a, b, c], self.session.stop_asked)
        self.assertEqual(held, {"A": Decimal("0.002"), "B": Decimal("0.002"), "C": Decimal(0)})
        for found in (a, b, c):
            live_lifecycle.close_held(self.session, found, held, self.session.stop_asked)
        owner.close_position.assert_called_once_with(a, reduce_only=True)  # held in full
        (order,), kwargs = owner.submit_order.call_args  # B: only the 0.002 Binance holds
        self.assertEqual((owner.order_factory.market.call_args.args[1:], kwargs["position_id"]),
                         ((OrderSide.SELL, Quantity.from_str("0.002")), "B"))
        self.assertEqual(self.session.phantoms, {"B": Decimal("0.001"), "C": Decimal("0.001")})  # C: nothing to send
        self.assertEqual([(row["position_id"], row["venue"]) for row in self.events() if row["event"] == "venue_closed"],
                         [("B", "0.002"), ("C", "0")])

    def test_a_stop_sends_no_close_above_the_market_orders_cap_and_closes_the_rest(self):
        # #3938: Binance refuses a MARKET close above MARKET_LOT_SIZE (-4005); the refusal must not keep the other
        # positions' closes from being sent.
        from nautilus_trader.model import Quantity
        from engine import live_lifecycle, order_rules
        iid = InstrumentId.from_str(f"{SYMBOL}-PERP.BINANCE")
        order_rules.MARKET_CAPS[str(iid)] = Decimal("1.000")
        self.addCleanup(order_rules.MARKET_CAPS.clear)
        owner = mock.Mock()
        self.session.owner = mock.Mock(return_value=owner)
        large, small = (SimpleNamespace(id=key, strategy_id=self.strategy, instrument_id=iid, side=PositionSide.LONG,
                                        quantity=Quantity.from_str(quantity))
                        for key, quantity in (("A", "2.000"), ("B", "0.500")))
        for found in (large, small):
            live_lifecycle.close_held(self.session, found, {}, dict.fromkeys("AB", Decimal(0)))
        owner.close_position.assert_called_once_with(small, reduce_only=True)
        self.assertEqual([row["position_id"] for row in self.events() if row["event"] == "close_over_cap"], ["A"])
        self.assertTrue(self.session.failed)

    def test_a_stop_waits_for_the_close_of_what_binance_still_held(self):
        # #3653: the position was counted as gone with its close just sent, so the run ended venue_flat at once, or the
        # next tick cancelled that close.
        from nautilus_trader.model import Quantity
        from engine import live_lifecycle
        for resting in (False, True):
            with self.subTest(resting=resting):
                (self.session.output / "events.jsonl").unlink(missing_ok=True)
                session = live.Session(self.session.manifest, self.session.output, "run", account_verified=True)
                session.node, owner = mock.Mock(), mock.Mock()
                session.sources = {SYMBOL: owner}
                session.begin_stop("requested")
                position = SimpleNamespace(id="P", strategy_id=self.strategy, side=PositionSide.LONG,
                                           instrument_id=InstrumentId.from_str(f"{SYMBOL}-PERP.BINANCE"),
                                           quantity=Quantity.from_str("0.003"))

                def working(name, kind):
                    return SimpleNamespace(client_order_id=name, strategy_id=self.strategy, is_reduce_only=True,
                                           is_closed=False, status=OrderStatus.ACCEPTED, order_type=kind)
                stop, close = working("stop", OrderType.STOP_MARKET), working("close", OrderType.MARKET)
                orders = [stop] if resting else []
                cache = native_cache_mock(positions_open=lambda **_: [position], orders=lambda **_: orders,
                                  orders_inflight=lambda **_: [], orders_active_local=lambda **_: [])
                read = {"observed_ns": 1, "positions": [
                    {"symbol": SYMBOL, "positionSide": "LONG", "positionAmt": "0.002"}]}
                session.stop_asked = {"P": Decimal(0)}
                session.account_observation = SimpleNamespace(
                    purpose="stop", deadline=time.monotonic() + 30,
                    result=SimpleNamespace(done=lambda: True, result=lambda read=read: read, cancel=lambda: None))
                observer = SimpleNamespace(session=session, last_query=time.monotonic(), cache=cache)
                live_lifecycle.Observer.observe(observer)
                orders.append(close)
                for _ in range(2):  # its answer, or its rejection, has not come yet
                    live_lifecycle.Observer.observe(observer)
                owner.submit_order.assert_called_once()
                owner.cancel_order.assert_not_called()
                self.assertFalse(session.venue_flat or session.stop_venue_flat)
                session.node.handle.return_value.stop.assert_not_called()
                whole, position.quantity = position.quantity, Quantity.from_str("0.001")
                live_lifecycle.Observer.observe(observer)  # a stop's late fill of what was already gone: still in flight
                self.assertFalse(session.venue_flat or session.stop_venue_flat)
                owner.cancel_order.assert_not_called()
                position.quantity = whole
                orders.remove(close)
                live_lifecycle.Observer.observe(observer)  # rejected: not flat, left to the timeout
                self.assertFalse(session.venue_flat or session.stop_venue_flat)
                owner.cancel_order.assert_not_called()
                position.quantity = Quantity.from_str("0.001")  # filled: only what Binance never held is left
                live_lifecycle.Observer.observe(observer)
                self.assertEqual(owner.cancel_order.call_count, 1 if resting else 0)
                orders.clear()
                live_lifecycle.Observer.observe(observer)
                self.assertTrue(session.stop_venue_flat)
                self.assertFalse(session.venue_flat)  # engine.live.start takes the final read and require_flat (#3727)
                session.node.handle.return_value.stop.assert_called()
                self.assertFalse(session.failed)

    def test_a_stop_reads_what_binance_holds_only_once_its_entries_are_canceled(self):
        # An entry that fills after the read adds what the read cannot show, which counted as not held at Binance.
        from engine import live_lifecycle
        self.session.begin_stop("requested")
        self.session.sources = {SYMBOL: mock.Mock()}
        entry = SimpleNamespace(client_order_id="entry", strategy_id=self.strategy, is_reduce_only=False, is_closed=False,
                                status=OrderStatus.ACCEPTED, order_type=OrderType.LIMIT)
        orders = [entry]
        cache = native_cache_mock(positions_open=lambda **_: [SimpleNamespace(id="P", instrument_id=None, strategy_id=self.strategy)],
                          orders=lambda **_: orders, orders_inflight=lambda **_: [], orders_active_local=lambda **_: [])
        observer = SimpleNamespace(session=self.session, last_query=time.monotonic(), cache=cache)
        with mock.patch.object(live_lifecycle, "venue_held", return_value=None) as read:
            live_lifecycle.Observer.observe(observer)
            read.assert_not_called()
            orders.clear()
            live_lifecycle.Observer.observe(observer)
            read.assert_called_once()
        # Nor for ever: one that has no end to hear of holds the stop back a moment only (#6707).
        orders.append(entry)
        self.session.stop_waited, self.session.stop_at = False, time.monotonic() - live_session.STOP_SETTLE_SECONDS - 1
        with mock.patch.object(live_lifecycle, "venue_held", return_value=None) as read:
            live_lifecycle.Observer.observe(observer)
            read.assert_called_once()
        # Not at all one proven absent before (#6771): the position may be without a stop.
        entry.status, entry.venue_order_id, self.session.absent.lost = OrderStatus.SUBMITTED, None, {"entry"}
        self.session.stop_waited, self.session.stop_at = False, time.monotonic()
        with mock.patch.object(live_lifecycle, "venue_held", return_value=None) as read:
            live_lifecycle.Observer.observe(observer)
            read.assert_called_once()

    def test_a_close_binance_certainly_did_not_take_is_closed_again_a_few_times(self):
        # Re-judge D-155: a rejected close was never sent again; the run ended unresolved with the position open.
        cache = SimpleNamespace(position_id=lambda client_order_id: "P-" + client_order_id)
        self.session.exits = dict.fromkeys(("P-1", "P-2", "P-3"), Decimal(1))

        def answer(name, client_order_id, reason):
            event = type(name, (SimpleNamespace,), {})(client_order_id=client_order_id, reason=reason)
            live_source.resend_close(self.session, cache, event)

        for _ in range(live_source.CLOSE_RESENDS + 1):
            self.session.exits["P-1"] = Decimal(1)
            answer("OrderRejected", "1", "submit-order-error: BinanceError code=-4131 PERCENT_PRICE")
        self.assertEqual(self.session.resent["P-1"], live_source.CLOSE_RESENDS)
        self.assertIn("P-1", self.session.exits)  # the same answer would come again: left to the timeout
        answer("OrderRejected", "2", "INFLIGHT_TIMEOUT")  # Binance may have filled it
        answer("OrderRejected", "3", "submit-order-error: x")
        self.assertEqual(set(self.session.exits), {"P-1", "P-2"})
        answer("OrderDenied", "2", live_source.RATE_LIMITED)  # never sent at all
        self.assertEqual(set(self.session.exits), {"P-1"})
        answer("OrderRejected", "9", "submit-order-error: x")  # no close of the Observer's: nothing to do
        self.assertEqual([row["position_id"] for row in self.events() if row["event"] == "close_resent"],
                         ["P-1"] * live_source.CLOSE_RESENDS + ["P-3"])

    def test_a_stop_asked_for_while_warming_up_again_ends_the_run(self):
        self.gap()
        live_connection.rewarm(self.session)
        (self.session.output / "STOP").write_text("")
        self.assertTrue(self.session.observe_stop_intent())
        self.assertFalse(self.session.rewarming)  # the observer flattens and the run ends clean, not interrupted
        self.assertEqual([row["reason"] for row in self.events() if row["event"] == "stopping"],
                         ["rewarming", "requested"])

    def test_entries_staged_at_a_missing_bar_are_denied_natively_and_without_a_gate_end_the_run(self):
        queued, held = self.pending(time.time_ns()), self.pending(time.time_ns())
        held.order = SimpleNamespace(**{**vars(held.order), "client_order_id": "O-2"})
        self.session.pending_entries[:] = [queued, held]
        self.session.account_observation = observation = mock.Mock()
        self.session.entry_gate = gate = mock.Mock()
        self.gap()
        observation.result.cancel.assert_called_once()
        self.assertEqual([call.args[0] for call in gate.deny_order.call_args_list], [queued.order, held.order])
        self.assertEqual(self.session.denied, {"O-1", "O-2"})
        self.assertEqual(self.session.pending_entries, [])
        self.assertFalse(self.session.stopping or self.session.failed)
        # Negative control: with nothing to deny natively, a staged entry ends the run as before.
        session = live.Session(manifest(self.binding), self.session.output, "run", account_verified=True)
        session.node, session.cancel_entries = mock.Mock(), mock.Mock()
        session.pending_entries.append(self.pending(time.time_ns()))
        live_connection.close_entries(session, "bars_missing")
        self.assertTrue(session.failed and session.stopping)

    def test_a_contract_not_trading_denies_the_entries_on_it_and_keeps_the_others_check(self):
        # Two contracts, one instance each (the user, 2026-11-13): ETHUSDT stops TRADING while an entry on each waits.
        self.session.manifest["symbols"] = [SYMBOL, "ETHUSDT"]
        btc, eth = self.pending(time.time_ns()), self.pending(time.time_ns())
        eth.order = SimpleNamespace(**{**vars(eth.order), "client_order_id": "O-2",
                                       "instrument_id": InstrumentId.from_str("ETHUSDT-PERP.BINANCE")})
        self.session.pending_entries[:] = [btc, eth]
        self.session.account_observation = observation = mock.Mock()
        self.session.entry_gate = gate = mock.Mock()
        snapshot = json.loads(json.dumps(self.snapshot))
        snapshot["symbols"]["ETHUSDT"] = {"instrument": {"status": "SETTLING"}}
        live_connection.contract(self.session, snapshot)
        self.assertEqual([call.args[0] for call in gate.deny_order.call_args_list], [eth.order])
        observation.result.cancel.assert_not_called()  # the account check under way is the BTCUSDT entry's
        self.assertEqual(self.session.pending_entries, [btc])
        self.assertEqual((live_connection.entries_open(self.session, SYMBOL),
                          live_connection.entries_open(self.session, "ETHUSDT")), (True, False))
        self.assertFalse(live_connection.rewarm_due(self.session))  # a restart could not admit ETHUSDT
        self.assertFalse(self.session.stopping or self.session.failed)
        # Delisted for good, it is left out of the next start: the warm-up goes on, unless nothing else is left.
        self.session.connection.closed["bars_missing"] = 0.0
        for row, due in (({"status": "SETTLING"}, False), ({"status": "SETTLING", "deliveryDate": 4_133_404_800_000}, False),
                         ({"status": "BREAK", "deliveryDate": 1}, False), ({"status": "SETTLING", "deliveryDate": 1}, True)):
            snapshot["symbols"]["ETHUSDT"] = {"instrument": row}
            live_connection.contract(self.session, snapshot)
            self.session.pending_entries.clear()
            with self.subTest(row=row):
                self.assertEqual(live_connection.rewarm_due(self.session), due)
        self.assertEqual(live_settlement.traded(self.session), [SYMBOL])
        self.session.connection.halted[SYMBOL] = 0.0  # another contract that only paused is waited for
        self.assertFalse(live_connection.rewarm_due(self.session))
        self.session.settlement.ended.add(SYMBOL)
        self.assertFalse(live_connection.rewarm_due(self.session))
        del self.session.connection.closed["bars_missing"]
        # With the check under way for the denied entry, the next one gets its own.
        self.session.connection.halted.clear()
        self.session.pending_entries[:] = [eth, btc]
        self.session.account_observation = observation = mock.Mock()
        with mock.patch.object(live_observation, "start_observation") as start:
            live_connection.contract(self.session, snapshot)
        observation.result.cancel.assert_called_once()
        start.assert_called_once_with(self.session, "entry")
        self.assertEqual(self.session.pending_entries, [btc])

    def test_a_scheduled_delisting_denies_the_waiting_entry_and_names_the_pool(self):
        pending = self.pending(time.time_ns())
        self.session.pending_entries[:] = [pending]
        self.session.entry_gate = gate = mock.Mock()
        membership = Membership(SYMBOL, [(0, 2**63 - 1)], 2**63 - 1, None, now=time.time_ns, record=mock.Mock(), stale_code="-")
        source = SimpleNamespace(_runner_membership=membership)
        snapshot = json.loads(json.dumps(self.snapshot))
        snapshot["symbols"][SYMBOL]["instrument"] |= {"status": "TRADING", "contractType": "PERPETUAL",
                                                      "deliveryDate": time.time_ns() // 10**6 + 86_400_000}
        with mock.patch.dict(live_connection.delisting.strategy_runtime.STRATEGIES,
                             {str(pending.order.instrument_id): source}, clear=True):
            live_connection.contract(self.session, snapshot)
        gate.deny_order.assert_called_once_with(pending.order, "not_a_member")
        self.assertEqual((self.session.pending_entries, live_connection.entries_open(self.session, SYMBOL)), ([], True))
        self.assertFalse(self.session.stopping or self.session.failed)

    def test_the_run_learns_the_delisting_time_from_the_poll(self):
        self.session.delisting = SimpleNamespace(tick=lambda deliver: [
            {"symbol": SYMBOL, "deliveryDate": 7}, {"symbol": "OTHERUSDT", "deliveryDate": 7}, "not a row"])
        live_connection.tick(self.session, SimpleNamespace(cache=Cache()), 0.0)
        self.assertEqual(self.session.settlement.delivery, {SYMBOL: 7})

    def test_another_contract_back_at_trading_holds_the_waiting_entries_until_the_check_passes(self):
        self.session.manifest["symbols"] = [SYMBOL, "ETHUSDT"]
        snapshot = json.loads(json.dumps(self.snapshot))
        snapshot["symbols"]["ETHUSDT"] = {"instrument": {"status": "TRADING"}}

        def halted():
            session = live.Session(self.session.manifest, self.session.output, "run", account_verified=True)
            session.node = mock.Mock()
            session.connection.halted["ETHUSDT"] = 0.0
            pending = self.pending(time.time_ns())
            session.pending_entries.append(pending)
            read: Future = Future()
            session.account_observation = live_observation.AccountObservation("entry", read, time.monotonic(), time.monotonic())
            return session, pending, read

        # The entry's own read and, with that read still under way, a comparison find ETHUSDT TRADING again.
        own, comparison = halted(), halted()
        own[2].set_result(snapshot)
        commands.dispatch_entry(own[0])
        with mock.patch.object(live_connection, "compare", return_value={}):
            live_connection.judge(comparison[0], Cache(), dict(snapshot))
        self.assertTrue(comparison[2].cancelled())  # dropped: its answer is never used
        for session, pending, _ in (own, comparison):
            self.assertIsNone(session.account_observation)
            self.assertEqual(session.pending_entries, [pending])
            self.assertEqual(pending.deadline_ns, pending.order.ts_init + live_connection.HOLD_NS)
            with mock.patch("engine.live_observation.time.monotonic", return_value=time.monotonic() + 31):
                commands.dispatch_entry(session)  # past the first read's deadline: waits, refuses nothing
            self.assertFalse(session.stopping or session.failed)
            with mock.patch.object(live_observation, "start_observation") as start:
                live_connection.open_entries(session)
            start.assert_called_once_with(session, "entry")  # a new read of the account
            pending.submit.assert_not_called()

    def test_each_contract_is_compared_with_its_own_instance(self):
        self.session.manifest["symbols"] = [SYMBOL, "ETHUSDT"]
        ids = strategy_ids(self.session.manifest)
        eth = InstrumentId.from_str("ETHUSDT-PERP.BINANCE")

        class Contracts(Cache):
            def positions_open(self, instrument_id=None, **_):
                return [item for item in self._positions if item.instrument_id == instrument_id]

            def orders(self, instrument_id=None, **_):
                return [item for item in self._orders if instrument_id in (None, item.instrument_id)]

        def position(strategy, instrument):
            return SimpleNamespace(strategy_id=strategy, side=PositionSide.SHORT, id="P-" + str(instrument),
                                   instrument_id=instrument, quantity=SimpleNamespace(as_decimal=lambda: Decimal("1")))
        snapshot = dict(self.snapshot, positions=[{"symbol": "ETHUSDT", "positionSide": "SHORT", "positionAmt": "-1"}],
                        orders=[], algo_orders=[{"symbol": "ETHUSDT", "algoId": 9}])
        stop = SimpleNamespace(**vars(order("9", strategy=ids["ETHUSDT"])), instrument_id=eth)
        snapshot["symbols"] = {**snapshot["symbols"], "ETHUSDT": {**snapshot["symbols"][SYMBOL], "config": [
            {**snapshot["symbols"][SYMBOL]["config"][0], "symbol": "ETHUSDT"}]}}
        with mock.patch("engine.live_venue.time.time_ns", return_value=snapshot["observed_ns"]):
            agreed = live_comparison.compare(snapshot, Contracts([position(ids["ETHUSDT"], eth)], [stop]),
                                             self.session.manifest)
            # The BTCUSDT instance holding the ETHUSDT position is not the run's ETHUSDT position.
            crossed = live_comparison.compare(snapshot, Contracts([position(ids[SYMBOL], eth)], [stop]),
                                              self.session.manifest)
            unknown = live_comparison.compare(dict(snapshot, orders=[{"symbol": "ETHUSDT", "orderId": 5}]),
                                              Contracts([position(ids["ETHUSDT"], eth)], [stop]), self.session.manifest)
        self.assertEqual(agreed, {})
        self.assertEqual(crossed["foreign"], {"ETHUSDT": ["P-ETHUSDT-PERP.BINANCE"]})
        self.assertEqual([row["symbol"] for row in crossed["positions"]], ["ETHUSDT"])
        self.assertEqual(unknown, {"foreign": {"ETHUSDT": [["5"]]}})
        unknown = {"unknown_orders": unknown["foreign"]}
        self.session.sources = {SYMBOL: mock.Mock(), "ETHUSDT": mock.Mock()}
        self.session.cancel_entries = mock.Mock()
        with mock.patch.object(live_connection, "compare", return_value=unknown), \
                mock.patch.object(live_connection.Strategy, "cancel_all_orders") as cancel_all:
            live_connection.judge(self.session, Cache(), dict(self.snapshot))
        cancel_all.assert_called_once_with(self.session.sources["ETHUSDT"], eth, None, None, False)  # that contract

    def test_an_entry_held_through_a_reconnect_is_denied_by_the_gap_bar_before_the_source_sees_it(self):
        seen = []
        on_bar = live_source._gated("on_bar", lambda source, bar: seen.append(bar))
        source = SimpleNamespace(_live=self.session, _live_symbol=SYMBOL)
        self.session.evidence, self.session.cancel_entries = mock.Mock(), mock.Mock()
        self.session.entry_gate = gate = mock.Mock()
        minute = 60_000_000_000
        with mock.patch.object(live_source, "native_cache", return_value=Cache()):
            on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=minute))
            self.socket(SocketState.DISCONNECTED)
            self.socket(SocketState.CONNECTED)
            self.assertEqual(set(self.session.connection.closed), {"unverified"})
            held = self.pending(time.time_ns(), bar_type=BAR)
            live_connection.hold(self.session, held)
            on_bar(source, SimpleNamespace(bar_type=BAR, ts_event=3 * minute))  # a gap: 2 minutes
        gate.deny_order.assert_called_once()
        self.assertIs(gate.deny_order.call_args.args[0], held.order)
        self.assertEqual(self.session.pending_entries, [])
        self.assertFalse(self.session.stopping or self.session.failed)  # the bar bound did not end the run
        [denied] = self.events_named("entry_denied")
        self.assertIsNotNone(denied["held_ns"])
        self.assertEqual(denied["reasons"], ["bars_missing", "unverified"])
        self.session.cancel_entries.assert_called_with("bars_missing")
        self.assertEqual(len(seen), 1)  # flat with nothing staged: it waits to warm up again and sees no gap bar

    def test_a_staged_entry_the_gate_cannot_deny_is_refused_and_working_entries_still_go(self):
        self.session.pending_entries[:] = [self.pending(time.time_ns()), self.pending(time.time_ns())]
        self.session.entry_gate = gate = mock.Mock()
        gate.deny_order.side_effect = RuntimeError("Invalid order state transition")
        self.gap()
        self.session.cancel_entries.assert_called_once_with("bars_missing")
        self.assertTrue(self.session.failed and self.session.stopping)
        self.assertEqual(self.session.pending_entries, [])
        self.assertEqual(len(self.events_named("entry_refused")), 2)
        self.assertEqual(self.events_named("entry_denied"), [])
        self.assertEqual(self.session.denied, set())

    def test_working_entries_are_withdrawn_even_if_handling_the_staged_ones_fails(self):
        self.session.cancel_entries = mock.Mock()
        with mock.patch.object(live_connection, "deny_staged", side_effect=RuntimeError("native")):
            self.session.connection.closed["unverified"] = 0.0  # held entries: not holdable once a bar is missing
            with self.assertRaises(RuntimeError):
                live_connection.close_entries(self.session, "bars_missing")
        self.session.cancel_entries.assert_called_once_with("bars_missing")

    def test_an_entry_from_within_a_denial_is_refused_and_denials_of_earlier_starts_are_read_back(self):
        self.session.entry_gate = mock.Mock()
        self.session.denying = True
        with self.assertRaisesRegex(LiveRefusal, "LIVE_CONNECTION_UNVERIFIED"):
            live_connection.deny(self.session, self.pending(time.time_ns()).order, "entry_while_bars_missing")
        self.session.denying = False
        live_connection.deny(self.session, self.pending(time.time_ns()).order, "entry_while_bars_missing")
        later = live.Session(manifest(self.binding), self.session.output, "run")  # the next start
        self.assertEqual(later.denied, set())
        self.assertEqual(live_connection.excused_orders(later), {"O-1"})

    def test_flat_with_reduce_only_orders_left_after_a_missing_bar_the_user_is_told_once_after_ten_minutes(self):
        stop = SimpleNamespace(**vars(order(7, strategy=self.strategy)) | {"is_reduce_only": True})
        start = 10**12
        healthy = Cache(orders=[stop])
        healthy.orders = mock.Mock(side_effect=healthy.orders)
        live_connection.orphans(self.session, healthy, start)
        healthy.orders.assert_not_called()  # a healthy periodic read builds no order history (#4925)
        self.gap()

        def read(cache, seconds):
            with mock.patch.object(live_connection, "compare", return_value={}):
                live_connection.judge(self.session, cache, dict(self.snapshot, monotonic_ns=start + seconds * 10**9))
            return [row for row in self.events() if row["event"] == "orphan_orders"]

        self.assertEqual(read(Cache(orders=[stop]), 0), [])
        self.assertEqual(read(Cache(orders=[stop]), 589), [])
        [told] = read(Cache(orders=[stop]), 590)  # reads 300 s apart may land a few seconds early
        self.assertEqual((told["orders"], told["seconds"]), (["O-7"], 590))
        self.assertEqual(len(read(Cache(orders=[stop]), 900)), 1)  # once
        self.assertEqual(self.session.connection.closed.keys(), {"bars_missing"})  # entries stay closed
        self.assertFalse(self.session.stopping or self.session.rewarming)  # nothing is canceled, nothing restarts
        # Negative controls: a position, an entry among the orders, or a gate open for another reason says nothing.
        for cache in (Cache(positions=[SimpleNamespace(strategy_id=self.strategy, is_open=True)], orders=[stop]),
                      Cache(orders=[stop, SimpleNamespace(**vars(order(8, strategy=self.strategy)) | {"is_reduce_only": False})])):
            self.session.connection.orphans_since, self.session.connection.notified = None, set()
            read(cache, 0)
            self.assertEqual(len(read(cache, 1200)), 1)
        other = live.Session(manifest(self.binding), self.session.output, "run", account_verified=True)
        other.connection.closed["unknown_orders"] = 0.0
        live_connection.orphans(other, Cache(orders=[stop]), start)
        live_connection.orphans(other, Cache(orders=[stop]), start + 1200 * 10**9)
        self.assertEqual(len(self.events_named("orphan_orders")), 1)

    def events_named(self, name):
        return [row for row in self.events() if row["event"] == name]

    def test_a_failed_warm_up_after_a_start_to_warm_up_again_starts_the_run_once_more(self):
        self.session.warmup_retry = True
        source = SimpleNamespace(_live=self.session, _live_symbol=SYMBOL)
        live_source._LiveConfigured._warming_failed(source, "WARMUP_NOT_ADJACENT", "the first live minute is late")
        self.assertTrue(self.session.rewarming and self.session.warmup_retried and self.session.stopping)
        self.assertFalse(self.session.failed or self.session.warmup_retry)
        [refused] = self.events_named("warmup_refused")
        self.assertEqual((refused["code"], refused["retry"]), ("WARMUP_NOT_ADJACENT", True))
        self.assertEqual([row["reason"] for row in self.events_named("stopping")], ["rewarming"])
        # A stop asked for meanwhile ends the run, and the warm-up's failure counts.
        (self.session.output / "STOP").write_text("")
        self.assertTrue(self.session.observe_stop_intent())
        self.assertTrue(self.session.failed)
        self.assertFalse(self.session.rewarming)
        # Negative control: the retry's own warm-up failing, or any start not after a rewarm, ends the run as before.
        again = live.Session(manifest(self.binding), self.session.output, "run", account_verified=True)
        live_source._LiveConfigured._warming_failed(SimpleNamespace(_live=again), "WARMUP_TIMEOUT", "late")
        self.assertTrue(again.failed and again.stopping)
        self.assertFalse(again.rewarming)
        self.assertEqual(self.events_named("warmup_refused")[-1]["retry"], False)
        self.assertEqual(self.events_named("stopping")[-1]["reason"], "warmup_failed")

    def test_a_start_that_retries_a_failed_warm_up_says_so_when_it_ends(self):
        self.session.rewarming = True
        live.start_ended(self.session)
        self.session.warmup_retried = True
        live.start_ended(self.session)
        self.assertEqual([row.get("retry") for row in self.events_named("rewarming")], [None, True])

    def test_a_stop_asked_for_while_a_start_rewarms_ends_the_run(self):
        live_connection.rewarm(self.session)
        (self.session.output / "STOP").write_text("")
        self.assertTrue(self.session.observe_stop_intent())
        self.assertFalse(self.session.rewarming)
        self.assertEqual([row["reason"] for row in self.events_named("stopping")], ["rewarming", "requested"])
        live.start_ended(self.session)
        self.assertEqual(self.events_named("rewarming"), [])

    def test_only_a_start_after_a_rewarm_that_was_not_itself_a_retry_may_retry_its_warm_up(self):
        path = self.session.output / "events.jsonl"

        def journal(*rows):
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            return live.warmup_retry(self.session.output)

        start = {"event": "preflight", "mode": "run"}
        self.assertTrue(journal(start, {"event": "rewarming", "mode": "run"}))
        self.assertTrue(journal(start, {"event": "rewarming", "retry": True}, start, {"event": "warmup"},
                                {"event": "rewarming", "mode": "run"}))  # a later gap after a good warm-up
        self.assertFalse(journal(start, {"event": "rewarming", "mode": "run"}, start,
                                 {"event": "rewarming", "mode": "run", "retry": True}))
        self.assertFalse(journal(start, {"event": "interrupted", "mode": "run"}))
        self.assertFalse(journal(start, {"event": "rewarming", "mode": "run"}, start, {"event": "interrupted"}))
        path.unlink()
        self.assertFalse(live.warmup_retry(self.session.output))

    def test_an_old_connection_is_renewed_only_while_flat_and_mid_minute(self):
        observer = mock.Mock()
        observer.cache = Cache()
        self.socket(SocketState.CONNECTED, "user")
        start = self.session.connection.connected["BINANCE user"]
        old = start + live_connection.RENEW_AFTER_SECONDS
        with mock.patch.object(live_connection.time, "gmtime", return_value=SimpleNamespace(tm_min=30, tm_sec=5)):
            live_connection.renew(self.session, observer, old)
        observer.reconnect_socket.assert_not_called()
        observer.cache = Cache(orders=[order("1")])
        with mock.patch.object(live_connection.time, "gmtime", return_value=SimpleNamespace(tm_min=0, tm_sec=30)):
            live_connection.renew(self.session, observer, old)
            observer.reconnect_socket.assert_not_called()
            observer.cache = Cache()
            live_connection.renew(self.session, observer, old)
            live_connection.renew(self.session, observer, old + 1)  # one attempt
        observer.reconnect_socket.assert_called_once()
        self.assertEqual(observer.reconnect_socket.call_args.args[1], "user")

    def test_a_held_run_renews_old_market_data_alone_mid_hour_while_only_exits_rest(self):
        market = live_connection.MARKET_ENDPOINT
        for endpoint in ("user", market, market + "-1"):
            self.socket(SocketState.CONNECTED, endpoint)
        old = max(self.session.connection.connected.values()) + live_connection.RENEW_AFTER_SECONDS

        def exit_order(status=OrderStatus.ACCEPTED, reduce_only=True):
            return SimpleNamespace(**dict(vars(order("1", status)), is_reduce_only=reduce_only))

        def renewed(orders, minute=10, second=20, positions=("position",)):
            observer = mock.Mock(cache=Cache(positions, orders))
            with mock.patch.object(live_connection.time, "gmtime", return_value=SimpleNamespace(tm_min=minute, tm_sec=second)):
                live_connection.renew(self.session, observer, old)
            return [call.args[1] for call in observer.reconnect_socket.call_args_list]

        for status in (OrderStatus.SUBMITTED, OrderStatus.PENDING_CANCEL, OrderStatus.PENDING_UPDATE, OrderStatus.INITIALIZED):
            self.assertEqual(renewed([exit_order(status)]), [], status)
        self.assertEqual(renewed([exit_order(), exit_order(reduce_only=False)]), [])  # an entry rests
        self.assertEqual(renewed([exit_order()], positions=()), [])  # flat with an exit left: as before
        for minute, second in ((9, 20), (50, 20), (59, 20), (0, 20), (10, 19), (10, 26)):
            self.assertEqual(renewed([exit_order()], minute, second), [], (minute, second))
        self.session.connection.suspect = True  # a comparison just disagreed
        self.assertEqual(renewed([exit_order()]), [])
        self.session.connection.suspect = False
        for reads in (self.session.refetch.reading, self.session.refetch.asked):  # a lost kline is on its way (#6704)
            reads["kline"] = None
            self.assertEqual(renewed([exit_order()]), [])
            reads.clear()
        self.assertEqual([renewed([exit_order()]), renewed([exit_order()], 49, 25), renewed([exit_order()])], [[market], [market + "-1"], []])
