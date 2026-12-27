"""A checkpoint cannot turn pending callbacks, hooks or native orders into an empty account."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import gc
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from nautilus_trader.common import Cache
from nautilus_trader.model import (ContingencyType, OrderSide, OrderStatus, OrderType, Price, TimeInForce,
                                   TriggerType)
from nautilus_trader.trading import Strategy

from engine import strategy as strategy_runtime
from engine import paper_checkpoint as checkpoint
from engine.cadence import Cadence, drop_settlements
from engine.config import METRICS_RHYTHMS, MINUTE_NS
from engine import feed, klines, paper_session, protection, rest_pace
from engine.paper_session import Session
from tests.engine.helpers import open_interest, order_indexes
from tests.helpers import refused


class Hooks(Strategy):
    PAPER_RECOVERY = 1

    def on_save(self):
        return {"phase": b"1"}

    def on_load(self, state):
        pass


class Empty(Strategy):
    PAPER_RECOVERY = 1


IID = "BTCUSDT-PERP.BINANCE"
T = 1_767_225_600_000_000_000  # a recovery's T, a whole minute
LAST = T - 4 * MINUTE_NS - 1_000_000  # the journal's last bar closed four minutes before T


def order(kind="STOP_MARKET", status="ACCEPTED", side="SELL", trigger="99000.0", price="99000.0", tif="GTC",
          expire_time=None, trigger_type="DEFAULT", is_closed=False, **fields):
    """A cached order as the checkpoint and the recovery check read it."""
    return SimpleNamespace(**{
        "client_order_id": "O-1", "instrument_id": IID, "order_type": getattr(OrderType, kind),
        "status": getattr(OrderStatus, status), "side": getattr(OrderSide, side), "trigger_price": Price.from_str(trigger),
        "price": Price.from_str(price), "time_in_force": getattr(TimeInForce, tif), "expire_time": expire_time,
        "trigger_type": getattr(TriggerType, trigger_type), "is_closed": is_closed, "is_emulated": False,
        "emulation_trigger": None, "contingency_type": None, "parent_order_id": None, "linked_order_ids": None,
        **fields})


def trailing(kind="TRAILING_STOP_MARKET", side="SELL", activation="101000.0", is_activated=False, **fields):
    """A trailing stop as the cut reads it from the native cache: `is_activated` is rc7's matching engine's."""
    return order(kind=kind, side=side, activation_price=None if activation is None else Price.from_str(activation),
                 is_activated=is_activated, **fields)


def minutes(*ranges: tuple[str, str]) -> list:
    """The interruption's one-minute bars after LAST, (low, high) each, closing a minute apart up to T."""
    return [SimpleNamespace(ts_event=LAST + (index + 1) * MINUTE_NS, low=Price.from_str(low), high=Price.from_str(high))
            for index, (low, high) in enumerate(ranges)]


QUIET = minutes(*[("99500.0", "100500.0")] * 4)


class SessionTests(unittest.TestCase):
    def session(self, cls=Hooks, saved=None, warm_at=2):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        backend = SimpleNamespace(output=root, root=root / "recovery", snapshot=mock.Mock(return_value={}),
                                  accounts=lambda: {"SANDBOX-001": object()})
        (root / "events.jsonl").write_bytes(b"")
        backend.root.mkdir()
        loaded = SimpleNamespace(strategy_class=cls, warmup=())
        result = Session(backend, mock.Mock(), loaded, saved, 1, 2, warm_at)
        result.account = mock.Mock()
        result.ready = True
        self.addCleanup(strategy_runtime.clear_failures)
        return result

    def strategy(self):
        return SimpleNamespace(_paper_held=[], _paper_subscription_changes=False, _paper_user_timers=False,
                               _runner_klines={"bars": {"BTC-1-MINUTE-LAST-EXTERNAL"}, "flows": set()}, clock=SimpleNamespace(timer_names=list),
                               _runner_owed=lambda now: [],
                               save=lambda: {"phase": b"1"},
                               _paper_cadence={})

    def test_the_protocol_is_what_python_resolves_not_what_the_text_says_first(self):
        """declares_recovery is the runner's verdict the `started` line carries (user 2026-11-18): the last assignment
        wins, a computed value counts, and hooks bound by assignment or from a base count."""
        class Reassigned(Hooks):
            PAPER_RECOVERY = 0
            PAPER_RECOVERY = 1  # noqa: PIE794

        class Computed(Hooks):
            PAPER_RECOVERY = int("1")

        class Bound(Strategy):
            PAPER_RECOVERY = 1
            on_save = Hooks.on_save
            on_load = Hooks.on_load

        class Undone(Hooks):
            PAPER_RECOVERY = 1
            PAPER_RECOVERY = 0  # noqa: PIE794

        for cls, expected in ((Reassigned, True), (Computed, True), (Bound, True), (Undone, False), (Empty, False)):
            with self.subTest(cls=cls.__name__):
                self.assertIs(paper_session.declares_recovery(cls), expected)
                session = self.session(cls)
                self.assertEqual((session.declared, session.supported), (expected, expected))

    def test_a_pause_waits_out_a_minutes_close_until_its_bars_and_marks_came(self):
        """#6637. Close 10: from a second before it until both contracts have its bar and a MARK after it."""
        session, second, ms = self.session(warm_at=5 * MINUTE_NS), 10**9, 10**6
        close = 10 * MINUTE_NS
        both = {"BTC": close - ms, "ETH": close - ms}
        marks = {"BTC": (close + second, None), "ETH": (close, None)}
        session.ended = frozenset({"GONE"})
        due = {"BTC": SimpleNamespace(next_funding_ns=close)}
        for name, now, bars, seen, expected, *cadence in (
                ("just before the close", close - second, {}, {}, True),
                ("earlier, nothing came", close - second - 1, {}, {}, False),
                ("no bar yet", close, {**both, "BTC": close - MINUTE_NS - ms}, marks, True),
                ("no mark yet", close + second, both, {**marks, "ETH": (close - 1, None)}, True),
                ("all came", close + second, both, marks, False),
                ("its feed stalled a minute ago", close + second, {**both, "ETH": close - 2 * MINUTE_NS - ms}, marks, False),
                ("delisted", close + second, {**both, "GONE": close - MINUTE_NS - ms}, marks, False),
                ("the settlement at the close not passed yet", close + second, both, marks, True, due),
                ("the next one an hour ahead", close + second, both, marks, False, {
                    "BTC": SimpleNamespace(next_funding_ns=close + 60 * MINUTE_NS)}),
                ("the first close of a start", 6 * MINUTE_NS, {}, {}, True)):
            with self.subTest(name):
                session.recorder = SimpleNamespace(instrument_ids=["BTC", "ETH", "GONE"], last_bar=bars, marks=seen,
                                                   cadence=dict(*cadence))
                self.assertIs(session.arriving(now), expected)

    def test_an_error_from_the_native_cache_defers_the_cut_and_never_escapes_the_timer(self):
        """A killed cache child gives RuntimeError: broken pipe. Out of the timer callback it stopped rc7's dispatch for
        good (finding 20261114-34); it is a deferred cut, logged once it has lasted DEFER_SHOWN_S, once per message."""
        session = self.session()
        (session.backend.root / "dirty").write_bytes(b"")
        session.backend.snapshot.side_effect = RuntimeError("broken pipe")
        clock = [0.0]
        self.enterContext(mock.patch.object(paper_session.time, "monotonic", lambda: clock[0]))  # cuts that take no time
        with mock.patch("builtins.print") as shown:
            session.try_cut(None)
            clock[0] = paper_session.DEFER_SHOWN_S
            session.try_cut(None)
            session.try_cut(None)
            self.assertEqual(session.error, "PAPER_RECOVERY_UNAVAILABLE: the native checkpoint failed: "
                                            "RuntimeError: broken pipe")
            shown.assert_called_once()
            session.backend.snapshot.side_effect = None
            session.try_cut(None)
        self.assertIsNone(session.error, "a cut that succeeds again clears the deferral")
        self.assertEqual(shown.call_args.args[0], "Paper checkpoint written after waiting 60 s.")

    def test_a_deferral_reads_as_a_plain_sentence_naming_the_contract(self):
        """#5167: a running cut waiting on a partial fill says which contract's order, and that waiting is normal."""
        found = str(checkpoint.fail("an order cannot be restored from the checkpoint: "
                                    + paper_session.unrestorable(order(kind="LIMIT", status="PARTIALLY_FILLED"))))
        self.assertEqual(paper_session.deferral(found, 61.4),
                         f"Paper checkpoint not written yet after 61 s: an order cannot be restored from the checkpoint: "
                         f"the {IID} order O-1 is partially filled. This is normal while it is in progress; the run "
                         f"keeps trading and the checkpoint is written once it finishes.")
        self.assertIn("normal", paper_session.deferral(str(checkpoint.fail("a strategy callback or timer remains pending")), 61))
        for fault in ("the native checkpoint failed: RuntimeError: broken pipe",  # faults are not called normal
                      "native cache readback differs from the owner; the checkpoint stays dirty",
                      "an order cannot be restored from the checkpoint: "
                      + str(paper_session.unrestorable(order(is_emulated=True)))):
            self.assertNotIn("normal", paper_session.deferral(str(checkpoint.fail(fault)), 61), fault)
        self.assertTrue(paper_session.deferral(found, None).startswith("The final Paper checkpoint could not be written"))

    def test_a_deferral_the_next_attempt_clears_is_not_logged(self):
        """#5037: a callback still pending at the first attempt after a minute bar, published by the next, put one
        identical line a minute in the runner log; the deferral is still the final cut's reason while it lasts."""
        session = self.session()
        (session.backend.root / "dirty").write_bytes(b"")
        clock = [0.0]
        self.enterContext(mock.patch.object(paper_session.time, "monotonic", lambda: clock[0]))
        with mock.patch("builtins.print") as shown:
            for minute in range(3):
                clock[0] = minute * 60.0
                session.backend.snapshot.side_effect = RuntimeError("pending")
                session.try_cut(None)
                self.assertIn("pending", session.error)
                clock[0] += 1
                session.backend.snapshot.side_effect = None
                session.try_cut(None)
                self.assertIsNone(session.error)
        shown.assert_not_called()

    def test_a_running_cut_takes_at_most_its_share_of_the_loop(self):
        """#4782: a cut that took d seconds is tried again d * (CUT_SHARE - 1) seconds after it ended; the pause's
        final cut is never put off."""
        session = self.session()
        (session.backend.root / "dirty").write_bytes(b"")
        session.backend.snapshot.side_effect = RuntimeError("broken pipe")
        clock = iter([100.0, 102.0, 110.0, 117.9])
        with mock.patch.object(paper_session.time, "monotonic", lambda: next(clock)), mock.patch("builtins.print"):
            session.try_cut(None)  # 100 -> 102: the next not before 120
            session.try_cut(None)  # 110: put off
            session.try_cut(None)  # 117.9: put off
            self.assertEqual(session.backend.snapshot.call_count, 1)
            session.final_cut(None, False)
        self.assertEqual(session.backend.snapshot.call_count, 2)
        self.assertEqual(session.next_cut, 120.0)

    def test_a_signals_pause_that_publishes_no_checkpoint_journals_why(self):
        """#4161: the daemon seals a pause without a clean checkpoint; its seal reads the refusal (REFUSED:<code>):
        a source timer at the pause, a refused recovery's latched reason, or a run that had not started its sources.
        A published cut journals nothing, and any other stop journalled its own refusal."""
        timer = "the pause had a source timer; no timer state was checkpointed"
        touched = "the BTC minutes of the interruption touched order O-1"
        unstarted = "the pause came before the run started its sources; no checkpoint was published"
        for ready, latched, signal, reason in ((True, None, True, "PAPER_RECOVERY_UNAVAILABLE: " + timer),
                                               (False, touched, True, touched), (False, None, True, unstarted),
                                               (True, None, False, None)):
            with self.subTest(ready=ready, latched=latched, signal=signal):
                session = self.session()
                (session.backend.root / "dirty").write_bytes(b"")
                session.ready, session.refused, session.pause_error = ready, latched, timer
                with mock.patch("builtins.print"):
                    session.final_cut(None, signal)
                self.assertEqual(session.journal.write.call_args_list, [
                    mock.call("refusal", code="PAPER_RECOVERY_UNAVAILABLE", reason=reason)] if reason else [])
        session = self.session()
        (session.backend.root / "dirty").write_bytes(b"")

        def publish(cache, state):  # what NativeCache.snapshot leaves: a complete cut, no dirty marker
            (session.backend.root / "dirty").unlink()
            return {}
        session.backend.snapshot.side_effect = publish
        with mock.patch.dict(strategy_runtime.STRATEGIES, clear=True):
            session.final_cut(None, True)
        session.journal.write.assert_not_called()

    def test_a_deferred_cut_leaves_no_cycle_holding_the_owners_cache(self):
        """rc7's PyCache may only be freed on the thread that made it. A deferred cut that kept its exception left a
        cycle holding `cache`, and a collection on the native cache's I/O thread printed one "PyCache is unsendable"
        traceback per deferred cut (finding 20261115-03)."""
        session = self.session()
        (session.backend.root / "dirty").write_bytes(b"")
        io = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(io.shutdown)

        def refuse():
            raise checkpoint.fail("native cache readback differs from the owner; the checkpoint stays dirty")
        # A plain function: a Mock would keep every `cache` alive in its call list.
        session.backend.snapshot = lambda cache, state: io.submit(refuse).result()
        dropped: list = []
        gc.disable()
        self.addCleanup(gc.enable)
        gc.collect()
        with mock.patch.object(sys, "unraisablehook", dropped.append), mock.patch("builtins.print"), \
                mock.patch.dict(strategy_runtime.STRATEGIES, clear=True):
            for _ in range(3):
                session.try_cut(Cache())  # a new PyCache per call, as an actor's `self.cache` gives
            io.submit(gc.collect).result()
        self.assertEqual([str(item.exc_value) for item in dropped], [])
        self.assertIn("readback differs", session.error)

    def test_a_marker_the_disk_refuses_is_the_journals_failure_and_the_callback_still_runs(self):
        session = self.session()
        ran = []
        with mock.patch.object(checkpoint, "dirty", side_effect=OSError(28, "No space left on device")):
            with session.callback():
                ran.append(session.depth)
        self.assertEqual(ran, [1])
        session.journal.fail.assert_called_once()
        self.assertEqual(session.depth, 0)

    def test_a_callback_or_runtime_failure_refuses_without_publishing(self):
        session = self.session()
        with session.callback():
            with self.assertRaises(checkpoint.Refusal):
                session.cut()
        strategy_runtime.FAILURES.append({"stage": "on_bar"})
        with self.assertRaises(checkpoint.Refusal):
            session.cut()
        session.backend.snapshot.assert_not_called()
        self.assertTrue((session.backend.root / "dirty").is_file())

    def test_a_checkpoint_holds_the_working_orders_the_sandbox_restores_and_defers_for_any_other(self):
        """docs/plans/paper-recovery-open-orders-20261117.zh.md: an accepted order (a triggered STOP_LIMIT too) is
        restored by the Sandbox's start as it was, a trailing stop only while it is not activated (user decision
        2026-11-18); one in flight, emulated, contingent or linked, an activated trailing stop, a partial fill or
        another triggered order is not, and defers the cut."""
        restorable = (order(), order(kind="LIMIT", price="98000.0"), order(kind="STOP_LIMIT", status="TRIGGERED"),
                      order(kind="LIMIT_IF_TOUCHED"), order(kind="MARKET_IF_TOUCHED"),
                      order(trigger_type="MARK_PRICE"), order(kind="MARKET_IF_TOUCHED", trigger_type="MARK_PRICE"),
                      trailing(), trailing(kind="TRAILING_STOP_LIMIT", side="BUY", activation="99000.0"),
                      trailing(trigger_type="MARK_PRICE"), order(is_closed=True, status="CANCELED"))
        unrestorable = {"INITIALIZED": order(status="INITIALIZED"), "SUBMITTED": order(status="SUBMITTED"),
                        "PENDING_UPDATE": order(status="PENDING_UPDATE"),
                        "PENDING_CANCEL": order(status="PENDING_CANCEL"),
                        "PARTIALLY_FILLED": order(kind="LIMIT", status="PARTIALLY_FILLED"),
                        "triggered LIMIT_IF_TOUCHED": order(kind="LIMIT_IF_TOUCHED", status="TRIGGERED"),
                        "emulated": order(is_emulated=True),
                        "OTO": order(contingency_type=ContingencyType.OTO),
                        "parent": order(parent_order_id="O-0"), "linked": order(linked_order_ids=["O-2"]),
                        "activated trailing": trailing(is_activated=True),
                        "activated trailing limit": trailing(kind="TRAILING_STOP_LIMIT", is_activated=True),
                        "triggered trailing limit": trailing(kind="TRAILING_STOP_LIMIT", status="TRIGGERED"),
                        # What the recovery's check could not decide (touched) defers the cut instead.
                        "trailing without an activation price": trailing(activation=None),
                        "BID_ASK trigger": order(trigger_type="BID_ASK"),
                        "trailing on BID_ASK": trailing(trigger_type="BID_ASK"),
                        "MARKET_IF_TOUCHED on BID_ASK": order(kind="MARKET_IF_TOUCHED", trigger_type="BID_ASK")}
        strategy = self.strategy()
        for name, found in (("restorable", restorable), *((key, (value,)) for key, value in unrestorable.items())):
            with self.subTest(name), mock.patch.dict(strategy_runtime.STRATEGIES, {"BTC": strategy}, clear=True):
                session = self.session()
                cache = SimpleNamespace(orders=lambda found=found: list(found), **order_indexes(lambda found=found: list(found)))
                if name == "restorable":
                    session.cut(cache)
                    session.backend.snapshot.assert_called_once()
                    session.before_stop(cache)
                    self.assertIsNone(session.pause_error)
                else:
                    with self.assertRaises(checkpoint.Refusal):
                        session.cut(cache)
                    session.backend.snapshot.assert_not_called()
                    session.before_stop(cache)
                    self.assertIn("cannot be restored", session.pause_error)

    def test_a_held_callback_or_a_source_timer_pending_or_already_fired_refuses(self):
        session = self.session()
        for name, held, timers, fired in (("held callback", [object()], [], False), ("timer", [], ["a-user-timer"], False),
                                          ("fired timer", [], [], True)):  # restoring cannot recreate its start
            strategy = self.strategy()
            strategy._paper_held, strategy._paper_user_timers = held, fired
            strategy.clock.timer_names = lambda timers=timers: timers
            with self.subTest(name), mock.patch.dict(strategy_runtime.STRATEGIES, {"BTC": strategy}, clear=True):
                caught = refused(session.cut, SimpleNamespace(orders=list, **order_indexes(list)), error=checkpoint.Refusal)
                self.assertIn("timers outside" if fired else "remains pending", str(caught))
        session.backend.snapshot.assert_not_called()

    def test_a_cut_needs_the_minutes_the_declared_klines_and_no_refused_subscription(self):
        session, minutes = self.session(), "BTC-1-MINUTE-LAST-EXTERNAL"
        # The runner stops a source that asked for what no run serves at the next tick; what it asked for is on no record.
        for name, bars, breaches, reason in (("no minutes", set(), [], "fixed subscriptions"),
                                             ("another period", {minutes, "BTC-5-MINUTE-LAST-EXTERNAL"}, [], "fixed subscriptions"),
                                             ("quotes", {minutes}, [("SUBSCRIPTION_OUTSIDE_CONTRACT", "quotes")],
                                              "no consistent checkpoint")):
            strategy = self.strategy()
            strategy._runner_klines["bars"] = bars
            with self.subTest(name), mock.patch.dict(strategy_runtime.STRATEGIES, {"BTC": strategy}, clear=True), \
                    mock.patch.object(strategy_runtime, "BREACHES", breaches):
                caught = refused(session.cut, SimpleNamespace(orders=list, **order_indexes(list)), error=checkpoint.Refusal)
                self.assertIn(reason, str(caught))
        session.backend.snapshot.assert_not_called()

    def test_both_id_counters_and_cadence_share_the_native_marker(self):
        session = self.session()
        strategy = self.strategy()
        strategy._paper_cadence = {IID: Cadence(mark_minute=12, next_funding_ns=30), "ETH": Cadence(mark_minute=13)}
        closed = [SimpleNamespace(is_closed=True)]
        cache = SimpleNamespace(orders=lambda: list(closed), **order_indexes(lambda: list(closed)))
        with mock.patch.dict(strategy_runtime.STRATEGIES, {"BTC": strategy}, clear=True):
            session.cut(cache)
        session.journal.sync.assert_called_once()
        source = session.backend.snapshot.call_args.args[1]["sources"]["BTC"]
        self.assertEqual(source, {"state": {"phase": "MQ=="},
                                  "cadence": {IID: {"mark_minute": 12, "next_funding_ns": 30},
                                              "ETH": {"mark_minute": 13, "next_funding_ns": None}}})
        restored, strategy.load = self.session(saved={"cut_ns": 1, "sources": {"BTC": source}}), mock.Mock()
        before, strategy._paper_cadence = strategy._paper_cadence, {}
        restored.restore_source(strategy, "BTC")
        self.assertEqual(strategy._paper_cadence, before)

    def test_native_stop_cannot_hide_a_source_timer_or_cancelled_order(self):
        for orders, timers in (([order(status="PENDING_CANCEL")], []), ([], ["source-timer"])):
            session = self.session()
            strategy = self.strategy()
            strategy.clock.timer_names = lambda: timers
            with mock.patch.dict(strategy_runtime.STRATEGIES, {"BTC": strategy}, clear=True):
                session.before_stop(SimpleNamespace(orders=lambda: orders, **order_indexes(lambda: orders)))
                # Native component shutdown removes timers and may complete cancellation.
                strategy.clock.timer_names = list
                with self.assertRaises(checkpoint.Refusal):
                    session.cut(SimpleNamespace(orders=list, **order_indexes(list)))
            session.backend.snapshot.assert_not_called()

    def test_sources_and_recorder_start_together_once_every_source_has_warmed(self):
        session = self.session()
        session.ready, session.expected_starts = False, 3
        session.cache = SimpleNamespace(account_for_venue=lambda _: SimpleNamespace(
            calculate_account_state=True))
        seen = []
        session.start(lambda: seen.append("recorder"))
        session.start(lambda: seen.append("BTC"))
        self.assertEqual(seen, [])
        session.start(lambda: seen.append("ETH"))
        self.assertEqual(seen, ["recorder", "BTC", "ETH"])

    def test_a_recovery_of_a_held_checkpoint_is_held_before_resumed_is_journalled(self):
        """#4228: a checkpoint with the account and no source state was cut by a held recovery; the Session holds the
        next one at once, so engine.paper._main follows `resumed` with the refusal paper compare reads (held_since).
        A waiting checkpoint (no account) is not held, and a source without the protocol is held without a refusal."""
        saved = {"sources": {}, "cut_ns": T, "recorder": {"funding": {}}}
        for cls, accounts, fallen in ((Hooks, {"a": object()}, "an earlier recovery of this run was held"),
                                      (Hooks, {}, None), (Empty, {"a": object()}, None)):
            with self.subTest(cls=cls.__name__, accounts=bool(accounts)):
                temporary = tempfile.TemporaryDirectory()
                self.addCleanup(temporary.cleanup)
                root = Path(temporary.name)
                (root / "events.jsonl").write_bytes(b"")
                backend = SimpleNamespace(output=root, root=root / "recovery", accounts=lambda value=accounts: value)
                session = Session(backend, mock.Mock(), SimpleNamespace(strategy_class=cls, warmup=()), saved, 1, 2, T)
                session.account = mock.Mock()
                self.assertEqual(session.fallen, fallen)
                self.assertEqual(session.held, bool(accounts) or cls is Empty)

    def test_a_recovery_that_crossed_a_funding_settlement_is_held_instead(self):
        """The source would never see the settlement as it happened (user decision 2026-11-17): the run is held, as one
        of a source without the protocol, and no aggregation is back-filled for it."""
        saved = {"sources": {IID: {"cadence": {IID: {"mark_minute": None, "next_funding_ns": T - MINUTE_NS}}}}, "cut_ns": T - 20 * MINUTE_NS,
                 "recorder": {"funding": {}}}
        for now, held in ((T - 2 * MINUTE_NS, False), (T, True)):
            with self.subTest(held=held), mock.patch("engine.paper_session.time.time_ns", return_value=now):
                session = self.session(saved=saved)
                self.assertEqual((session.held, session.supported, session.declared), (held, not held, True))
                self.assertEqual(session.fallen, "the recovery crossed an unobserved funding settlement" if held
                                 else None)
        # #4162: one between the process's start and its T is held too, not refused when the sources start
        with mock.patch("engine.paper_session.time.time_ns", return_value=T - 2 * MINUTE_NS):
            session = self.session(saved=saved, warm_at=T)
        self.assertEqual((session.held, session.warm_at), (True, T))
        with mock.patch("engine.paper_session.time.time_ns", return_value=T):
            session = SessionTests.session(self, saved=saved)
            session.loaded = SimpleNamespace(strategy_class=Hooks, warmup=(("15-MINUTE", 3),))
            self.assertEqual(session.crossed(T), (T, {}), "a held recovery back-fills nothing")
            self.assertFalse(session.missed_settlement(), "a held recovery has no source to miss it")
        # #6322: of a contract that stopped trading, one the cut had passed, or still ahead at the resume (T - 1 min),
        # is no longer followed; one between may have fallen in the interruption.
        # #6390: one named at or after the delisting itself never fell; one before it may have.
        for iid, stopped, next_ns, expected in (
                (IID, None, T - 21 * MINUTE_NS, False), ("ETH", None, T - 21 * MINUTE_NS, True),
                (IID, None, T - 2 * MINUTE_NS, True), (IID, None, T, False), ("ETH", None, T, True),
                (IID, T - 2 * MINUTE_NS, T - 2 * MINUTE_NS, False), (IID, T - 2 * MINUTE_NS, T - 3 * MINUTE_NS, True)):
            stale = {"cut_ns": T - 20 * MINUTE_NS, "recorder": {"funding": {IID: next_ns}},
                     "sources": {IID: {"cadence": {IID: {"mark_minute": None, "next_funding_ns": next_ns}}}}}
            drop_settlements(stale, {iid: stopped}, T - MINUTE_NS)
            with self.subTest(iid=iid, stopped=stopped, next_ns=next_ns), mock.patch("engine.paper_session.time.time_ns", return_value=T):
                self.assertEqual(self.session(saved=stale).held, expected)
        # One due after the process started, once the node runs the source, still refuses: latched for the runner's
        # stop timer to journal with its reason (#4160), no source started.
        with mock.patch("engine.paper_session.time.time_ns", return_value=T - 2 * MINUTE_NS):
            session = self.session(saved=saved)
        session.ready, session.expected_starts = False, 1
        session.cache = SimpleNamespace(account_for_venue=lambda _: SimpleNamespace(
            calculate_account_state=True))
        seen: list = []
        with mock.patch("engine.paper_session.time.time_ns", return_value=T):
            session.start(lambda: seen.append("BTC"))
        self.assertEqual((seen, session.ready, session.refused),
                         ([], False, "recovery crossed an unobserved funding settlement; the original point is retained"))


QUARTER = 15 * MINUTE_NS
DELAY = -1_000_000  # Binance's kline is stamped 1 ms before its bucket's end


def aggregated(end: int, close="100000.0"):
    """Binance's 15-minute kline of the bucket ending at `end`."""
    return SimpleNamespace(ts_event=end + DELAY, close=Price.from_str(close), bar_type="BTCUSDT-15-MINUTE")


def minute(close: int, low="99500.0", high="100500.0", price="100000.0"):
    return SimpleNamespace(ts_event=close - 1_000_000, low=Price.from_str(low), high=Price.from_str(high),
                           close=Price.from_str(price))


def read(built: list, warm_at: int) -> list:
    """The klines the warm-up read of `built`: those closing after BackfillTests.START and by `warm_at`, ascending."""
    return sorted((bar for bar in built if BackfillTests.START < bar.ts_event - DELAY <= warm_at),
                  key=lambda bar: bar.ts_event)


class BackfillTests(unittest.TestCase):
    """A recovery that crossed a bucket boundary of a declared period hands the source Binance's klines it missed
    instead of being refused (docs/plans/paper-recovery-open-orders-20261117.zh.md)."""

    START = T - 4 * QUARTER + 7 * MINUTE_NS  # the cut: seven minutes into a quarter

    def recovery(self, warm_at, warmup=(("15-MINUTE", 3),), sources=True, cut=START):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        backend = SimpleNamespace(output=root, root=root / "recovery", snapshot=mock.Mock(return_value={}),
                                  accounts=lambda: {"SANDBOX-001": object()})
        (root / "events.jsonl").write_bytes(b"")
        backend.root.mkdir()
        loaded = SimpleNamespace(strategy_class=Hooks, warmup=warmup)
        saved = {"sources": {IID: {"cadence": {}}} if sources else {}, "cut_ns": cut}
        session = Session(backend, mock.Mock(), loaded, saved, 1, 2, warm_at, release=mock.Mock())
        session.account = mock.Mock()
        return session

    def test_the_back_fill_starts_at_the_bucket_of_the_cut_and_t_never_ends_a_crossed_bucket(self):
        first = T - 4 * QUARTER  # the quarter the cut is in
        cases = {
            "the same bucket": (first + 10 * MINUTE_NS, (("15-MINUTE", 3),), True, first + 10 * MINUTE_NS, {}),
            "one boundary": (T - 3 * QUARTER + MINUTE_NS, (("15-MINUTE", 3),), True, T - 3 * QUARTER + MINUTE_NS,
                             {"15-MINUTE": first}),
            "three boundaries": (T - QUARTER + 2 * MINUTE_NS, (("15-MINUTE", 0),), True, T - QUARTER + 2 * MINUTE_NS,
                                 {"15-MINUTE": first}),
            # Binance's kline of the bucket ending at T is back-filled: T stays.
            "T at a boundary": (T, (("15-MINUTE", 3),), True, T, {"15-MINUTE": first}),
            "T at one of two periods' boundaries": (T - 4 * QUARTER + 9 * MINUTE_NS, (("3-MINUTE", 0), ("5-MINUTE", 0)),
                                                    True, T - 4 * QUARTER + 9 * MINUTE_NS,
                                                    {"3-MINUTE": T - 4 * QUARTER + 6 * MINUTE_NS}),
            "a waiting checkpoint": (T, (("15-MINUTE", 3),), False, T, {}),
            "no aggregation": (T, (("1-MINUTE", 3),), True, T, {}),
        }
        for name, (at, warmup, sources, warm_at, since) in cases.items():
            with self.subTest(name), mock.patch("engine.paper_session.time.time_ns", return_value=at - MINUTE_NS):
                session = self.recovery(at, warmup, sources)
                self.assertEqual((session.warm_at, session.since), (warm_at, since))

    def handing(self, built, orders=None, warm_at=T + MINUTE_NS, minutes=None):
        """A recovery at `warm_at` of a cut in the quarter four before T, its cache holding `built`; `orders` maps a
        bar's bucket end to the order its source submits on it."""
        with mock.patch("engine.paper_session.time.time_ns", return_value=warm_at):
            session = self.recovery(warm_at)
        handed: list = []
        strategy = SimpleNamespace(_runner_klines={"bars": set(), "flows": set()}, _runner_followed={}, _runner_owed=lambda now: [], _warming_state=lambda: {"flows": {}, "expected": {
            ("minutes", "1-MINUTE"): minutes or [minute(close) for close in range(
                T - 4 * QUARTER + MINUTE_NS, warm_at + 1, MINUTE_NS)], ("backfill", "15-MINUTE"): read(built, warm_at)}})

        def on_bar(bar):
            handed.append(("held", bar.ts_event))
            order_ = (orders or {}).get(bar.ts_event - DELAY)
            strategy.pending = order_
        strategy.on_bar = on_bar
        strategy.pending = None

        def release(_):
            handed.append(("released", session.handing[1] + DELAY))
            if strategy.pending is not None:
                handed.append(("submitted", session.submitted(strategy.pending)))
        session.release = release
        with mock.patch.dict(strategy_runtime.STRATEGIES, {IID: strategy}, clear=True):
            return session, session.backfill(), handed

    def test_the_bars_completed_since_the_cut_reach_on_bar_in_order_one_released_before_the_next(self):
        ends = [T - 3 * QUARTER, T - 2 * QUARTER, T - QUARTER, T]
        # The cache holds them newest first, with a bar the source already had (before the cut) and none after T.
        built = [aggregated(end) for end in reversed(ends)] + [aggregated(T - 4 * QUARTER)]
        session, refused, handed = self.handing(built)
        self.assertIsNone(refused)
        self.assertEqual(handed, [step for end in ends for step in (("held", end + DELAY), ("released", end + DELAY))])
        self.assertIsNone(session.handing)
        _, refused, handed = self.handing([bar for bar in built if bar.ts_event != T - QUARTER + DELAY])
        self.assertIn("read 3 of the 4", refused)
        self.assertEqual(handed, [], "a bar missing hands none")

    def test_klines_of_two_periods_closing_together_are_handed_the_shorter_first(self):
        """As a replay streams them (engine.run.market_events), whatever order the warm-up read them in."""
        warm_at = T + MINUTE_NS
        with mock.patch("engine.paper_session.time.time_ns", return_value=warm_at):
            session = self.recovery(warm_at, warmup=(("1-HOUR", 1), ("15-MINUTE", 3)))
        self.assertEqual(session.since, {"1-HOUR": T - 4 * QUARTER, "15-MINUTE": T - 4 * QUARTER})
        hour = SimpleNamespace(ts_event=T + DELAY, close=Price.from_str("100000.0"), bar_type="BTCUSDT-1-HOUR")
        quarters = [aggregated(end) for end in (T - 3 * QUARTER, T - 2 * QUARTER, T - QUARTER, T)]
        handed: list = []
        strategy = SimpleNamespace(
            _runner_klines={"bars": set(), "flows": set()}, _runner_followed={}, _runner_owed=lambda now: [],
            on_bar=lambda bar: handed.append((bar.bar_type, bar.ts_event - DELAY)),
            _warming_state=lambda: {"flows": {}, "expected": {
                ("minutes", "1-MINUTE"): [minute(close) for close in range(T - 4 * QUARTER + MINUTE_NS, warm_at + 1,
                                                                          MINUTE_NS)],
                ("backfill", "1-HOUR"): [hour], ("backfill", "15-MINUTE"): quarters}})
        session.release = lambda _: None
        with mock.patch.dict(strategy_runtime.STRATEGIES, {IID: strategy}, clear=True):
            self.assertIsNone(session.backfill())
        self.assertEqual(handed, [("BTCUSDT-15-MINUTE", end) for end in (T - 3 * QUARTER, T - 2 * QUARTER,
                                                                        T - QUARTER, T)] + [("BTCUSDT-1-HOUR", T)])

    def test_a_back_filled_kline_is_followed_by_its_trades_only_where_the_source_subscribed_to_them(self):
        """The rows the warm-up read with the klines (engine.flow), as a replay streams them; a change of that
        subscription on one refuses the recovery as a bar subscription's does."""
        warm_at = T + MINUTE_NS
        ends = [T - 3 * QUARTER, T - 2 * QUARTER, T - QUARTER, T]
        kind = Session.subscription(IID, "15-MINUTE")
        flows = [SimpleNamespace(data=SimpleNamespace(ts_event=end + DELAY)) for end in ends]
        for name, follows, drops in (("subscribed", {kind}, False), ("not subscribed", set(), False),
                                     ("unsubscribes on one", {kind}, True)):
            with self.subTest(name):
                with mock.patch("engine.paper_session.time.time_ns", return_value=warm_at):
                    session = self.recovery(warm_at)
                handed: list = []
                strategy = SimpleNamespace(
                    _runner_klines={"bars": {kind}, "flows": set(follows)},
                    _runner_followed={}, _runner_owed=lambda now: [],
                    _warming_state=lambda: {"flows": {("backfill", "15-MINUTE"): flows}, "expected": {
                        ("minutes", "1-MINUTE"): [], ("backfill", "15-MINUTE"): [aggregated(end) for end in ends]}})

                def on_data(data, strategy=strategy, drops=drops, handed=handed):
                    handed.append(("flow", data.data.ts_event - DELAY))
                    if drops:
                        strategy._runner_klines["flows"].clear()
                strategy.on_bar = lambda bar, handed=handed: handed.append(("bar", bar.ts_event - DELAY))
                strategy.on_data = on_data
                session.release = lambda _: None
                with mock.patch.dict(strategy_runtime.STRATEGIES, {IID: strategy}, clear=True):
                    refused = session.backfill()
                self.assertEqual(refused is None, not drops)
                self.assertEqual(handed, [(what, end) for end in (ends[:1] if drops else ends)
                                          for what in (("bar", "flow") if follows else ("bar",))])

    def test_an_order_on_a_back_filled_bar_must_wait_untouched_until_t(self):
        bar_end = T - QUARTER
        below, above = ("99500.0", "99900.0"), ("100100.0", "100500.0")  # the minutes after it; its close is 100000
        quiet = order(kind="LIMIT", side="BUY", price="99000.0")
        cases = {
            "an untouched buy limit": (quiet, below, None),
            "an untouched sell stop": (order(side="SELL", trigger="99000.0"), below, None),
            "a buy limit above the close": (order(kind="LIMIT", side="BUY", price="100050.0"), above,
                                            "marketable at the close"),
            "a sell limit below the close": (order(kind="LIMIT", side="SELL", price="99950.0"), below,
                                             "marketable at the close"),
            "a buy stop below the close": (order(side="BUY", trigger="99950.0"), below, "marketable at the close"),
            "a sell stop above the close": (order(side="SELL", trigger="100050.0"), above, "marketable at the close"),
            "a buy stop a minute reached": (order(side="BUY", trigger="99900.0"), below, "touched in the interruption"),
            "a buy limit a minute reached": (order(kind="LIMIT", side="BUY", price="99500.0"), below,
                                             "touched in the interruption"),
            "a MARKET": (order(kind="MARKET"), below, "is a MARKET order"),
            "a GTD expiring by T": (order(kind="LIMIT", side="BUY", price="99000.0", tif="GTD", expire_time=T), below,
                                    "GTD expiry"),
            # Checked as restored ones are (user decision 2026-11-18).
            "an untouched MARK stop": (order(side="SELL", trigger="99000.0", trigger_type="MARK_PRICE"), below, None),
            "an untouched MARKET_IF_TOUCHED": (order(kind="MARKET_IF_TOUCHED", side="SELL", trigger="101000.0"),
                                               below, None),
            "an inactive trailing stop": (trailing(side="SELL", activation="101000.0"), below, None),
            "a trailing limit on MARK": (trailing(kind="TRAILING_STOP_LIMIT", side="SELL", activation="101000.0",
                                                  trigger_type="MARK_PRICE"), below, None),
            "a sell MARKET_IF_TOUCHED below the close": (order(kind="MARKET_IF_TOUCHED", side="SELL",
                                                               trigger="99950.0"), below, "marketable at the close"),
            "a sell MARK stop above the close": (order(side="SELL", trigger="100050.0", trigger_type="MARK_PRICE"),
                                                 above, "marketable at the close"),
            # The close at the activation price would have activated it at once in the uninterrupted run.
            "a sell trailing stop activated by the close": (trailing(side="SELL", activation="99950.0"), below,
                                                            "marketable at the close"),
            "a buy trailing stop activated by the close": (trailing(side="BUY", activation="100050.0"), above,
                                                           "marketable at the close"),
            "a buy MARKET_IF_TOUCHED a minute reached": (order(kind="MARKET_IF_TOUCHED", side="BUY",
                                                               trigger="99900.0"), below, "touched in the interruption"),
            "a buy trailing stop whose activation a minute reached": (trailing(side="BUY", activation="99900.0"),
                                                                     below, "touched in the interruption"),
            "a trailing stop without an activation price": (trailing(activation=None), below,
                                                            "without an activation price"),
            "a BID_ASK trigger": (order(trigger_type="BID_ASK"), below, "cannot be checked"),
        }
        bars = [aggregated(end, close="100000.0") for end in (T - 3 * QUARTER, T - 2 * QUARTER, bar_end, T)]
        for name, (found, (low, high), reason) in cases.items():
            with self.subTest(name):
                session, refused, handed = self.handing(bars, {bar_end: found}, minutes=[
                    minute(close, low=low, high=high) for close in range(
                        T - 4 * QUARTER + MINUTE_NS, T + 2 * MINUTE_NS, MINUTE_NS)])
                submitted = [item[1] for item in handed if item[0] == "submitted"]
                if reason is None:
                    self.assertEqual((refused, submitted), (None, [None]))
                    self.assertIn(("held", T + DELAY), handed)
                else:
                    self.assertIn(reason, submitted[0])
                    self.assertIn(reason, refused)
                    self.assertIn("back-filled 15-MINUTE bar", refused)
                    self.assertNotIn(("held", T + DELAY), handed, "the bar after the refused one is not handed")
        # A minute of the interruption missing after the bar fails as the interruption's check does.
        minutes = [minute(close) for close in range(T - 4 * QUARTER + MINUTE_NS, T + 2 * MINUTE_NS, MINUTE_NS)
                   if close != T - 5 * MINUTE_NS]
        _, refused, _ = self.handing(bars, {bar_end: quiet}, minutes=minutes)
        self.assertIn("could not all be read", refused)
        with mock.patch("engine.paper_session.time.time_ns", return_value=T):
            self.assertIsNone(self.recovery(T + MINUTE_NS).submitted(order(kind="MARKET")),
                              "outside the back-fill nothing is checked")
            session = self.recovery(T + MINUTE_NS)
        session.handing, session.refused = ("back-filled 15-MINUTE bar", bars[2].ts_event - DELAY, [], IID), "an earlier order's refusal"
        self.assertEqual(session.submitted(quiet), "an earlier order's refusal", "after a refusal nothing more is sent")
        session.handing = None
        self.assertEqual((session.submitted(quiet), session.command("cancel"), session.command("close")),
                         ("an earlier order's refusal",) * 3, "nor on a live bar, nor a cancel or close")
        # A position close on a back-filled bar is a MARKET order; a cancel there is sent.
        session.handing, session.refused = ("back-filled 15-MINUTE bar", bars[2].ts_event - DELAY, [], IID), None
        self.assertIsNone(session.command("cancel"))
        self.assertIn("a position close is a MARKET order", session.command("close"))
        self.assertIn("back-filled 15-MINUTE bar", session.refused)

    def test_a_source_subscribed_to_another_contracts_aggregation_gets_its_back_filled_bars_too(self):
        """User decision 2026-11-17: such subscriptions are recoverable. Each bar goes, by time and in the run's order
        of contracts, to every subscriber; an order a source submits on one is checked on its own contract's minutes
        and close, and one on another contract, whose minutes it did not read, refuses."""
        other = "ETHUSDT-PERP.BINANCE"
        with mock.patch("engine.paper_session.time.time_ns", return_value=T + MINUTE_NS):
            session = self.recovery(T + MINUTE_NS)
        ends = [T - 3 * QUARTER, T - 2 * QUARTER, T - QUARTER, T]
        # The other contract's bars close far from this one's minutes, and this one's bar at 100000 above its minute
        # closing the bucket: the check reads its own contract's minute.
        built = {IID: [aggregated(end) for end in ends], other: [aggregated(end, close="3000.0") for end in ends]}
        handed: list = []

        def source(iid, subscriptions, orders):
            strategy = SimpleNamespace(_runner_klines={"bars": subscriptions, "flows": set()}, _runner_followed={}, _runner_owed=lambda now: [],
                                       _warming_state=lambda: {"flows": {}, "expected": {
                ("minutes", "1-MINUTE"): [minute(close, low="99960.0", high="99990.0",
                                                 price="99900.0" if close == T - QUARTER else "99970.0")
                                          for close in range(T - 4 * QUARTER + MINUTE_NS, T + 2 * MINUTE_NS, MINUTE_NS)],
                ("backfill", "15-MINUTE"): built[iid]}})

            def on_bar(bar):
                handed.append((iid, "ETH" if bar.close.as_decimal() < 10000 else "BTC", bar.ts_event - DELAY))
                found = orders.get((bar.close.as_decimal() < 10000, bar.ts_event - DELAY))
                if found is not None:
                    handed.append(("submitted", session.submitted(found)))
            strategy.on_bar = on_bar
            return strategy

        quiet = order(kind="LIMIT", side="BUY", price="99000.0")
        # Each submitted by the BTC source on the ETH bar of the bucket ending at T - QUARTER.
        cases = {
            "an untouched order on its own contract": ({(True, T - QUARTER): quiet}, None),
            "a buy limit marketable at its contract's close": (
                {(True, T - QUARTER): order(kind="LIMIT", side="BUY", price="99950.0")}, "marketable at the close 99900"),
            "an order on the other contract": (
                {(True, T - QUARTER): order(kind="LIMIT", side="BUY", price="2000.0", instrument_id=other)},
                f"is on {other}"),
        }
        for name, (orders, reason) in cases.items():
            with self.subTest(name):
                handed.clear()
                session.refused = None
                strategies = {IID: source(IID, {Session.subscription(other, "15-MINUTE")}, orders),
                              other: source(other, set(), {})}
                with mock.patch.dict(strategy_runtime.STRATEGIES, strategies, clear=True):
                    refused = session.backfill()
                if reason is None:
                    self.assertIsNone(refused)
                    self.assertEqual([item for item in handed if item[0] != "submitted"], [
                        step for end in ends for step in ((IID, "BTC", end), (IID, "ETH", end), (other, "ETH", end))])
                    self.assertIn(("submitted", None), handed)
                else:
                    self.assertIn(reason, refused)
        with mock.patch.dict(strategy_runtime.STRATEGIES, {IID: object(), other: object()}, clear=True):
            required, allowed = session.subscriptions(IID)
        self.assertEqual(required, {f"{IID}-1-MINUTE-LAST-EXTERNAL", Session.subscription(IID, "15-MINUTE")})
        self.assertEqual(allowed - required, {Session.subscription(other, "15-MINUTE")},
                         "another contract's minutes, or an aggregation it did not declare, stay refused")

    def test_a_refused_back_fill_starts_the_sources_but_leaves_the_recovery_unready(self):
        with mock.patch("engine.paper_session.time.time_ns", return_value=T):
            session = self.recovery(T + MINUTE_NS)
        session.expected_starts, session.warm_at = 1, T + MINUTE_NS
        session.cache = SimpleNamespace(account_for_venue=lambda _: SimpleNamespace(
            calculate_account_state=True), orders=list, bars=lambda _: None, **order_indexes(list))
        seen: list = []
        with mock.patch.dict(strategy_runtime.STRATEGIES, {IID: SimpleNamespace(
                _warming_state=lambda: {"flows": {}, "expected": {}}, _runner_owed=lambda now: [])}, clear=True), \
                mock.patch("engine.paper_session.time.time_ns", return_value=T + MINUTE_NS):
            session.start(lambda: seen.append("started"))
        self.assertEqual((seen, session.ready), (["started"], False))
        self.assertIn("read 0 of the 4", session.refused)

    def test_a_market_exit_begun_before_the_back_fill_ends_refuses_the_recovery(self):
        """The running exit would go on sending after a refusal (#3640)."""
        for since, refuses in (({"15-MINUTE": T - 4 * QUARTER}, True), ({}, False)):  # (no back-fill: the control)
            with self.subTest(refuses=refuses):
                with mock.patch("engine.paper_session.time.time_ns", return_value=T):
                    session = self.recovery(T + MINUTE_NS)
                session.expected_starts, session.since = 1, since
                session.cache = SimpleNamespace(account_for_venue=lambda _: SimpleNamespace(
                    calculate_account_state=True), orders=list, **order_indexes(list))
                found: list = []
                with mock.patch.dict(strategy_runtime.STRATEGIES, {}, clear=True), \
                        mock.patch("engine.paper_session.time.time_ns", return_value=T + MINUTE_NS):
                    session.start(lambda: found.append(session.command("exit")))
                self.assertIs(session.ready, not refuses)
                self.assertEqual(session.refused, found[0])
                if refuses:
                    self.assertIn("a market exit begun before the back-fill ended", found[0])
                    self.assertEqual(session.command("close"), found[0], "nothing more is sent")
                else:
                    self.assertIsNone(found[0])
        # Once the back-fill has ended and the recovery is ready, an exit begins.
        session.since, session.ready = {"15-MINUTE": T}, True
        self.assertIsNone(session.command("exit"))
        session.handing = ("back-filled 15-MINUTE bar", T, [], IID)
        self.assertIn("a position close is a MARKET order", session.command("exit"))

    def test_a_cut_waits_for_the_bar_of_a_bucket_that_ended(self):
        with mock.patch("engine.paper_session.time.time_ns", return_value=T):
            session = self.recovery(T + MINUTE_NS)
        latest: list = [aggregated(T + QUARTER - QUARTER)]  # the last bar before the bucket ending at T + QUARTER
        cache = SimpleNamespace(bar=lambda _: latest[0])
        with mock.patch.dict(strategy_runtime.STRATEGIES, {IID: SimpleNamespace(_runner_owed=lambda now: [])},
                             clear=True):
            self.assertIsNone(session.due(cache, T + QUARTER - 1))
            self.assertIn("has not reached the source", session.due(cache, T + QUARTER + 1))
            session.ended = frozenset({str(IID)})  # it stopped trading before this recovery: no kline of it comes (#6322)
            self.assertIsNone(session.due(cache, T + QUARTER + 1))
            session.ended = frozenset()
            latest[0] = aggregated(T + QUARTER)
            self.assertIsNone(session.due(cache, T + QUARTER + DELAY))
            # A bucket ending at or before T is the warm-up's: its bar is back-filled or was never the source's.
            latest[0] = None
            self.assertIsNone(session.due(cache, T + 2 * MINUTE_NS))
        strategy = SessionTests.strategy(self)  # type: ignore[arg-type]
        strategy._runner_klines["bars"] = {f"{IID}-1-MINUTE-LAST-EXTERNAL", f"{IID}-15-MINUTE-LAST-EXTERNAL"}
        session.ready = True
        cache = SimpleNamespace(bar=lambda _: aggregated(T), orders=list, **order_indexes(list))
        with mock.patch.dict(strategy_runtime.STRATEGIES, {IID: strategy}, clear=True):
            with mock.patch("engine.paper_session.time.time_ns", return_value=T + QUARTER + 1):
                caught = refused(session.cut, cache, error=checkpoint.Refusal)
            self.assertIn("has not reached the source", str(caught))
            session.backend.snapshot.assert_not_called()
            cache.bar = lambda _: aggregated(T + QUARTER)
            with mock.patch("engine.paper_session.time.time_ns", return_value=T + QUARTER + DELAY):
                session.cut(cache)
            session.backend.snapshot.assert_called_once()
            # A paused node's final cut is the instant it stopped: a bucket ending while it shuts down has no bar due.
            with mock.patch("engine.paper_session.time.time_ns", return_value=T + 2 * QUARTER - 1):
                session.before_stop(cache)
            with mock.patch("engine.paper_session.time.time_ns", return_value=T + 2 * QUARTER + 1):
                session.cut(cache)
            self.assertEqual(session.backend.snapshot.call_args.args[1]["cut_ns"], T + 2 * QUARTER - 1)
            # A bar the node still dispatched while it shut down is one the source has had: the cut is not before it.
            cache.bar = lambda _: aggregated(T + 2 * QUARTER)
            with mock.patch("engine.paper_session.time.time_ns", return_value=T + 2 * QUARTER + DELAY):
                session.cut(cache)
            self.assertEqual(session.backend.snapshot.call_args.args[1]["cut_ns"], T + 2 * QUARTER)



FIVE = METRICS_RHYTHMS["5-MINUTE"]


class Metered(feed.Feed):
    """A source following metrics through the runner's Feed (engine.feed), its on_data and on_bar recorded."""

    def __init__(self, seen: list, read, minutes: list | None = None, on_row=None, klines: list | None = None):
        self._runner_feed({"Metrics": open_interest(read)})
        self.seen, self.minutes, self.on_row, self.log, self.klines = seen, minutes, on_row, mock.Mock(), klines

    def _warming_state(self):
        return {"flows": {}, "expected": {("backfill", "15-MINUTE"): self.klines or [],
                             **({} if self.minutes is None else {("minutes", "1-MINUTE"): self.minutes})}}

    def on_data(self, data):
        self.seen.append(("row", data.data.ts_init))
        if self.on_row:
            self.on_row(self, data.data.ts_init)

    def on_bar(self, bar):
        self.seen.append(("bar", bar.ts_event - DELAY))


class MetricsRecoveryTests(unittest.TestCase):
    """#3783: a metrics subscription made in on_start is a fixed one. A recovery's on_start follows the contract from
    the checkpoint's cut, and the back-fill hands over the rows due since, by time with the aggregated bars."""

    CUT = BackfillTests.START  # T - 53 minutes: the first row due after it is due at T - 50 minutes
    ROWS = list(range(T - 50 * MINUTE_NS, T + 1, 5 * MINUTE_NS))  # due after the cut and by T + 1 minute
    ENDS = [T - 3 * QUARTER, T - 2 * QUARTER, T - QUARTER, T]

    def recover(self, warmup=(("15-MINUTE", 3),), read=None, minutes=None, on_row=None, built=True, subscribed=(), preread=None, stopped=None):
        with mock.patch("engine.paper_session.time.time_ns", return_value=T + MINUTE_NS):
            session = BackfillTests.recovery(self, T + MINUTE_NS, warmup)  # type: ignore[arg-type]
        self.assertEqual(session.feed_after(), self.CUT, "a recovery's on_start follows from the cut")
        feed.ROWS.clear()
        self.addCleanup(feed.ROWS.clear)
        seen: list = []
        reads: list = []

        def rest(iid, ts_event, wanted):
            reads.append(ts_event)
            return {name: Decimal("1.5") for name in wanted}
        source = Metered(seen, read or rest, minutes, on_row,
                         [aggregated(end) for end in self.ENDS] if built and dict(warmup).keys() - {"1-MINUTE"} else None)
        strategy_runtime.klines_of(source)["bars"].update(subscribed)
        clock = mock.Mock(**{"timer_names.return_value": []})
        session.release, session.preread, session.stopped = lambda _: seen.append("released"), preread, stopped
        with mock.patch.object(Metered, "_runner_clock", return_value=clock), \
                mock.patch.dict(strategy_runtime.STRATEGIES, {IID: source}, clear=True):
            source._runner_follow(source._runner_kinds["Metrics"], IID, session.feed_after())
            return session, source, session.backfill(), seen, reads

    def test_the_rows_due_since_the_cut_reach_the_source_by_time_with_the_bars(self):
        session, source, refused, seen, reads = self.recover()
        self.assertIsNone(refused)
        # A kline, stamped 1 ms before its bucket's end (DELAY), comes before a row due at that end.
        expected = sorted([(due, ("row", due)) for due in self.ROWS] + [(end + DELAY, ("bar", end)) for end in self.ENDS])
        self.assertEqual(seen, [step for _, item in expected for step in (item, "released")])
        self.assertEqual(reads, [due - FIVE.visible_ns for due in self.ROWS], "each row read once, by its stamp")
        self.assertEqual(source._runner_followed["metrics", IID]["ts_event"], T - 5 * MINUTE_NS, "the Feed goes on with the row due after T")
        self.assertIsNone(session.handing)

    def test_a_ratio_one_read_lacks_is_read_once_more(self):
        """An endpoint's failure is not raised (engine.metrics.read): the row comes without that field."""
        asked: list = []

        def read(_iid, _ts_event, wanted):
            asked.append(len(wanted))
            return {name: Decimal("1.5") for name in wanted if len(wanted) == 1 or name != "count_long_short_ratio"}
        _, _, refused, seen, _ = self.recover(read=read)
        self.assertEqual((refused, asked), (None, [4, 1] * len(self.ROWS)))
        self.assertEqual([item[1] for item in seen if item != "released" and item[0] == "row"], self.ROWS)

    def test_the_back_fill_waits_for_binances_futures_data_limit_and_hands_every_row(self):
        """#4226: the back-fill reads as the Feed does, within Binance's 1 000 requests in 5 minutes."""
        now = [0.0]
        waited: list[float] = []

        def sleep(seconds):
            waited.append(seconds)
            now[0] += seconds
        rest_pace.clear()
        self.addCleanup(rest_pace.clear)
        with mock.patch("engine.rest_pace.time", SimpleNamespace(monotonic=lambda: now[0], sleep=sleep)):
            self.assertTrue(rest_pace.reserve(klines.REST_BASE, rest_pace.FUTURES_DATA_PER_5_MINUTES - 4))
            session, source, refused, seen, reads = self.recover()
        self.assertIsNone(refused)
        self.assertEqual(waited, [300.0], "one row fits; the next waits until the window frees")
        self.assertEqual([item[1] for item in seen if item != "released" and item[0] == "row"], self.ROWS)

    def test_a_stopped_back_fill_reads_what_the_limit_allows_and_does_not_wait_for_more(self):
        """A pause keeps its checkpoint when the back-fill can end now; waiting ended in a kill without a summary."""
        rest_pace.clear()
        self.addCleanup(rest_pace.clear)
        _, _, refused, _, reads = self.recover(stopped=lambda: True)
        self.assertEqual((refused, len(reads)), (None, len(self.ROWS)))
        rest_pace.clear()
        self.assertTrue(rest_pace.reserve(klines.REST_BASE, rest_pace.FUTURES_DATA_PER_5_MINUTES - 4))
        _, _, refused, seen, reads = self.recover(stopped=lambda: True)
        self.assertIn("stopped while its back-fill waited", refused)
        self.assertEqual((seen, len(reads)), ([], 1))

    def test_rows_the_start_did_not_read_ahead_are_read_in_bulk_and_only_what_that_lacks_one_by_one(self):
        asked: list = []

        def bulk(kind, contracts, after_ns):
            asked.append((list(contracts), after_ns, kind.rhythm))
            for due in self.ROWS[:-1]:
                feed.row_of(kind, IID, due - FIVE.visible_ns).update(final=True, found={"sum_open_interest": Decimal(2)})
        _, _, refused, seen, reads = self.recover(preread=bulk)
        self.assertIsNone(refused)
        self.assertEqual(asked, [([IID], self.CUT, FIVE)])
        self.assertEqual(reads, [self.ROWS[-1] - FIVE.visible_ns])
        self.assertEqual([item[1] for item in seen if item != "released" and item[0] == "row"], self.ROWS)

    def test_a_row_whose_read_fails_twice_is_skipped_as_the_feed_skips_one_and_three_end_the_asking(self):
        """#6272: one failed read used to refuse the whole recovery."""
        asked: list = []
        for name, fails, lost, reads in (
                ("one read", lambda ts, count: ts == self.ROWS[4] - FIVE.visible_ns and count == 1, [], 12),
                ("one row", lambda ts, count: ts == self.ROWS[4] - FIVE.visible_ns, [self.ROWS[4]], 12),
                ("Binance out of reach", lambda ts, count: True, self.ROWS, 2 * paper_session.LOST_ROWS)):
            def failing(iid, ts_event, wanted, fails=fails):
                asked.append(ts_event)
                if fails(ts_event, asked.count(ts_event)):
                    raise OSError("reset")
                return {field: Decimal("1.5") for field in wanted}
            with self.subTest(name):
                asked.clear()
                feed.ROWS.clear()
                _, source, refused, seen, _ = self.recover(read=failing)
                self.assertIsNone(refused)
                self.assertEqual([item[1] for item in seen if item != "released" and item[0] == "row"],
                                 [due for due in self.ROWS if due not in lost])
                self.assertEqual((len(asked), source.log.warning.call_count), (reads, len(lost)))

    def test_an_unfollow_on_a_back_filled_row_stops_the_later_rows_and_any_other_change_refuses(self):
        """#3832: a follow or subscription made on a back-filled row would start at T, not with that row, and the bars
        of a type unsubscribed there would still be handed: the recovery is refused there."""
        clock = mock.Mock(**{"timer_names.return_value": [feed.TIMER], "timestamp_ns.return_value": T + MINUTE_NS})
        cases = {
            "an unfollow": lambda source: source._runner_unfollow(source._runner_kinds["Metrics"], IID),
            "a re-follow": lambda source: (source._runner_unfollow(source._runner_kinds["Metrics"], IID), source._runner_follow(source._runner_kinds["Metrics"], IID)),
            "a follow of another contract": lambda source: source._runner_follow(source._runner_kinds["Metrics"], "ETHUSDT-PERP.BINANCE"),
            "a bar subscription": lambda source: strategy_runtime.klines_of(source)["bars"].add(Session.subscription(IID, "5-MINUTE")),
            "a bar unsubscription": lambda source: strategy_runtime.klines_of(source)["bars"].clear(),
        }
        for name, change in cases.items():
            with self.subTest(name):
                def on_row(source, due, change=change):
                    if due == T - 40 * MINUTE_NS:
                        with mock.patch.object(Metered, "_runner_clock", return_value=clock):
                            change(source)
                _, source, refused, seen, _ = self.recover(on_row=on_row, subscribed={Session.subscription(IID, "15-MINUTE")})
                rows = [item for item in seen if item != "released" and item[0] == "row"]
                bars = [item[1] for item in seen if item != "released" and item[0] == "bar"]
                if name == "an unfollow":
                    self.assertIsNone(refused)
                    self.assertEqual(rows, [("row", due) for due in self.ROWS if due <= T - 40 * MINUTE_NS])
                    self.assertEqual(bars, self.ENDS)
                    self.assertEqual(source._runner_followed, {})
                else:
                    self.assertEqual(refused, "a source changed its subscriptions on the back-filled "
                                              f"{IID} metrics row due at {paper_session.history.utc(T - 40 * MINUTE_NS)}")
                    self.assertEqual((rows[-1], bars), (("row", T - 40 * MINUTE_NS), [T - 3 * QUARTER]))

    def test_an_order_on_a_back_filled_row_is_checked_as_on_a_bar_ending_at_its_due_time(self):
        quiet = order(kind="LIMIT", side="BUY", price="99000.0")
        warm = [minute(close) for close in range(T - 4 * QUARTER + MINUTE_NS, T + 2 * MINUTE_NS, MINUTE_NS)]
        cases = {
            "an untouched buy limit": ((("15-MINUTE", 3),), warm, quiet, None),
            "a MARKET": ((("15-MINUTE", 3),), warm, order(kind="MARKET"), "is a MARKET order"),
            "a buy stop a minute reached": ((("15-MINUTE", 3),), warm, order(side="BUY", trigger="100400.0"),
                                            "touched in the interruption"),
            # A source declaring no aggregation reads no minutes: its order cannot be proven untouched.
            "no warm-up minutes": ((("1-MINUTE", 3),), None, quiet, "could not all be read"),
        }
        for name, (warmup, minutes, submitted, reason) in cases.items():
            with self.subTest(name):
                found: list = []

                def submit(source, due, submitted=submitted, found=found):
                    if due == T - 20 * MINUTE_NS:
                        found.append(session_[0].submitted(submitted))
                session_: list = []
                original = Session.backfill

                def backfill(self_):
                    session_.append(self_)
                    return original(self_)
                with mock.patch.object(Session, "backfill", backfill):
                    session, _, refused, _, _ = self.recover(warmup, minutes=minutes, on_row=submit,
                                                             built=minutes is not None)
                if reason is None:
                    self.assertEqual((found, refused), ([None], None))
                else:
                    self.assertIn(reason, found[0])
                    self.assertIn(f"back-filled {IID} metrics row due at", refused)

    def test_a_cut_waits_for_a_row_due_and_the_feeds_timer_is_not_a_source_timer(self):
        session = SessionTests.session(self)  # type: ignore[arg-type]
        strategy = SessionTests.strategy(self)  # type: ignore[arg-type]
        due = 10 * FIVE.period_ns
        strategy._runner_owed = lambda now: [{"kind": open_interest(), "instrument_id": IID, "ts_event": due - FIVE.visible_ns}] if (
            now >= due) else []
        timers = [feed.TIMER]
        strategy.clock = SimpleNamespace(timer_names=lambda: list(timers), cancel_timer=timers.remove)
        cache = SimpleNamespace(orders=list, **order_indexes(list))
        with mock.patch.dict(strategy_runtime.STRATEGIES, {"BTC": strategy}, clear=True):
            with mock.patch("engine.paper_session.time.time_ns", return_value=due):
                caught = refused(session.cut, cache, error=checkpoint.Refusal)
            self.assertIn(f"the {IID} metrics row due at", str(caught))
            session.backend.snapshot.assert_not_called()
            with mock.patch("engine.paper_session.time.time_ns", return_value=due - 1):
                session.cut(cache)
            session.backend.snapshot.assert_called_once()
            # The Feed hands no row after a pause's stop instant; a source's own timer still refuses the pause.
            session.before_stop(cache)
            self.assertEqual((timers, session.pause_error), ([], None))
            timers[:] = [feed.TIMER, "a-source-timer"]
            session.before_stop(cache)
            self.assertIn("a source timer", session.pause_error)

class HeldTests(unittest.TestCase):
    """A source without the recovery protocol is held after an interruption (docs/plans/
    paper-recovery-open-orders-20261117.zh.md, 保持模式): its checkpoint holds the native cache and the recorder alone,
    and only while a position is open."""

    session = SessionTests.session

    @staticmethod
    def cache(positions=("P-1",), orders=None):
        found = list(orders if orders is not None else [order()])
        return SimpleNamespace(orders=lambda: list(found), positions_open=lambda: list(positions),
                               **order_indexes(lambda: list(found)))

    def test_a_held_checkpoint_has_no_source_state_and_needs_an_open_position(self):
        source = SimpleNamespace(_paper_held=[], clock=SimpleNamespace(timer_names=lambda: ["a-source-timer"]))
        with mock.patch.dict(strategy_runtime.STRATEGIES, {"BTC": source}, clear=True):
            session = self.session(Empty)
            self.assertFalse(session.held, "a first run is not held")
            session.cut(self.cache())
            self.assertEqual(session.backend.snapshot.call_args.args[1]["sources"], {})
            for name, cache in (("flat", self.cache(positions=())),
                                ("an order in flight", self.cache(orders=[order(status="SUBMITTED")]))):
                with self.subTest(name):
                    session = self.session(Empty)
                    with self.assertRaises(checkpoint.Refusal):
                        session.cut(cache)
                    session.backend.snapshot.assert_not_called()
            source._paper_held = [object()]
            session = self.session(Empty)
            with self.assertRaises(checkpoint.Refusal):
                session.cut(self.cache())
            source._paper_held = []
            # A pause keeps a held checkpoint whatever timers the source had: no source is restored.
            session = self.session(Empty)
            session.before_stop(self.cache())
            self.assertIsNone(session.pause_error)
            session = self.session()
            session.before_stop(self.cache())
            self.assertIn("timer", session.pause_error, "a recovery-capable source's timer still refuses")

    def test_a_recovery_of_a_source_without_the_protocol_is_held_and_refuses_no_funding_crossing(self):
        saved = {"sources": {}, "cut_ns": 0, "recorder": {"funding": {IID: 100}}}
        session = self.session(Empty, saved=saved)
        self.assertTrue(session.held)
        restored = {**saved, "sources": {IID: {"cadence": {}}}, "recorder": {"funding": {}}}
        self.assertFalse(self.session(saved=restored).held, "a recovery-capable source is restored, not held")
        account = SimpleNamespace(calculate_account_state=True)
        session.ready, session.expected_starts, session.warm_at = False, 2, T
        session.cache = SimpleNamespace(account_for_venue=lambda _: account, orders=list, **order_indexes(list))
        seen: list = []
        with mock.patch("engine.paper_session.time.time_ns", return_value=101):
            session.start(lambda: seen.append("recorder"))
            session.start(lambda: seen.append("holder"))
        self.assertEqual((seen, session.ready), (["recorder", "holder"], True))

    def test_a_held_recovery_journals_a_gap_still_open_again_and_a_restored_one_does_not(self):
        """User 2026-11-17 (keep it held, notify at once): a held position without a working stop is journalled after
        `resumed`, where the Paper page and the release's notice read it; a recovery that restores its source keeps
        the gap it already journalled."""
        saved = {"sources": {}, "cut_ns": 0, "recorder": {
            "minute": 1, "marks": {}, "funding": {}, "protection": {"since": {"P-1": 0}, "reported": ["P-1"]}}}
        for cls, sources, again in ((Empty, {}, ["P-1"]), (Hooks, {IID: {"cadence": {}}}, [])):
            with self.subTest(cls=cls.__name__):
                recorder = SimpleNamespace(gaps=protection.Gaps(), cadence={})
                self.session(cls, saved={**saved, "sources": sources}).restore_recorder(recorder)
                self.assertEqual(recorder.gaps.since, {"P-1": 0})
                self.assertEqual(recorder.gaps.update(T, {"P-1": (0, False)}), again)
                self.assertEqual(recorder.gaps.update(T + 1, {"P-1": (0, False)}), [], "once per gap")


class InterruptionTests(unittest.TestCase):
    """A recovery restores the working orders only when the interruption's minutes prove none was touched
    (docs/plans/paper-recovery-open-orders-20261117.zh.md): Nautilus matched nothing while the run was down."""

    session = SessionTests.session

    @staticmethod
    def check(found, bars=QUIET):
        return paper_session.touched([found], {IID: bars}, {IID: LAST}, T)

    def test_an_order_the_interruption_did_not_reach_is_restored(self):
        for found in (order(side="SELL", trigger="99000.0"), order(side="BUY", trigger="101000.0"),
                      order(kind="STOP_LIMIT", side="SELL", trigger="99000.0", price="98900.0"),
                      order(kind="LIMIT", side="BUY", price="99000.0"),
                      order(kind="LIMIT", side="SELL", price="101000.0"),
                      order(kind="STOP_LIMIT", status="TRIGGERED", side="SELL", trigger="99600.0", price="101000.0"),
                      order(kind="LIMIT_IF_TOUCHED", side="BUY", trigger="99000.0"),
                      order(kind="LIMIT_IF_TOUCHED", side="SELL", trigger="101000.0"),
                      order(trigger_type="LAST_PRICE"), order(tif="GTD", expire_time=T + 1),
                      order(kind="MARKET_IF_TOUCHED", side="BUY", trigger="99000.0"),
                      order(kind="MARKET_IF_TOUCHED", side="SELL", trigger="101000.0"),
                      order(side="SELL", trigger="99000.0", trigger_type="MARK_PRICE"),
                      order(side="BUY", trigger="101000.0", trigger_type="MARK_PRICE"),
                      trailing(side="SELL", activation="101000.0"), trailing(side="BUY", activation="99000.0"),
                      trailing(kind="TRAILING_STOP_LIMIT", side="SELL", activation="101000.0", trigger_type="MARK_PRICE"),
                      order(status="CANCELED", kind="MARKET_IF_TOUCHED", is_closed=True)):
            with self.subTest(kind=found.order_type, side=found.side, status=found.status):
                self.assertIsNone(self.check(found))
        self.assertIsNone(paper_session.touched([], {}, {}, T), "no restored order needs no minute")

    def test_an_order_the_interruption_touched_refuses_the_recovery_naming_the_order_and_minute(self):
        touching = minutes(("99500.0", "100500.0"), ("99000.0", "101000.0"), ("99500.0", "100500.0"),
                           ("99500.0", "100500.0"))
        for found in (order(side="SELL", trigger="99000.0"), order(side="BUY", trigger="101000.0"),
                      order(kind="STOP_LIMIT", side="BUY", trigger="101000.0", price="101100.0"),
                      order(kind="LIMIT", side="BUY", price="99000.0"),
                      order(kind="LIMIT", side="SELL", price="101000.0"),
                      order(kind="STOP_LIMIT", status="TRIGGERED", side="BUY", trigger="101000.0", price="99000.0"),
                      order(kind="LIMIT_IF_TOUCHED", side="BUY", trigger="99000.0"),
                      order(kind="LIMIT_IF_TOUCHED", side="SELL", trigger="101000.0"),
                      order(kind="MARKET_IF_TOUCHED", side="BUY", trigger="99000.0"),
                      order(kind="MARKET_IF_TOUCHED", side="SELL", trigger="101000.0"),
                      order(side="SELL", trigger="99000.0", trigger_type="MARK_PRICE"),
                      # A trailing stop the interruption reached the activation price of may have activated.
                      trailing(side="SELL", activation="101000.0"), trailing(side="BUY", activation="99000.0"),
                      trailing(kind="TRAILING_STOP_LIMIT", side="SELL", activation="101000.0")):
            with self.subTest(kind=found.order_type, side=found.side, status=found.status):
                reason = self.check(found, touching)
                self.assertIn("O-1", reason)
                self.assertIn("touched in the interruption", reason)
                self.assertIn("2025-12-31 23:58:00", reason)  # the minute closing two minutes after LAST's

    def test_what_the_minutes_cannot_prove_untouched_refuses(self):
        cases = {"a GTD without its expiry": (order(tif="GTD"), QUIET),
                 "a BID_ASK trigger": (order(trigger_type="BID_ASK"), QUIET),
                 "a trailing stop without an activation price": (trailing(activation=None), QUIET),
                 "an activated trailing stop": (trailing(is_activated=True), QUIET),
                 "a triggered trailing stop limit": (trailing(kind="TRAILING_STOP_LIMIT", status="TRIGGERED"), QUIET),
                 "a triggered LIMIT_IF_TOUCHED": (order(kind="LIMIT_IF_TOUCHED", status="TRIGGERED", side="BUY"),
                                                  QUIET),
                 "a triggered STOP_MARKET": (order(status="TRIGGERED"), QUIET),
                 "a partly filled LIMIT": (order(kind="LIMIT", status="PARTIALLY_FILLED", side="BUY"), QUIET),
                 "a MARKET": (order(kind="MARKET"), QUIET),
                 "a minute missing": (order(), QUIET[:2] + QUIET[3:]),
                 "the last minute missing": (order(), QUIET[:-1])}
        for name, (found, bars) in cases.items():
            with self.subTest(name):
                self.assertIsNotNone(self.check(found, bars))
        self.assertIsNotNone(paper_session.touched([order()], {}, {IID: LAST}, T), "no minute read")
        self.assertIsNotNone(paper_session.touched([order()], {IID: QUIET}, {}, T), "no journalled bar")

    def test_a_gtd_that_expired_in_the_interruption_needs_only_the_minutes_up_to_its_expiry(self):
        """The uninterrupted run matched each minute that opened before the expiry and then expired the order unfilled
        (rc7 matches a bar before it expires); the Sandbox expires the restored one on the first live bar after it
        matched that bar's open, which follows the last minute's close (native probe 2026-11-17)."""
        buy = dict(kind="LIMIT", side="BUY", price="99000.0", tif="GTD")
        touching = ("98900.0", "100500.0")
        # The minutes close at LAST + 1, 2, 3, 4 minutes (+ 1 ms); the second closes at E.
        expiry = LAST + 2 * MINUTE_NS + 1_000_000
        quiet = ("99500.0", "100500.0")
        cases = {
            "untouched up to its expiry, touched after it": (expiry, minutes(quiet, quiet, touching, quiet), None),
            # The first live bar opens where the last minute closed: the recovery matches it there before it expires.
            "the last minute reaching it": (expiry, minutes(quiet, quiet, quiet, touching), "touched"),
            "an expiry inside a minute that touched it": (expiry - 30 * 10**9, minutes(
                ("99500.0", "100500.0"), touching, ("99500.0", "100500.0"), ("99500.0", "100500.0")), "touched"),
            "the minute it expired at the close of, touched": (expiry, minutes(
                ("99500.0", "100500.0"), touching, ("99500.0", "100500.0"), ("99500.0", "100500.0")), "touched"),
            "an expiry at T": (T, minutes(quiet, quiet, touching, quiet), "touched"),
            "a minute missing after its expiry still fails": (expiry, QUIET[:3], "could not all be read"),
        }
        for name, (expire_time, bars, reason) in cases.items():
            with self.subTest(name):
                found = self.check(order(**buy, expire_time=expire_time), bars)
                if reason is None:
                    self.assertIsNone(found)
                else:
                    self.assertIn(reason, found)

    def test_the_reader_asks_for_the_minutes_from_the_journals_last_bar_up_to_the_one_closing_at_t(self):
        session = self.session(saved={"sources": {}, "cut_ns": 0})
        session.last_bar = {IID: LAST}
        asked = []

        def get(url, proxy_url):
            asked.append((url, proxy_url))
            # Binance's rows: open time, open, high, low, close, volume, close time (ms).
            return [[(LAST + 1_000_000 + index * MINUTE_NS) // 1_000_000, "100000", "100500", "99500", "100000", "1",
                     (LAST + (index + 1) * MINUTE_NS) // 1_000_000] for index in range(4)]
        session.read_downtime(IID, T, (1, 3), "http://proxy", get)
        session.read_downtime("ETHUSDT-PERP.BINANCE", T, (2, 3), "http://proxy", get)
        self.assertEqual(len(asked), 1, "a contract without a journalled bar reads nothing, so its orders refuse")
        self.assertIn(f"startTime={(LAST + 1_000_000) // 1_000_000}", asked[0][0])
        self.assertIn(f"endTime={(T - MINUTE_NS) // 1_000_000}", asked[0][0])
        self.assertEqual(asked[0][1], "http://proxy")
        self.assertEqual([bar.ts_event for bar in session.downtime[IID]],
                         [LAST + index * MINUTE_NS for index in range(1, 5)])

    def test_an_unrestored_account_is_latched_for_the_runner_not_raised(self):
        """#4160: the start's refusals run inside whichever start callback completes the barrier; raised there, the
        runner's stop timer journals the deadline's generic reason instead of theirs. Latched, as `touched` and a
        settlement due since the process started are, no source starts and the runner journals the real reason."""
        reason = "native account initialization did not restore Sandbox calculation mode"
        for account in (SimpleNamespace(calculate_account_state=False), None):
            with self.subTest(account=account):
                session = self.session(saved={"sources": {}, "cut_ns": 0})
                session.ready, session.expected_starts = False, 2
                session.cache = SimpleNamespace(account_for_venue=lambda _, found=account: found, orders=list,
                                                **order_indexes(list))
                seen: list = []
                session.start(lambda: seen.append("recorder"))
                session.start(lambda: seen.append("BTC"))
                self.assertEqual((seen, session.ready, session.refused), ([], False, reason))

    def test_a_touched_order_starts_no_source_and_leaves_the_refusal_for_the_runner(self):
        account = SimpleNamespace(calculate_account_state=True)
        for bars, refuses in ((QUIET, False), (minutes(*[("98000.0", "100500.0")] * 4), True)):
            with self.subTest(refused=refuses):
                session = self.session(saved={"sources": {}, "cut_ns": 0})
                session.ready, session.expected_starts, session.warm_at = False, 2, T
                session.last_bar, session.downtime = {IID: LAST}, {IID: bars}
                working = [order()]
                session.cache = SimpleNamespace(account_for_venue=lambda _: account, orders=lambda: list(working),
                                                **order_indexes(lambda: list(working)))
                seen: list = []
                session.start(lambda: seen.append("recorder"))
                session.start(lambda: seen.append("BTC"))
                self.assertEqual((seen, session.ready, bool(getattr(session, "refused", None))),
                                 ([], False, True) if refuses else (["recorder", "BTC"], True, False))
