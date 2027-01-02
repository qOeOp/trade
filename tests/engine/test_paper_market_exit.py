"""A source's native market exit reaches its entries that wait for their terms read (engine.paper_terms): Paper ends
them CANCELED and never sends them, whether the exit still runs or has ended, as a replay cancels the same entry; the
Paper strategy class in a native engine."""

import hashlib
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import mock

from nautilus_trader.model import OrderSide, Price, Quantity, TimeInForce
from nautilus_trader.trading import ExecutionAlgorithm, ExecutionAlgorithmConfig, Strategy

from engine import order_rules, paper_journal, paper_source, paper_terms, run
from engine import strategy as strategy_runtime
from engine.load import load_strategy
from tests.engine import test_fill_model as fixture
from tests.engine.test_paper_membership import FEB, JAN, MINUTE, SOURCE, Clocked

SOURCE += '''
    def on_start(self):
        self.denials, self.cancels, self.act, self.again = [], [], None, []

    def on_order_denied(self, event):
        self.denials.append(str(event.reason))

    def on_order_canceled(self, event):
        self.cancels.append((str(event.client_order_id), self.cache.order(event.client_order_id).status.name))
        if self.again:
            self.submit_order(self.again.pop())

    def on_bar(self, bar):
        act, self.act = self.act, None
        if act:
            act(self)
'''


class MarketExitTests(Clocked):
    def setUp(self):
        super().setUp()
        for registry in (order_rules.WARMING, strategy_runtime.DECLARED, strategy_runtime.BREACHES, paper_terms.QUEUE):
            registry.clear()
            self.addCleanup(registry.clear)
        path = self.root / "source.py"
        path.write_text(SOURCE)
        loaded = load_strategy(path, "Source", hashlib.sha256(SOURCE.encode()).hexdigest())
        self.answer: tuple = (None, [])  # engine.paper_terms.entries' for each entry
        inputs = paper_source.PaperInputs(str(fixture.INSTRUMENT_ID), JAN, "SOURCE-001",
                                          paper_source.Membership("AAAUSDT", [(JAN, FEB)], FEB, self.months), JAN, None, None,
                                          lambda ids: [self.answer] * len(ids))
        commander = Strategy(strategy_runtime.source_config(paper_terms.CANCELLER_ID))
        self.engine = self.enterContext(fixture.native_engine(commander))
        self.engine.add_exec_algorithm(ExecutionAlgorithm(ExecutionAlgorithmConfig(
            exec_algorithm_id=paper_terms.ENTRY_GATE)))
        self.enterContext(mock.patch.object(paper_terms, "CANCELLER", commander))
        self.source = run.configure_strategy(loaded, inputs, paper_source.paper_class)
        self.engine.add_strategy(self.source)
        order_rules.WARMING.discard("SOURCE-001")  # the runner's warm-up has ended
        self.now = JAN
        self.feed(self.now + 2 * MINUTE)
        self.source.subscribe_bars(fixture.BAR_TYPE)
        self.feed(self.now + MINUTE)

    def feed(self, until: int) -> None:
        self.engine.add_data([item for ts in range(self.now + MINUTE, until + 1, MINUTE) for item in fixture.minute(ts)])
        self.engine.run(None, until, None, True)
        self.engine.clear_data()
        self.now = until

    def on_next_bar(self, act) -> None:
        self.source.act = act
        self.feed(self.now + MINUTE)
        self.assertIsNone(self.source.act)

    @staticmethod
    def release() -> None:
        for item in paper_terms.QUEUE:
            item.reading.done.wait(5)
        paper_terms.release(paper_journal.journal, paper_journal.request_stop, stopping=False)

    def entry(self, kind: str, price: str = "100.50"):  # fills on the fixture's next bar
        arguments = (fixture.INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("0.010"), Price.from_str(price))
        return getattr(self.source.order_factory, kind)(*arguments)

    def exit_with_entry(self, kind: str, *, after: bool, price: str = "100.50"):
        """The orders' end after a bar on which the source submits an entry and exits; the entry's read is done while
        the exit runs, or `after` it has ended."""
        self.source.submit_order(self.entry("limit"))
        self.release()
        self.feed(self.now + MINUTE)
        [held] = self.engine.cache.positions_open()
        order = self.entry(kind, price)

        def act(source):
            source.submit_order(order)
            source.market_exit()
        self.on_next_bar(act)
        if after:
            self.feed(self.now + MINUTE)
        self.assertIs(self.source.is_exiting(), not after)
        self.release()
        self.feed(self.now + 2 * MINUTE)
        self.assertEqual(self.source.denials, [])
        self.assertEqual(self.source.cancels, [(str(order.client_order_id), "CANCELED")])
        self.assertEqual(self.engine.cache.positions_open(), [])
        self.assertIsNotNone(self.engine.cache.position(held.id))
        self.assertFalse(self.source.is_exiting())
        self.assertEqual(strategy_runtime.BREACHES, [])
        self.assertEqual(paper_terms.QUEUE, [])
        return self.engine.cache.order(order.client_order_id)

    def test_an_entry_read_while_the_exit_runs_or_after_it_is_not_sent(self):
        for kind, after in (("limit", False), ("limit", True), ("stop_market", False), ("stop_market", True)):
            with self.subTest(kind=kind, after=after):
                self.assertIsNone(self.exit_with_entry(kind, after=after).venue_order_id)
            self.doCleanups()
            self.setUp()

    def test_changed_terms_still_stop_the_run(self):
        self.addCleanup(paper_journal.STOP.clear)
        self.addCleanup(paper_journal.STOP_REASON.clear)
        self.answer = (None, ["price_increment: market 0.10, exchange 0.01"])

        def act(source):
            source.submit_order(self.entry("limit"))
            source.market_exit()
        self.on_next_bar(act)
        self.release()
        self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"])
        self.assertEqual([status for _, status in self.source.cancels], ["CANCELED"])

    def sent_at_once(self) -> None:
        """The source's entries go out without their terms read, as a replay sends them."""
        source = self.source
        source._paper_wait = lambda order, *args: super(paper_source._PaperConfigured, source).submit_order(order, *args)

    def test_an_entry_while_a_kline_is_missing_ends_cancelled_whether_it_was_so_when_submitted_or_since(self):
        """#6704: recorded before its own events, by which paper.compare tells it from an order submitted again."""
        kind = str(fixture.BAR_TYPE)
        for when in ("submitted", "since"):
            order = self.entry("limit")
            with self.subTest(when), mock.patch.object(paper_journal, "journal") as journal:
                with mock.patch.object(paper_source.paper_klines, "missing", lambda _: [kind] if when == "submitted" else []):
                    self.source.submit_order(order)
                for item in paper_terms.QUEUE:
                    item.reading.done.wait(5)
                paper_terms.release(paper_journal.journal, paper_journal.request_stop, stopping=False,
                                    missing=lambda: [] if when == "submitted" else [kind])
                found = [(call.args[0], call.kwargs.get("code") or call.kwargs.get("type")) for call in journal.call_args_list
                         if call.kwargs.get("client_order_id") == str(order.client_order_id)]
                self.assertEqual(found, [("entry_not_sent", "PAPER_KLINE_MISSING"), ("order", "OrderInitialized"), ("order", "OrderCanceled")])
                self.assertEqual((self.source.cancels[-1], self.source.denials), ((str(order.client_order_id), "CANCELED"), []))
        order = self.entry("limit")
        self.source.submit_order(order)
        self.release()
        self.feed(self.now + MINUTE)
        self.assertEqual(self.engine.cache.order(order.client_order_id).status.name, "FILLED")
        with mock.patch.object(paper_source.paper_klines, "missing", lambda _: [kind]):  # an exit goes on
            [held] = self.engine.cache.positions_open()
            self.source.close_position(held)
        self.feed(self.now + 2 * MINUTE)
        self.assertEqual(self.engine.cache.positions_open(), [])

    def test_a_source_that_submits_again_as_its_entry_ends_does_so_once_a_release(self):
        """#6704: an entry submitted while a kline is missing has no read to wait for, so one release would never end."""
        again = [self.entry("limit") for _ in range(3)]
        with mock.patch.object(type(self.source), "on_order_canceled", lambda source, _: again and source.submit_order(again.pop()), create=True), \
                mock.patch.object(paper_source.paper_klines, "missing", lambda _: ["a kline"]):
            self.source.submit_order(self.entry("limit"))
            for left in (2, 1, 0):
                self.release()
                self.assertEqual((len(again), len(paper_terms.QUEUE)), (left, 1))

    def test_a_replay_cancels_the_same_entry(self):
        self.sent_at_once()
        self.exit_with_entry("limit", after=False, price="90.00")  # resting: a marketable one fills before the exit

    def test_an_entry_whose_read_failed_ends_cancelled_and_the_next_is_sent(self):
        """#6748: its source hears it, and an entry it submits from that callback waits for a read of its own."""
        self.answer = ("Binance's terms were not read (HTTPError: 429)", None)
        orders = [self.entry("limit"), self.entry("limit"), self.entry("limit")]
        self.source.again = orders[1:2]
        self.on_next_bar(lambda source: source.submit_order(orders[0]))
        self.release()
        self.assertEqual([item.order for item in paper_terms.QUEUE], orders[1:2])
        self.release()
        self.answer = (None, [])
        self.on_next_bar(lambda source: source.submit_order(orders[2]))
        self.release()
        self.feed(self.now + MINUTE)
        self.assertEqual([self.engine.cache.order(order.client_order_id).status.name for order in orders],
                         ["CANCELED", "CANCELED", "FILLED"])
        self.assertEqual(self.source.cancels, [(str(order.client_order_id), "CANCELED") for order in orders[:2]])
        # By this order paper.compare tells an entry given up from an order submitted again.
        first = [line.get("code") or line.get("type") for kind, line in self.lines
                 if kind in ("order", "entry_not_sent") and line["client_order_id"] == str(orders[0].client_order_id)]
        self.assertEqual(first, ["PAPER_TERMS_UNREAD", "OrderInitialized", "OrderCanceled"])
        submitted = [line["client_order_id"] for kind, line in self.lines if kind == "order" and line["type"] == "OrderSubmitted"]
        self.assertEqual(submitted, [str(orders[2].client_order_id)])
        self.assertEqual((self.source.denials, strategy_runtime.BREACHES, strategy_runtime.FAILURES), ([], [], []))
        self.assertEqual((paper_journal.STOP.is_set(), paper_terms.QUEUE), (False, []))

    def test_a_source_that_waits_for_its_entrys_end_enters_again_whatever_withheld_it(self):
        """#6814: every entry the run gives up while it goes on ends for its source; the first two were only journalled."""
        halted = ("not an active USDT-margined perpetual (status BREAK)", [])
        for code, answer, at in (("PAPER_NOT_A_MEMBER", (None, []), FEB + MINUTE),  # February's file has not come
                                 ("PAPER_INSTRUMENT", halted, None), ("PAPER_NOT_A_MEMBER", (paper_terms.SCHEDULED, []), None),
                                 ("PAPER_TERMS_UNREAD", ("no answer", None), None), ("TERMS_CHANGED", ("a finer tick", ["price_increment"]), None), ("PAPER_KLINE_MISSING", (None, []), None)):
            with self.subTest(code=code, answer=answer):
                tried = []

                def act(source):
                    if len(source.cancels) == len(tried):  # its last entry has ended
                        tried.append(self.entry("limit"))
                        source.submit_order(tried[-1])
                self.answer = answer
                with mock.patch.object(paper_source, "NOW", lambda at=at: at or self.now), \
                        mock.patch.object(paper_source.paper_klines, "missing", lambda _: ["a kline"] * (code == "PAPER_KLINE_MISSING")):
                    self.on_next_bar(act)
                    self.assertEqual(self.source.cancels, [])  # not in the source's own call
                    self.release()
                self.answer = (None, [])
                self.on_next_bar(act)
                self.release()
                self.feed(self.now + MINUTE)
                self.assertEqual([self.engine.cache.order(order.client_order_id).status.name for order in tried], ["CANCELED", "FILLED"])
                self.assertEqual([line.get("code") or line["type"] for kind, line in self.lines if kind in ("order", "entry_not_sent")
                                  and line["client_order_id"] == str(tried[0].client_order_id)], [code, "OrderInitialized", "OrderCanceled"])
                self.assertEqual((self.source.denials, strategy_runtime.BREACHES, strategy_runtime.FAILURES), ([], [], []))
            self.doCleanups()
            self.setUp()

    def test_an_entry_given_up_past_the_contracts_delisting_leaves_no_order_event(self):
        """The audit takes none from the delisting on (engine.audit.lifecycle_findings), and the runner's next read comes later."""
        def submitted(source):
            source.submit_order(order)
            if canceled:
                source.cancel_order(order.client_order_id)
        for due, events, canceled in ((self.now // 10**6, 0, False), (self.now // 10**6, 0, True),
                                      (self.now // 10**6 + 86_400_000, 2, False), (self.now // 10**6 + 86_400_000, 2, True)):
            order = self.entry("limit")
            self.source._runner_membership.listed({"status": "TRADING", "contractType": "PERPETUAL", "deliveryDate": due})
            with self.subTest(due=due, canceled=canceled), mock.patch.object(paper_terms.time, "time_ns", lambda: self.now):
                self.on_next_bar(submitted)
                self.release()
                found = [kind for kind, line in self.lines if line.get("client_order_id") == str(order.client_order_id)]
                self.assertEqual(found, ["entry_not_sent"] + ["order"] * events)

    def test_a_second_exit_is_ignored_and_hides_no_denial(self):
        order = self.entry("limit")

        def act(source):
            source.market_exit()
            source.submit_order(order)
            source.market_exit()
        self.on_next_bar(act)
        self.release()
        self.assertEqual((self.source.denials, self.source.cancels), (["MARKET_EXIT_IN_PROGRESS"], []))

    def entry_during_exit(self, *, after: bool, waiting: bool = True, tags: list[str] | None = None):
        """The end of an entry the source submits during its exit of a held position; its read, if any, is done while
        the exit runs, or `after` it has ended."""
        self.source.submit_order(self.entry("limit"))
        self.release()
        self.feed(self.now + MINUTE)
        self.assertEqual(len(self.engine.cache.positions_open()), 1)
        if not waiting:
            self.sent_at_once()
        order = self.source.order_factory.limit(fixture.INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("0.010"),
                                                Price.from_str("100.50"), tags=tags)

        def act(source):
            source.market_exit()
            source.submit_order(order)
        self.on_next_bar(act)
        if after:
            self.feed(self.now + MINUTE)
        self.assertIs(self.source.is_exiting(), not after)
        self.release()
        self.feed(self.now + 2 * MINUTE)
        self.assertFalse(self.source.is_exiting())
        self.assertEqual((strategy_runtime.BREACHES, paper_terms.QUEUE), ([], []))
        found = self.engine.cache.order(order.client_order_id)
        return found.status.name, self.source.denials

    def test_an_entry_during_the_exit_is_denied_as_a_replay_denies_it(self):
        for after, waiting in ((True, True), (False, True), (False, False)):
            with self.subTest(after=after, waiting=waiting):
                self.assertEqual(self.entry_during_exit(after=after, waiting=waiting),
                                 ("DENIED", ["MARKET_EXIT_IN_PROGRESS"]))
            self.doCleanups()
            self.setUp()

    def test_changed_terms_still_refuse_an_entry_the_exit_does_not_deny(self):
        """Nautilus sends an entry with its exit's tag, so that one still waits for its terms read."""
        self.addCleanup(paper_journal.STOP.clear)
        self.addCleanup(paper_journal.STOP_REASON.clear)
        self.source.submit_order(self.entry("limit"))
        self.release()
        self.feed(self.now + MINUTE)
        self.answer = (None, ["price_increment: market 0.10, exchange 0.01"])
        order = self.source.order_factory.limit(fixture.INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("0.010"),
                                                Price.from_str("100.50"), tags=[order_rules.MARKET_EXIT_TAG])

        def act(source):
            source.market_exit()
            source.submit_order(order)
        self.on_next_bar(act)
        self.release()
        self.feed(self.now + MINUTE)
        self.assertEqual(paper_journal.STOP_REASON, ["TERMS_CHANGED"])
        self.assertIsNone(self.engine.cache.order(order.client_order_id))

    def test_a_failed_read_of_an_order_submitted_again_leaves_the_resting_one(self):
        resting = self.entry("limit", "90.00")
        for answer in ((None, []), ("Binance's terms were not read (HTTPError: 429)", None)):
            self.answer = answer
            self.on_next_bar(lambda source: source.submit_order(resting))
            self.release()
        self.feed(self.now + MINUTE)
        self.assertEqual((self.engine.cache.order(resting.client_order_id).status.name, self.source.cancels), ("ACCEPTED", []))

    def test_a_sources_own_is_exiting_is_not_the_native_flag(self):
        for own in (lambda _: True, False):
            with self.subTest(own), mock.patch.object(type(self.source), "is_exiting", own):
                order = self.entry("limit")
                self.on_next_bar(lambda source, order=order: source.submit_order(order))
                self.assertEqual([item.order for item in paper_terms.QUEUE], [order])
                self.release()

    def test_a_cancel_of_another_instances_waiting_entry_breaks_the_order_rules(self):
        """#3659: the native cache does not hold it, so the native cancel raised RuntimeError."""
        other = self.entry("limit")
        for command in (lambda source: source.cancel_order(other.client_order_id),
                        lambda source: source.cancel_orders(iter([other.client_order_id]))):
            paper_terms.queue(lambda ids: [(None, [])] * len(ids), "BBBUSDT-PERP.BINANCE", other, mock.Mock(), mock.Mock())
            self.on_next_bar(command)
            self.assertEqual([code for code, _ in strategy_runtime.BREACHES], [order_rules.CODE])
            self.assertEqual([item.canceled for item in paper_terms.QUEUE], [False])
            self.release()
            strategy_runtime.BREACHES.clear()

    def test_a_replay_sends_an_entry_with_the_exits_tag(self):
        self.assertEqual(self.entry_during_exit(after=False, waiting=False, tags=[order_rules.MARKET_EXIT_TAG]),
                         ("FILLED", []))

    def test_a_refused_recovery_exits_nothing(self):
        self.source.submit_order(self.entry("limit"))
        self.release()
        self.feed(self.now + MINUTE)
        waiting, resting = self.entry("limit"), self.entry("limit", "90.00")
        self.source.submit_order(resting)
        self.release()
        self.feed(self.now + MINUTE)
        self.source.submit_order(waiting)
        session = SimpleNamespace(command=mock.Mock(return_value="an order cannot wait for T"), callback=nullcontext,
                                  ended=frozenset())
        with mock.patch.object(paper_journal, "SESSION", session):
            self.on_next_bar(lambda source: source.market_exit())
            self.feed(self.now + 2 * MINUTE)
        session.command.assert_called_once_with("exit")
        self.assertFalse(self.source.is_exiting())
        self.assertEqual(len(self.engine.cache.positions_open()), 1)
        self.assertEqual([order.client_order_id for order in self.engine.cache.orders_open()],
                         [resting.client_order_id])
        self.assertEqual([item.canceled for item in paper_terms.QUEUE], [False])
        # The same call without the refusal exits (control).
        session.command.return_value = None
        with mock.patch.object(paper_journal, "SESSION", session):
            self.on_next_bar(lambda source: source.market_exit())
            self.release()
            self.feed(self.now + 2 * MINUTE)
        self.assertEqual((self.engine.cache.positions_open(), self.engine.cache.orders_open()), ([], []))

    def test_no_order_goes_out_during_the_warm_up(self):
        """#3650, #3820, #3825: a recovering source runs its history callbacks and on_load before the recovery is
        checked; with no back-fill pending (the session passes them) its market exit and close went past submit_order
        and broke rule 8, and its entry waited unchecked and was sent once the gate lifted before the read's release."""
        self.source.submit_order(self.entry("limit"))
        self.release()
        self.feed(self.now + MINUTE)
        [held] = self.engine.cache.positions_open()
        resting = self.entry("limit", "90.00")
        self.source.submit_order(resting)
        self.release()
        self.feed(self.now + MINUTE)
        session = SimpleNamespace(command=mock.Mock(return_value=None), ended=frozenset(),
                                  submitted=mock.Mock(return_value=False), callback=nullcontext)
        for name, command in (("exit", lambda source: source.market_exit()),
                              ("close", lambda source: source.close_position(held)),
                              ("entry", lambda source: source.submit_order(self.entry("limit"))),):
            with self.subTest(name), mock.patch.object(paper_journal, "SESSION", session):
                order_rules.WARMING.add("SOURCE-001")
                self.on_next_bar(command)
                order_rules.WARMING.discard("SOURCE-001")  # lifted before a waiting entry's release
                self.release()
                self.feed(self.now + 2 * MINUTE)
                self.assertEqual([code for code, _ in strategy_runtime.BREACHES], [order_rules.CODE])
                self.assertFalse(self.source.is_exiting())
                self.assertEqual(self.engine.cache.positions_open(), [held])
                self.assertEqual([order.client_order_id for order in self.engine.cache.orders_open()],
                                 [resting.client_order_id])
                strategy_runtime.BREACHES.clear()

    def test_a_gtd_entry_counts_its_lead_from_its_submit_not_its_read(self):
        """#3658: an entry with GTD_LEAD_NS left when the source submits it keeps the rule after waiting a minute for
        its read, sent or cancelled while it waits; one with a second less is refused at its submit, as in a replay."""
        for lead, cancel, breaches, status in (
                (order_rules.GTD_LEAD_NS, False, [], "ACCEPTED"),
                (order_rules.GTD_LEAD_NS, True, [], "CANCELED"),
                (order_rules.GTD_LEAD_NS - 1_000_000_000, False, [order_rules.CODE], None)):
            with self.subTest(lead=lead, cancel=cancel):
                orders = []

                def act(source, lead=lead, cancel=cancel):
                    orders.append(source.order_factory.limit(
                        fixture.INSTRUMENT_ID, OrderSide.BUY, Quantity.from_str("0.010"), Price.from_str("90.00"),
                        time_in_force=TimeInForce.GTD, expire_time=source.clock.timestamp_ns() + lead))
                    source.submit_order(orders[0])
                    if cancel:
                        source.cancel_order(orders[0].client_order_id)
                self.on_next_bar(act)
                self.feed(self.now + MINUTE)  # the read takes a minute
                self.release()
                self.feed(self.now + MINUTE)
                self.assertEqual([code for code, _ in strategy_runtime.BREACHES], breaches)
                self.assertEqual(strategy_runtime.FAILURES, [])
                found = self.engine.cache.order(orders[0].client_order_id)
                self.assertEqual(found and found.status.name, status)
            self.doCleanups()
            self.setUp()
