"""Native readback is checked after the FIFO marker, including adapter error and representation cases."""
import copy
import functools
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import tracemalloc
from types import SimpleNamespace
import unittest
from unittest import mock

from engine import paper_checkpoint as checkpoint, paper_redis
from engine.paper_redis import NativeCache


def account(events, flag=True, total="100 USDT", margin="4 USDT"):
    return SimpleNamespace(events=[SimpleNamespace(event_id=event["event_id"], to_dict=lambda event=event: copy.deepcopy(event))
                                   for event in events],
                           calculate_account_state=flag, balance_total=lambda _: total, balance_free=lambda _: "96 USDT",
                           balance_locked=lambda _: "4 USDT", margins=lambda: {"BTC": margin},
                           account_margins=dict)


class NativeReadbackTests(unittest.TestCase):
    def test_only_adjacent_identical_native_account_events_are_compressed(self):
        a, b = {"event_id": "a", "balance": "100"}, {"event_id": "b", "balance": "101"}
        before = NativeCache._native([account([a, b])])
        self.assertEqual(before, NativeCache._native([account([a, a, b], flag=False)]))
        self.assertNotEqual(before, NativeCache._native([account([a, b, a])]))
        self.assertNotEqual(before, NativeCache._native([account([a])]))

    def test_margins_with_no_event_behind_them_are_not_compared(self):
        # rc7's initialize_positions sets an open position's maintenance margin in memory only, so after a resume
        # the owner's margins and locked balance differ from the account Redis rebuilds (finding 20261115-03).
        a, b = {"event_id": "a", "balance": "100"}, {"event_id": "b", "balance": "101", "margins": []}
        self.assertEqual(NativeCache._native([account([a, b])]),
                         NativeCache._native([account([a, b], total="99 USDT", margin="5 USDT")]))
        self.assertNotEqual(NativeCache._native([account([a, b])]),
                            NativeCache._native([account([a, dict(b, margins=["5 USDT"])])]))

    def test_a_native_accounts_states_are_compared_without_holding_them_all(self):
        """#6713: one dict of a day's states took a run of dense trading past its memory limit at a checkpoint."""
        from nautilus_trader.core import UUID4
        from nautilus_trader.model import (AccountBalance, AccountId, AccountState, AccountType, Currency, InstrumentId,
                                           MarginAccount, MarginBalance, Money)
        usdt = Currency.from_str("USDT")

        def state(ts, initial="1"):
            return AccountState(AccountId("BINANCE-001"), AccountType.MARGIN,
                                [AccountBalance(Money(100, usdt), Money(0, usdt), Money(100, usdt))],
                                [MarginBalance(Money(Decimal(initial), usdt), Money(1, usdt),
                                               InstrumentId.from_str(f"S{n}USDT-PERP.BINANCE")) for n in range(50)],
                                False, UUID4(), ts, ts, None)

        def account(states):
            made = MarginAccount(states[0], True)
            for item in states[1:]:
                made.apply(item)
            return made
        states = [state(ts) for ts in range(200)]
        held = account(states)
        # Native's dict of an account has nothing the comparison leaves out: an upgrade that adds a field fails here.
        whole = held.to_dict()
        self.assertEqual(set(whole), {"calculate_account_state", "events"})
        self.assertEqual(whole["events"], [event.to_dict() for event in held.events])
        self.assertEqual(NativeCache._native([held]), NativeCache._native([account([states[0], *states])]))
        self.assertNotEqual(NativeCache._native([held]), NativeCache._native([account([*states[:-1], state(199, "2")])]))
        del whole
        one = len(json.dumps(states[0].to_dict()))
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        NativeCache._native([held])
        self.assertLess(tracemalloc.get_traced_memory()[1], 100 * one)

    def test_a_native_account_events_text_holds_every_field_of_its_dict(self):
        """#6917: a cut compares the texts. Each field of a state changed alone changes its text; an upgrade whose text leaves
        one out fails here."""
        from nautilus_trader.model import AccountState
        row = {"type": "AccountState", "account_id": "BINANCE-001", "account_type": "MARGIN", "base_currency": "USDT",
               "balances": [{"type": "AccountBalance", "total": "100.00", "locked": "4.00", "free": "96.00", "currency": "USDT"}],
               "margins": [{"type": "MarginBalance", "initial": "1.00", "maintenance": "3.00", "currency": "USDT",
                            "instrument_id": "BTCUSDT-PERP.BINANCE"}],
               "reported": False, "event_id": "ee61f1e0-8cfe-4b78-93cf-b527fe3adda0", "info": {}, "ts_event": 1, "ts_init": 2}
        state = AccountState.from_dict(copy.deepcopy(row))
        self.assertEqual({name: type(value) for name, value in state.to_dict().items()}, {name: type(value) for name, value in row.items()})
        self.assertEqual([set(state.to_dict()[part][0]) for part in ("balances", "margins")], [set(row[part][0]) for part in ("balances", "margins")])
        changes = [((), "account_id", "BINANCE-002"), ((), "account_type", "CASH"), ((), "base_currency", "BTC"), ((), "reported", True),
                   ((), "event_id", "ee61f1e0-8cfe-4b78-93cf-b527fe3adda1"), ((), "info", {"a": 1}), ((), "ts_event", 3), ((), "ts_init", 3),
                   ((), "balances", []), ((), "margins", []), (("balances", 0), "currency", "BTC"), (("margins", 0), "currency", "BTC"),
                   (("margins", 0), "initial", "1.00000001"), (("margins", 0), "maintenance", "3.00000001"),
                   (("margins", 0), "instrument_id", "ETHUSDT-PERP.BINANCE"), (("balances", 0), "locked", ("5.00", "95.00")),
                   (("balances", 0), "total", ("101.00", "97.00"))]
        for path, name, value in changes:
            with self.subTest(path=path, name=name):
                changed = copy.deepcopy(row)
                holder = functools.reduce(lambda part, key: part[key], path, changed)
                holder.update({name: value[0], "free": value[1]} if isinstance(value, tuple) else {name: value})
                made = AccountState.from_dict(changed)
                self.assertNotEqual(made.to_dict(), state.to_dict())
                self.assertNotEqual(repr(made), repr(state))

    def test_an_unfilled_orders_liquidity_side_is_not_compared_and_a_filled_ones_is(self):
        # rc7's Sandbox sets MAKER on a resting limit order without an event; Redis rebuilds it from its events.
        def order(filled, side, status="EXPIRED"):
            return SimpleNamespace(to_dict=lambda: {"client_order_id": "O-1", "filled_qty": filled,
                                                    "liquidity_side": side, "status": status})
        self.assertEqual(NativeCache._native([order("0.000", "MAKER")]),
                         NativeCache._native([order("0.000", "NO_LIQUIDITY_SIDE")]))
        self.assertNotEqual(NativeCache._native([order("0.002", "MAKER", "FILLED")]),
                            NativeCache._native([order("0.002", "TAKER", "FILLED")]))
        self.assertNotEqual(NativeCache._native([order("0.000", "MAKER")]),
                            NativeCache._native([order("0.000", "MAKER", "CANCELED")]))

    def test_a_positions_price_decimals_are_not_compared_and_its_fills_are(self):
        """#6933: a resume may load its contract with more decimals, on which Redis rebuilds it."""
        from nautilus_trader.core import UUID4
        from nautilus_trader.model import (AccountId, ClientOrderId, CryptoPerpetual, Currency, LiquiditySide, OrderFilled, OrderSide,
                                           OrderType, Position, PositionId, Price, Quantity, StrategyId, TradeId, TraderId, VenueOrderId)
        from tests.engine.test_settlement import CONTRACT
        finer = CryptoPerpetual.from_dict(CONTRACT.to_dict() | {"price_precision": 3, "price_increment": "0.001"})
        event = UUID4()

        def position(contract, price):
            return Position(contract, OrderFilled(
                TraderId("P-1"), StrategyId("S-1"), contract.id, ClientOrderId("O-1"), VenueOrderId("1"), AccountId("B-1"), TradeId("1"),
                OrderSide.BUY, OrderType.MARKET, Quantity.from_str("0.002"), Price.from_str(price), Currency.from_str("USDT"),
                LiquiditySide.TAKER, event, 1, 1, False, PositionId("P-1")))
        held = position(CONTRACT, "76000.00")
        self.assertNotEqual(held.to_dict(), position(finer, "76000.00").to_dict())
        self.assertEqual(NativeCache._native([held]), NativeCache._native([position(finer, "76000.00")]))
        self.assertNotEqual(NativeCache._native([held]), NativeCache._native([position(finer, "76000.01")]))

    def test_same_event_uuid_with_changed_payload_refuses(self):
        a, changed = {"event_id": "a", "balance": "100"}, {"event_id": "a", "balance": "99"}
        with self.assertRaises(checkpoint.Refusal):
            NativeCache._native([account([a, changed])])
        both = account([a, changed])  # the owner and Redis alike
        with self.assertRaisesRegex(checkpoint.Refusal, "conflicting payloads"):
            NativeCache.__new__(NativeCache)._accounts_differ([both], [both])

    def test_events_whose_texts_alone_differ_are_the_same(self):
        backend, a, b = NativeCache.__new__(NativeCache), {"event_id": "a", "info": {"x": 1, "y": 2}}, {"event_id": "a", "info": {"y": 2, "x": 1}}
        owned, loaded = account([a]), account([b])
        self.assertNotEqual(repr(owned.events), repr(loaded.events))
        self.assertFalse(backend._accounts_differ([owned], [loaded]))
        self.assertTrue(backend._accounts_differ([owned], [account([dict(b, info={"x": 1, "y": 3})])]))

    def test_successful_marker_does_not_hide_a_failed_earlier_native_write(self):
        backend = NativeCache.__new__(NativeCache)
        backend.trimming = None
        marker = b'unique marker'
        backend.reader = SimpleNamespace(read=lambda _: [marker], load_all=lambda: {
            "accounts": {}, "orders": {}, "positions": {}})
        backend.port = 12345
        with mock.patch("engine.redis_child.command") as save, \
                mock.patch.object(checkpoint, "publish") as publish:
            with self.assertRaisesRegex(checkpoint.Refusal, "readback differs"):
                backend._freeze(marker, [account([{"event_id": "a"}])], {"orders": [], "positions": []})
        save.assert_not_called()
        publish.assert_not_called()


class NativeHealthTests(unittest.TestCase):
    def cache(self, poll=None, returncode=None):
        backend = NativeCache.__new__(NativeCache)
        backend.trimming = None
        backend.port = 12345
        backend.process = SimpleNamespace(poll=lambda: poll, returncode=returncode)
        backend.unanswered = None
        return backend

    def test_a_child_that_answers_is_healthy(self):
        with mock.patch("engine.redis_child.command", return_value=b"PONG") as ping:
            self.cache().health()
        ping.assert_called_once_with(12345, "PING", timeout=2.0)

    def test_an_exited_child_or_one_that_does_not_answer_is_unavailable(self):
        with mock.patch("engine.redis_child.command") as ping:
            with self.assertRaisesRegex(paper_redis.CacheUnavailable, "exited with -9"):
                self.cache(poll=-9, returncode=-9).health()
            ping.assert_not_called()
        for failure in ({"side_effect": ConnectionRefusedError("refused")}, {"side_effect": TimeoutError("timed out")},
                        {"return_value": b"LOADING"}, {"side_effect": OSError("native cache rejected the command")}):
            with self.subTest(failure=failure), mock.patch("engine.redis_child.command", **failure), \
                    mock.patch("time.monotonic", side_effect=[0.0, 10.0, 20.0, 30.0, 40.0]):
                backend = self.cache()
                for _ in range(4):
                    backend.health()
                with self.assertRaisesRegex(paper_redis.CacheUnavailable, "5 in a row over 40 s"):
                    backend.health()

    def test_a_host_stall_that_ends_within_the_window_does_not_end_the_run(self):
        """Release host runs 3 and 4 ended together on 2026-11-20 when the VM stalled and one PING went unanswered."""
        backend = self.cache()
        answers = [TimeoutError("timed out")] * 6 + [b"PONG"] + [TimeoutError("timed out")] * 4
        with mock.patch("engine.redis_child.command", side_effect=answers), \
                mock.patch("time.monotonic", side_effect=[float(t) for t in range(0, 100, 5)]):
            for _ in answers:
                backend.health()
        self.assertEqual(backend.unanswered[1], 4)

    def test_many_quick_misses_alone_and_one_late_miss_alone_do_not_end_the_run(self):
        for clock, misses in (([0.0, 1.0, 2.0, 3.0, 4.0, 5.0], 6), ([0.0, 60.0], 2)):
            with self.subTest(misses=misses), mock.patch("engine.redis_child.command", side_effect=TimeoutError()), \
                    mock.patch("time.monotonic", side_effect=clock):
                backend = self.cache()
                for _ in range(misses):
                    backend.health()

    def test_both_sides_fail_fast_on_a_dead_cache(self):
        """rc7's defaults retry for minutes and `node.dispose()` then never returns (measured 2026-11-15: 92 s)."""
        process = SimpleNamespace(poll=lambda: None)
        opened = []
        with tempfile.TemporaryDirectory() as name, \
                mock.patch("engine.redis_child.start", return_value=(process, 4242)), \
                mock.patch("engine.redis_child.ready", return_value=True), \
                mock.patch.object(paper_redis, "RedisCacheDatabase", side_effect=lambda *args: opened.append(args)):
            backend = NativeCache(Path(name), "identity", "TRADER-001")
            backend.working.cleanup()
        fast = {"connection_timeout": 1, "response_timeout": 1, "number_of_retries": 0, "max_delay": 1}
        self.assertEqual({key: getattr(backend.config, key) for key in fast}, fast)
        self.assertEqual(json.loads(opened[0][3]), {"host": "127.0.0.1", "port": 4242, **fast})
