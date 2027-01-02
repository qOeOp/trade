"""Only retained synthetic facts reach the browser; polling performs no lifecycle action."""
import json
import os
from unittest.mock import patch

from live import host as host_runtime
from live import daily, runs, state, views
from tests.live.test_runs import LiveFixture


class LiveViewFixture(LiveFixture):
    def setUp(self):
        super().setUp()
        with state.serialized(self.root):
            pass
        state.append(self.directory / "lifecycle.jsonl", "prepared", self.run_id, credential_ref="a" * 32)
        state.write_new(self.root / "account.jsonl", b"")
        state.write_new(self.directory / "out" / "events.jsonl", b"")
        self.calls = []
        docker = patch.object(host_runtime, "docker", side_effect=self.docker_view({}, self.calls))
        docker.start()
        self.addCleanup(docker.stop)
        for name in ("maintain_locked", "stop", "launch_locked", "_credentials", "_release_if_resolved", "_recycle"):
            guarded = patch.object(runs, name, side_effect=AssertionError("projection invoked " + name))
            guarded.start()
            self.addCleanup(guarded.stop)

    def files(self):
        return {str(path.relative_to(self.root)): (path.stat().st_mode, path.stat().st_mtime_ns, path.read_bytes())
                for path in self.root.rglob("*") if path.is_file()}

    def native(self, event, **fields):
        state.append(self.directory / "out" / "events.jsonl", event, self.run_id, **fields)

    def account(self, event="preflight", filename="preflight-123.json", **changes):
        payload = {"observed_ns": 123, "credential_binding": self.manifest["credential_binding"],
                   "config": {"canTrade": True, "dualSidePosition": True, "multiAssetsMargin": True},
                   "account": {"assets": [{"asset": "USDT", "walletBalance": "100.12345678",
                                           "availableBalance": "90.12000000"}]},
                   "positions": [], "orders": [], "algo_orders": []}
        payload.update(changes)
        state.write_new(self.directory / "out" / filename, state.encode(payload))
        self.native(event, observation=filename)
        return self.directory / "out" / filename


class LiveViewTests(LiveViewFixture):
    def test_safe_whitelist_and_read_does_not_change_any_file(self):
        self.manifest["config"].update(drawdown_brake="0.1",
                                       duration_seconds=8100, proxy_url="https://SECRET_PROXY", secret="SECRET_CONFIG")
        self.manifest["source"]["secret"] = "SECRET_SOURCE"
        self.manifest["symbols"] = ["BTCUSDT", "币安人生USDT", "SECRET_SYMBOL"]
        (self.directory / "inputs" / "manifest.json").write_bytes(state.encode(self.manifest))
        self.account(reason="SECRET_ACCOUNT")
        self.native("source_shutdown", source_reason="SECRET_REASON")
        self.native("order", reason="SECRET_OUTER", native={"type": "OrderAccepted", "client_order_id": "cid-1",
                    "instrument_id": "BTCUSDT-PERP.BINANCE", "ts_event": 1794000000000000001,
                    "reason": "SECRET_REASON", "tags": ["SECRET_TAG"], "account_id": "SECRET_ACCOUNT_ID",
                    "trader_id": "SECRET_TRADER", "unknown": {"api_key": "SECRET_KEY"}})
        before = self.files()
        result = views.run_view(self.root, self.run_id)
        text = json.dumps(result)
        self.assertNotIn("SECRET", text)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(self.manifest["credential_binding"], text)
        self.assertEqual(result["runtime"]["digest"], "sha256:" + "a" * 64)
        self.assertEqual(result["config"]["duration_seconds"], "8100")
        self.assertEqual(result["symbols"], ["BTCUSDT", "币安人生USDT"])  # a non-ASCII coin is a contract too
        self.assertEqual(result["orders"][0]["ts_event"], "1794000000000000001")
        self.assertEqual(result["account"]["usdt_wallet"], "100.12345678")
        self.assertEqual(before, self.files())
        self.assertTrue(all(len(call) == 3 and call[1] == "inspect" for call in self.calls))

    def test_a_journal_read_again_parses_only_what_was_appended_and_a_rewrite_from_the_start(self):
        path = self.directory / "out" / "events.jsonl"
        for minute in range(views.MAX_MINUTES + 50):
            self.native("minute_result", minute_ns=minute * 60_000_000_000, result="1")
        views._sample(path, "native", journal=True)
        self.native("minute_result", minute_ns=10**15, result="2")
        with patch.object(views, "_row", wraps=views._row) as parsed:
            again = views._sample(path, "native", journal=True)
        self.assertEqual(parsed.call_count, 1, "a run that never ends costs a request what it appended, not its length")
        views._READS.clear()
        whole = views._sample(path, "native", journal=True)
        self.assertEqual((again.lines, again.data), (whole.lines, whole.data))
        self.assertEqual(again.data[-1]["result"], "2")
        text = path.read_bytes()  # the same file rewritten where the last read ended: read from the start
        with path.open("r+b") as stream:
            at = text.rindex(b'"2"')
            stream.write(text[:at] + b'"4"' + text[at + 3:])
        with patch.object(views, "_row", wraps=views._row) as parsed:
            rewritten = views._sample(path, "native", journal=True)
        self.assertGreater(parsed.call_count, views.MAX_MINUTES)
        views._READS.clear()
        self.assertEqual(rewritten.data[-1]["result"], "4")
        self.assertEqual(rewritten.data, views._sample(path, "native", journal=True).data)

    def test_a_manifest_without_its_runtime_or_config_is_shown_invalid_with_what_it_does_say(self):
        self.launch_record()
        for name in ("runtime", "config"):
            (self.directory / "inputs" / "manifest.json").write_bytes(
                state.encode({key: value for key, value in self.manifest.items() if key != name}))
            with patch.object(host_runtime, "docker", side_effect=self.docker_view(self.inspected(running=True), [])):
                found = views.run_view(self.root, self.run_id)
            self.assertEqual([row["state"] for row in found["evidence"] if row["source"] == "inputs"], ["invalid"], name)
            self.assertEqual((found["host"]["state"], found["host"]["account_owned"]), (None, True))
            self.assertEqual(found["candidate"]["strategy_id"], "example")

    def test_a_running_runs_journal_is_read_only_by_the_kept_read(self):
        # The whole-journal reader (state.journal) of the host view cost a page read the run's length, not its growth.
        self.launch_record()
        self.native("minute_result", minute_ns=1, result="1")
        with patch.object(host_runtime, "docker", side_effect=self.docker_view(self.inspected(running=True), [])), \
                patch.object(state, "journal", wraps=state.journal) as whole:
            self.assertEqual(views.run_view(self.root, self.run_id)["host"]["state"], "running")
        self.assertNotIn("events.jsonl", [call.args[0].name for call in whole.call_args_list])

    def test_minute_results_keep_journal_order_and_unknowns_and_drop_damaged_rows(self):
        self.native("minute_result", minute_ns=60_000_000_000, result="-2.50000000")
        self.native("minute_result", minute_ns=120_000_000_000, result=None)
        self.native("minute_result", minute_ns="SECRET", result="1")
        self.native("minute_result", minute_ns=180_000_000_000, result="SECRET_TEXT")
        self.native("socket_state", state="CONNECTED")
        result = views.run_view(self.root, self.run_id)
        self.assertEqual(result["minute_results"], [["60000000000", "-2.50000000"], ["120000000000", None],
                                                    ["180000000000", None]])
        self.assertNotIn("SECRET", json.dumps(result))

    def test_a_journal_longer_than_a_sample_is_read_whole_and_keeps_its_first_and_latest_rows(self):
        self.native("equity_peak", equity="100", observed_ns=1)
        self.native("order", native={"type": "OrderFilled", "last_qty": "0.001"})
        rows = [state.encode({"event": "minute_result", "run_id": self.run_id, "observed_ns": 2 + minute,
                              "minute_ns": minute * 60_000_000_000, "result": str(minute)}) for minute in range(50)]
        with (self.directory / "out" / "events.jsonl").open("ab") as stream:
            stream.write(b"".join(rows))
        self.native("equity_peak", equity="104", observed_ns=60)
        self.native("clean_stop", observed_ns=61)
        with patch.object(views, "MAX_BYTES", 1024), patch.object(views, "MAX_MINUTES", 3):
            result = views.run_view(self.root, self.run_id)
        self.assertEqual(next(row for row in result["evidence"] if row["source"] == "native")["state"], "complete")
        self.assertEqual(result["minute_results"], [[str(minute * 60_000_000_000), str(minute)] for minute in (47, 48, 49)])
        self.assertEqual((result["brake"]["start"], result["brake"]["peak"]), ("100", "104"))
        self.assertEqual(result["orders"][0]["event_ref"], {"source": "native", "cursor": "1"})  # its line in the journal
        self.assertEqual(result["terminal"], {"event": "clean_stop", "observed_ns": "61", "source_failed": None})

    def test_a_working_order_and_an_open_position_keep_their_facts_after_leaving_the_row_window(self):
        def order(client, event, **fields):
            self.native("order", native={"type": event, "client_order_id": client, **fields})
        self.native("position", native={"type": "PositionOpened", "position_id": "eth", "signed_qty": 0.1,
                                        "quantity": "0.100"})
        self.native("position", native={"type": "PositionOpened", "position_id": "gone", "signed_qty": 0.1})
        self.native("position", native={"type": "PositionClosed", "position_id": "gone", "signed_qty": 0})
        order("stop", "OrderInitialized", order_side="SELL", order_type="STOP_MARKET", trigger_price="3000")
        order("stop", "OrderAccepted")
        order("stop", "OrderUpdated", trigger_price="3100")
        order("stop", "OrderUpdated", quantity="0.1")
        order("done", "OrderInitialized", order_side="BUY")
        order("done", "OrderCanceled")
        for n in range(3):
            order(f"o{n}", "OrderFilled", order_side="BUY")
            self.native("position", native={"type": "PositionChanged", "position_id": "btc", "signed_qty": n + 1})
        with patch.object(views, "MAX_ROWS", 3):
            result = views.run_view(self.root, self.run_id)
        self.assertEqual([(row.get("client_order_id"), row["event_type"]) for row in result["orders"]],
                         [("stop", "OrderInitialized"), ("stop", "OrderUpdated"), ("stop", "OrderUpdated"),
                          ("o0", "OrderFilled"), ("o1", "OrderFilled"), ("o2", "OrderFilled")])
        self.assertEqual(result["orders"][1]["trigger_price"], "3100")
        self.assertEqual([row["position_id"] for row in result["positions"]], ["eth", "btc", "btc", "btc"])
        self.assertEqual(result["positions"][0]["quantity"], "0.100", "the native quantity, as written")

    def test_orders_and_positions_beyond_the_journal_window_keep_only_those_not_ended(self):
        # #4996: a working stop older than the kept rows stays; an order ended long ago never comes back as working.
        def order(client, event, **fields):
            self.native("order", native={"type": event, "client_order_id": client, **fields})
        order("first", "OrderInitialized", order_side="BUY", order_type="MARKET")
        order("first", "OrderFilled", order_side="BUY", ts_event=1)
        self.native("position", native={"type": "PositionOpened", "position_id": "old", "signed_qty": 1})
        self.native("position", native={"type": "PositionClosed", "position_id": "old", "signed_qty": 0})
        order("stop", "OrderInitialized", order_side="SELL", order_type="STOP_MARKET", trigger_price="3000")
        order("stop", "OrderAccepted")
        order("limit", "OrderInitialized", order_side="BUY", order_type="LIMIT", quantity="0.002")
        order("limit", "OrderFilled", last_qty="0.001")  # filled in part: still working at Binance
        order("whole", "OrderInitialized", order_side="BUY", order_type="LIMIT", quantity="0.002")
        order("whole", "OrderFilled", last_qty="0.001")
        order("whole", "OrderFilled", last_qty="0.001")
        self.native("position", native={"type": "PositionOpened", "position_id": "eth", "signed_qty": 0.1})
        for n in range(6):
            order(f"o{n}", "OrderInitialized", order_side="BUY")
            order(f"o{n}", "OrderCanceled")
            self.native("position", native={"type": "PositionOpened", "position_id": f"p{n}", "signed_qty": 1})
            self.native("position", native={"type": "PositionClosed", "position_id": f"p{n}", "signed_qty": 0})
        with patch.object(views, "MAX_MINUTES", 3), patch.object(views, "MAX_ROWS", 3):
            views._READS.clear()
            result = views.run_view(self.root, self.run_id)
        self.assertEqual({row["client_order_id"]: row["open"] for row in result["orders"]},
                         {"stop": True, "limit": True, "o4": False, "o5": False}, "one filled in part has not ended")
        self.assertEqual({row.get("left") for row in result["orders"] if row["client_order_id"] == "limit"}, {"0.001"})
        self.assertFalse(any("left" in row for row in result["orders"] if row["client_order_id"] != "limit"))
        self.assertEqual([(row.get("client_order_id"), row["event_type"]) for row in result["orders"]],
                         [("stop", "OrderInitialized"), ("stop", "OrderAccepted"), ("limit", "OrderInitialized"),
                          ("limit", "OrderFilled"), ("o4", "OrderCanceled"),
                          ("o5", "OrderInitialized"), ("o5", "OrderCanceled")])
        self.assertEqual(result["orders"][0]["order_type"], "STOP_MARKET")
        self.assertEqual([row["event_ref"]["cursor"] for row in result["orders"][:4]], ["4", "5", "6", "7"])
        self.assertEqual([(row["position_id"], row["event_type"]) for row in result["positions"]],
                         [("eth", "PositionOpened"), ("p4", "PositionClosed"), ("p5", "PositionOpened"),
                          ("p5", "PositionClosed")])

    def test_daily_fills_count_every_fill_of_the_journal(self):
        # #5001: the daily summary counts fills, not the latest order rows shown.
        day = 86_400 * 10**9
        for n in range(5):
            self.native("order", native={"type": "OrderFilled", "client_order_id": f"o{n}", "ts_event": day * (n // 3)})
        self.native("order", native={"type": "OrderFilled", "client_order_id": "x", "ts_event": "SECRET"})
        with patch.object(views, "MAX_MINUTES", 2), patch.object(views, "MAX_ROWS", 1):
            views._READS.clear()
            result = views.run_view(self.root, self.run_id)
            self.native("order", native={"type": "OrderFilled", "client_order_id": "o5", "ts_event": day})
            again = views.run_view(self.root, self.run_id)  # read on from where the last read stopped
        self.assertEqual(result["daily_fills"], {"1970-01-01": 3, "1970-01-02": 2})
        self.assertEqual(again["daily_fills"], {"1970-01-01": 3, "1970-01-02": 3})

    def test_an_order_is_open_as_the_journal_leaves_it_now_on_the_rows_an_earlier_read_kept(self):
        def order(event, **fields):
            self.native("order", native={"type": event, "client_order_id": "stop", **fields})
            return [(row["open"], row.get("left")) for row in views.run_view(self.root, self.run_id)["orders"]]
        order("OrderInitialized", order_side="SELL", order_type="STOP_MARKET", trigger_price="3000", quantity="0.003")
        self.assertEqual(order("OrderAccepted"), [(True, None)] * 2)
        self.assertEqual(order("OrderFilled", last_qty="0.001"), [(True, "0.002")] * 3)
        self.assertEqual(order("OrderUpdated", quantity="0.0010001"), [(True, "0.0000001")] * 4)
        self.assertEqual(order("OrderFilled", last_qty="0.0000001"), [(False, None)] * 5)
        self.native("order", native={"type": "OrderInitialized", "client_order_id": "unsized", "quantity": "1"})
        self.native("order", native={"type": "OrderFilled", "client_order_id": "unsized"})
        self.assertFalse(views.run_view(self.root, self.run_id)["orders"][-1]["open"], "without a fill's size it ends it")

    def test_a_read_that_stops_at_a_cut_line_leaves_the_kept_read_as_it_was(self):
        path = self.directory / "out" / "events.jsonl"
        self.native("order", native={"type": "OrderInitialized", "client_order_id": "stop", "quantity": "0.003"})
        for _ in range(3):
            self.native("minute_result", minute_ns=1, result="1")
        self.native("entries_closed", reason="unverified")
        with patch.object(views, "MAX_MINUTES", 2), patch.object(views, "MAX_ROWS", 1):
            views._sample(path, "native", journal=True)
            self.native("order", native={"type": "OrderFilled", "client_order_id": "stop", "last_qty": "0.001"})
            self.native("minute_result", minute_ns=2, result="2")
            self.native("entries_opened", reasons=["unverified"])
            whole = path.read_bytes()
            path.write_bytes(whole[:-1])
            self.assertEqual(views._sample(path, "native", journal=True).status, "cut")
            path.write_bytes(whole)
            again = views._sample(path, "native", journal=True)
            views._READS.clear()
            fresh = views._sample(path, "native", journal=True)
        self.assertEqual((again.lines, again.standing, again.data), (fresh.lines, fresh.standing, fresh.data))
        self.assertIn("0.002", again.standing.values())

    def gate(self):
        with patch.object(views, "MAX_ROWS", 3), patch.object(views, "MAX_MINUTES", 3):
            return views.run_view(self.root, self.run_id)

    def test_a_closing_for_the_rest_of_the_run_is_kept_beyond_any_number_of_reconnects(self):
        self.native("entries_closed", reason="disconnected")
        self.native("entries_opened", reasons=["disconnected"])
        self.native("entries_closed", reason="account_mode")
        for _ in range(3):  # each read goes on from the last
            for _ in range(5):
                self.native("entries_closed", reason="disconnected")
                self.native("entry_held", reasons=["account_mode", "disconnected"])
            self.assertEqual([(row["event"], row["reasons"]) for row in self.gate()["gate"]],
                             [("entries_closed", ["disconnected"]), ("entries_opened", ["disconnected"]),
                              ("entries_closed", ["account_mode"])]
                             + [("entries_closed", ["disconnected"])] * 3)

    def test_a_missing_bar_names_its_contract(self):
        self.native("entries_closed", reason="bars_missing", bar_type="ETHUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL")
        self.assertEqual(self.gate()["gate"][-1]["symbol"], "ETHUSDT")

    def test_a_reopening_keeps_the_closing_it_answers_and_the_closings_after_it(self):
        # #4363, #5001: a reopening is told only after a closing that was, however many reconnects are between them.
        self.native("entries_closed", reason="unverified")
        self.native("connection_lost")
        self.native("entries_held", reasons=["unverified"])
        for _ in range(5):
            self.native("entries_closed", reason="disconnected")
        self.native("entries_opened", reasons=["unverified"])
        from live import notify_gate
        self.assertIn("entries are open", notify_gate.gate_messages(self.gate(), "run")[-1][1])
        self.native("entries_closed", reason="bars_missing")
        self.assertEqual([(row["event"], row["reasons"]) for row in self.gate()["gate"]],
                         [("entries_closed", ["unverified"]), ("connection_lost", []), ("entries_held", ["unverified"]),
                          ("entries_closed", ["disconnected"]), ("entries_opened", ["unverified"]),
                          ("entries_closed", ["bars_missing"])])
        self.native("entries_opened", reasons=["bars_missing"])
        self.assertEqual([row["event"] for row in self.gate()["gate"]], ["entries_opened", "entries_closed", "entries_opened"])

    def test_what_was_foreign_is_shown_gone_while_entries_stay_closed(self):
        self.native("entries_closed", reason="bars_missing")
        self.native("entries_closed", reason="foreign", symbol="ETHUSDT")
        self.native("foreign_gone", reasons=["bars_missing"])
        self.assertEqual([(row["event"], row["reasons"]) for row in self.gate()["gate"]],
                         [("entries_closed", ["bars_missing"]), ("entries_closed", ["foreign"]), ("foreign_gone", ["bars_missing"])])

    def test_a_check_binance_does_not_answer_is_told_and_its_end(self):
        """#6912"""
        from live import notify_gate
        self.native("account_unread", seconds=600)
        self.native("account_read")
        texts = [text for _, text in notify_gate.gate_messages(views.run_view(self.root, self.run_id), "run")]
        self.assertEqual(len(texts), 2)
        self.assertIn("no usable answer", texts[0])
        self.assertIn("answers the run's account check again", texts[1])

    def test_an_entry_denied_alone_is_told_for_each_cause_once_a_minute_each(self):
        """#6816; the owner, 2026-12-31: with a notice."""
        from live import notify_gate
        self.assertEqual(set(notify_gate.DENIED), views.TOLD_DENIALS)
        self.native("entry_denied", detail="entry_hold_expired")
        for detail in (*sorted(notify_gate.DENIED), *sorted(notify_gate.DENIED)):
            self.native("entry_denied", detail=detail)
        texts = [text for _, text in notify_gate.gate_messages(views.run_view(self.root, self.run_id), "run")]
        self.assertEqual(len(texts), len(notify_gate.DENIED))
        for detail in notify_gate.DENIED:
            self.assertEqual(sum(notify_gate.DENIED[detail] in text for text in texts), 1)
        self.native("entries_opened", reasons=["unverified"])  # what a smaller position closed
        self.assertIn("entries are open", notify_gate.gate_messages(views.run_view(self.root, self.run_id), "run")[-1][1])
        self.native("entry_denied", detail="entry_position_smaller")  # again within the minute
        self.assertEqual(len(notify_gate.gate_messages(views.run_view(self.root, self.run_id), "run")), len(notify_gate.DENIED) + 1)
        self.native("entries_opened", reasons=["unverified"])
        self.assertIn("entries are open", notify_gate.gate_messages(views.run_view(self.root, self.run_id), "run")[-1][1])

    def test_a_contract_not_trading_stays_closed_through_reopenings_until_it_trades_or_a_new_start(self):
        # #6774: entries on it alone are closed, whatever closes and reopens the run's.
        def halt(symbol, status):
            self.native("entries_closed", reason="contract_status", symbol=symbol, status=status)
        halt("ETHUSDT", "SETTLING")
        halt("BTCUSDT", None)
        for _ in range(5):
            self.native("entries_closed", reason="disconnected")
            self.native("entries_opened", reasons=["disconnected"])
        both = [{"symbol": "BTCUSDT", "status": None}, {"symbol": "ETHUSDT", "status": "SETTLING"}]
        self.assertEqual(self.gate()["halted"], both)
        self.native("entries_checking", reasons=["unverified"], symbol="ETHUSDT", status="TRADING")
        self.assertEqual(self.gate()["halted"], both[:1])
        self.assertEqual(self.gate()["gate"][-1]["event"], "entries_checking")
        self.native("resuming", held=False)  # the new process reads the statuses and journals the halt again
        self.assertEqual(self.gate()["halted"], [])

    def test_a_contract_whose_terms_changed_stays_closed_until_a_new_start_and_is_told_with_both_values(self):
        """#6931"""
        from live import notify_gate
        changes = "price_increment: loaded 0.10, exchange 0.01; min_notional: loaded 50, exchange 1E+2"
        self.native("entries_closed", reason="contract_status", symbol="ETHUSDT", status="TERMS_CHANGED", detail=changes)
        for _ in range(2):
            self.native("entry_denied", detail="entry_terms_changed")
        self.native("entries_closed", reason="contract_status", symbol="ETHUSDT", status="BREAK")
        self.native("entries_checking", reasons=["unverified"], symbol="ETHUSDT", status="TRADING")
        self.assertEqual(self.gate()["halted"], [{"symbol": "ETHUSDT", "status": "TERMS_CHANGED"}])
        told = [text for _, text in notify_gate.gate_messages(views.run_view(self.root, self.run_id), "run") if "trading rules" in text]
        self.assertEqual(len(told), 1)
        self.assertIn(f"of ETHUSDT ({changes})", told[0])
        self.native("resuming", held=False)
        self.assertEqual(self.gate()["halted"], [])

    def test_the_entry_gate_shows_known_reasons_only(self):
        self.native("entries_closed", reason="disconnected", socket="BINANCE wss://fstream.binance.com/ws")
        self.native("entries_checking", reasons=["unverified"])
        self.native("entries_opened", reasons=["unverified", "SECRET"])
        self.native("comparison", agreed=True)
        self.native("connection_lost", socket="BINANCE wss://fstream.binance.com/ws", seconds=60)
        self.native("orphan_orders", orders=["O-7"], seconds=600)
        self.native("stops_exceed_position", symbol="BTCUSDT", position="P-1")
        self.native("stop_denied", symbol="BTCUSDT", position_id="P-1")
        self.native("contract_settled", symbol="ETHUSDT", observation="settlement-account-1.json")
        self.native("entries_closed", reason="contract_status", status="SETTLING", symbol="SECRET symbol")
        self.native("entries_closed", reason="contract_status", status="SECRET status")
        result = views.run_view(self.root, self.run_id)
        self.assertEqual([(row["event"], row["reasons"]) for row in result["gate"]],
                         [("entries_closed", ["disconnected"]), ("entries_opened", ["unverified"]), ("connection_lost", []),
                          ("orphan_orders", []), ("stops_exceed_position", []), ("stop_denied", []), ("contract_settled", []),
                          ("entries_closed", ["contract_status"]), ("entries_closed", ["contract_status"])])
        self.assertEqual([row["status"] for row in result["gate"][-2:]], ["SETTLING", None])
        self.assertEqual([row["symbol"] for row in result["gate"][-3:]], ["ETHUSDT", None, None])
        self.assertNotIn("SECRET", json.dumps(result))

    def test_the_brake_and_key_checks_show_known_values_only(self):
        self.native("equity_peak", equity="104.5", observed_ns=1)
        self.native("equity_peak", equity="SECRET", observed_ns=2)
        self.native("drawdown_brake", equity="88", peak="104", drawdown="0.1538", observation="brake-account-3.json")
        state.append(self.directory / "lifecycle.jsonl", "key_check_failed", self.run_id, code="NOT_A_CODE")
        result = views.run_view(self.root, self.run_id)
        self.assertEqual(result["brake"]["start"], "104.5")  # the first: the equity it armed with
        self.assertEqual(result["brake"]["peak"], None)  # the latest peak is unreadable, not an older one
        self.assertEqual({key: result["brake"]["fired"][key] for key in ("equity", "peak", "drawdown")},
                         {"equity": "88", "peak": "104", "drawdown": "0.1538"})
        self.assertEqual([(row["event"], row["code"]) for row in result["key_checks"]], [("key_check_failed", None)])
        self.assertNotIn("SECRET", json.dumps(result))

    def test_the_daily_comparison_shows_its_latest_record(self):
        self.assertIsNone(views.run_view(self.root, self.run_id)["compare"])
        daily.write_record(self.root, self.run_id, {"day": "2026-11-11", "state": "done", "unexplained_count": 0})
        self.assertEqual(views.run_view(self.root, self.run_id)["compare"],
                         {"format": daily.FORMAT, "day": "2026-11-11", "state": "done", "unexplained_count": 0})

    def test_the_strategys_runtime_failures_show_as_papers_and_a_symlink_is_never_read(self):
        """Doctor finding 20261113-120: the runner writes runtime_failures.jsonl and the page shows it."""
        self.assertEqual(views.run_view(self.root, self.run_id)["failures"], [])
        record = {"format": "runtime-failure", "stage": "on_bar", "exception_type": "ZeroDivisionError",
                  "instrument_id": "BTCUSDT-PERP.BINANCE", "code": None, "message": "division by zero",
                  "traceback": "Traceback ...", "count": 2}
        receipts = self.directory / "out" / "runtime_failures.jsonl"
        receipts.write_text(json.dumps(record) + "\n" + json.dumps(record)[:30], encoding="utf-8")
        self.assertEqual(views.run_view(self.root, self.run_id)["failures"], [record])
        receipts.unlink()
        receipts.symlink_to(self.credentials)
        result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["failures"])
        self.assertNotIn("example-secret", json.dumps(result))

    def test_restarts_show_interruptions_starts_again_and_the_control_limit(self):
        self.native("interrupted")
        self.native("resuming", held=True)
        self.native("venue_flat_while_held", observation="held-account-1.json")
        self.native("rewarming")
        self.native("warmup", at_ns=1)
        self.native("rewarming", retry=True)
        state.append(self.directory / "lifecycle.jsonl", "restart_limited", self.run_id)
        result = views.run_view(self.root, self.run_id)
        self.assertEqual([(row["event"], row["held"], row["retry"]) for row in result["restarts"]],
                         [("interrupted", None, False), ("resuming", True, False), ("venue_flat_while_held", None, False),
                          ("rewarming", None, False), ("warmup", None, False), ("rewarming", None, True),
                          ("restart_limited", None, False)])

    def test_an_interruption_before_the_account_was_read_names_both_causes(self):
        """#7165: also after an earlier start that had read it; one that holds had."""
        for verified in (None, "started", None, "held"):
            self.native("connecting", mode="run")
            if verified:
                self.native(verified, mode="run")
            self.native("interrupted")
        self.native("connecting", mode="reconcile")
        self.native("reconciled", mode="reconcile")
        self.native("interrupted")
        rows = [row for row in views.run_view(self.root, self.run_id)["restarts"] if row["event"] == "interrupted"]
        self.assertEqual([row.get("text") for row in rows], [views.UNCONNECTED_TEXT, None] * 2 + [None])

    def test_an_interruption_says_whether_its_own_start_reported_a_finding(self):
        for end, found, gated in (("interrupted", 1, 0), ("interrupted", None, None), ("interrupted", 1, 1), ("rewarming", 2, 1),
                                  (None, 1, 0), ("interrupted", 0, 0)):  # no end: killed once it had journalled its findings
            self.native("preflight", mode="run")
            self.native("resuming", held=False)
            if found is not None:
                self.native("source_findings", finding_count=found, entry_gate_findings=gated)
            if end:
                self.native(end)
        told = [(index, row["event"]) for index, row in enumerate(views.run_view(self.root, self.run_id)["restarts"]) if row.get("finding")]
        self.assertEqual(told, [(1, "interrupted"), (7, "rewarming"), (9, "resuming")])

    def test_a_start_that_only_finishes_a_begun_stop_says_so(self):
        self.native("preflight", mode="run")
        self.native("resuming", held=False)
        self.native("stopping", reason="drawdown")
        self.native("preflight", mode="run")
        self.native("resuming", held=True)
        rows = views.run_view(self.root, self.run_id)["restarts"]
        self.assertEqual([row["event"] for row in rows], ["resuming", "finishing"])
        self.assertFalse(any("text" in row for row in rows), "neither holds what it found")

    def test_a_start_after_a_refused_close_finishes_only_one_left_unjudged(self):
        for judged, shown in ((True, "resuming"), (False, "finishing")):
            self.native("preflight", mode="run")
            self.native("close_refused", client_order_id=f"O-{judged}")
            if judged:
                self.native("close_unneeded", client_order_id=f"O-{judged}")
            self.native("resuming", held=True)
            self.assertEqual(views.run_view(self.root, self.run_id)["restarts"][-1]["event"], shown)

    def test_a_held_starts_verdicts_show_only_checked_values(self):
        self.native("resuming", held=True)
        self.native("held_uncovered", holding=1, entries=[{"symbol": "BTCUSDT", "side": "LONG"}], entries_kept=True,
                    unreadable=False, observation="held-account-1.json",
                    positions=[{"symbol": "BTCUSDT", "side": "LONG", "position": "0.002", "stops": "0"},
                               {"symbol": "币安人生USDT", "side": "SHORT", "position": "-3", "stops": "3"},
                               {"symbol": "<script>", "side": "UP", "position": "x", "stops": None}, "junk"])
        self.native("held_covered", holding=1, observation="held-account-2.json")
        rows = views.run_view(self.root, self.run_id)["restarts"]
        self.assertEqual([row["event"] for row in rows], ["resuming", "held_uncovered", "held_covered"])
        self.assertNotIn("uncovered", rows[0])
        self.assertEqual({key: rows[1][key] for key in ("holding", "uncovered", "entries", "entries_kept", "unreadable")},
                         {"holding": 1, "entries": 1, "entries_kept": True, "unreadable": False, "uncovered": [
                             {"symbol": "BTCUSDT", "side": "LONG", "position": "0.002", "stops": "0"},
                             {"symbol": "币安人生USDT", "side": "SHORT", "position": "-3", "stops": "3"},
                             {"symbol": None, "side": None, "position": None, "stops": None}]})
        self.assertEqual((rows[2]["holding"], rows[2]["uncovered"], rows[2]["entries"]), (1, [], 0))
        # The words Telegram and the page both say it in.
        self.assertEqual([row["text"] for row in rows], [views.HELD_TEXT, (
            "has a position with NO STOP at Binance: BTCUSDT LONG 0.002 (stops 0); 币安人生USDT SHORT -3 (stops 3); "
            "? ? ? (stops ?). Nothing will close it: the run only observes while it holds. Close it or place a stop at "
            "Binance now. It also could NOT cancel 1 inherited entry order(s): they are still working at Binance. A "
            "fill has no stop: cancel them at Binance now."), views.HELD_COVERED])

    def test_a_hold_beside_a_settlement_does_not_promise_to_trade_again(self):
        def held():
            self.native("resuming", held=True)
            self.native("held_covered", holding=0)
            result = views.run_view(self.root, self.run_id)
            return [("trades again by itself" in row["text"], "the run ends" in row["text"], row["settled"])
                    for row in result["restarts"][-2:]], [row["held"] for row in result["gate"]]

        def position(symbol, kind, n=0):
            self.native("position", native={"type": f"Position{kind}", "instrument_id": f"{symbol}-PERP.BINANCE",
                                            "position_id": f"P-{symbol}-{n}"})

        position("BTCUSDT", "Opened")
        position("ETHUSDT", "Opened")
        self.native("contract_settled", symbol="BTCUSDT")
        self.native("contract_settled", symbol=["damaged"])
        position("BTCUSDT", "Closed")  # booked
        for n in range(views.MAX_ROWS):  # past the closed position's rows
            position("SOLUSDT", "Closed", n)
        self.assertEqual(held(), ([(True, False, False)] * 2, [False, False]))
        self.native("contract_settled", symbol="ETHUSDT")
        self.assertEqual(held(), ([(False, True, True)] * 2, [False, False, True]))
        self.native("resuming", held=False)
        self.native("stopping", reason="requested")
        self.native("resuming", held=True)  # finishes that stop: it closes what is open
        self.native("contract_settled", symbol="ETHUSDT")
        self.assertEqual([row["held"] for row in views.run_view(self.root, self.run_id)["gate"]], [False, False, True, None])

    def test_partial_fill_is_only_an_event_and_never_a_filled_order_or_position(self):
        self.native("order", native={"type": "OrderSubmitted", "client_order_id": "entry-1"})
        self.native("order", native={"type": "OrderAccepted", "client_order_id": "entry-1"})
        self.native("order", native={"type": "OrderFilled", "client_order_id": "entry-1", "order_side": "BUY",
                                     "last_qty": "0.001", "last_px": "70000.00", "quantity": "0.003",
                                     "status": "FILLED", "ts_event": 123})
        result = views.run_view(self.root, self.run_id)
        self.assertEqual([row["open"] for row in result["orders"]], [True] * 3)  # 0.001 of 0.003
        order = result["orders"][-1]
        self.assertEqual(order["event_type"], "OrderFilled")
        self.assertEqual(order["last_qty"], "0.001")
        self.assertNotIn("status", order)
        self.assertEqual(result["positions"], [])  # no position events, not a zero position
        self.assertIsNone(result["account"])

    def test_malformed_tail_hides_even_preceding_terminal_and_fills(self):
        self.account(event="clean_stop", filename="final-account-123.json")
        self.native("order", native={"type": "OrderFilled", "last_qty": "0.001"})
        with (self.directory / "out" / "events.jsonl").open("ab") as stream:
            stream.write(b'{"event":"unresolved"')
        before = self.files()
        result = views.run_view(self.root, self.run_id)
        for key in ("terminal", "orders", "positions", "account"):
            self.assertIsNone(result[key])
        self.assertFalse(result["complete"])
        self.assertEqual(before, self.files())

    def test_native_change_between_reads_is_unknown(self):
        self.account(event="clean_stop", filename="final-account-123.json")
        original = views._sample
        reads = []

        def sample(path, source, **kwargs):
            value = original(path, source, **kwargs)
            if source == "native" and not reads:
                reads.append(source)
                self.native("unresolved", reason="SECRET_RACE")
            return value

        with patch.object(views, "_sample", side_effect=sample):
            result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["terminal"])
        self.assertIsNone(result["account"])
        self.assertIsNone(result["orders"])
        self.assertIsNone(result["host"]["state"])
        self.assertEqual(next(row for row in result["evidence"] if row["source"] == "native")["state"], "changed")

    def test_account_change_between_reads_is_unknown(self):
        path = self.account()
        original = views._sample
        reads = []

        def sample(target, source, **kwargs):
            value = original(target, source, **kwargs)
            if source == "account_observation" and not reads:
                reads.append(source)
                path.write_bytes(state.encode({"observed_ns": 124}))
            return value

        with patch.object(views, "_sample", side_effect=sample):
            result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["account"])
        self.assertEqual(next(row for row in result["evidence"] if row["source"] == "account_observation")["state"], "changed")

    def test_every_way_a_file_changes_after_its_read_began_is_seen_when_it_is_checked_again(self):
        path = self.directory / "out" / "sample.json"
        path.write_bytes(b'{"observed_ns":1}')

        def rewritten():  # the same size, its modification time put back
            before = path.stat()
            while path.stat().st_ctime_ns == before.st_ctime_ns:
                path.write_bytes(b'{"observed_ns":2}')
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))

        def replaced():
            before, other = path.stat(), path.with_name("other")
            other.write_bytes(path.read_bytes())
            os.utime(other, ns=(before.st_atime_ns, before.st_mtime_ns))
            other.replace(path)

        def linked():
            path.rename(path.with_name("moved"))
            path.symlink_to("moved")

        for change in (rewritten, replaced, linked):
            with self.subTest(change.__name__):
                sample = views._sample(path, "native")
                views._recheck(sample)
                self.assertEqual(sample.status, "complete")
                change()
                views._recheck(sample)
                self.assertEqual((sample.status, sample.data), ("changed", None))
        opened = os.open

        def replaced_once_open(*args):
            descriptor = opened(*args)
            with patch.object(views.os, "open", opened):
                other = path.with_name("other")
                other.write_bytes(b"{}")
                other.replace(path)
            return descriptor
        path.unlink()
        path.write_bytes(b"{}")
        with patch.object(views.os, "open", side_effect=replaced_once_open):
            sample = views._sample(path, "native")
        views._recheck(sample)
        self.assertEqual(sample.status, "changed", "what was read is no longer what the path names")
        journal, read = self.directory / "out" / "events.jsonl", views._journal

        def appended(*args):
            result = read(*args)
            self.native("order")
            return result
        with patch.object(views, "_journal", side_effect=appended):
            sample = views._sample(journal, "native", journal=True)
        views._recheck(sample)
        self.assertEqual(sample.status, "changed", "a row written while it was read")

    def test_observation_cannot_name_a_credential_or_follow_a_symlink(self):
        self.native("preflight", observation="../../credentials.json")
        result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["account"])
        (self.directory / "out" / "preflight-123.json").symlink_to(self.credentials)
        self.native("preflight", observation="preflight-123.json")
        result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["account"])
        self.assertNotIn("example-key", json.dumps(result))

    def test_terminal_release_and_archive_remain_independent(self):
        self.launch_record()
        self.account(event="clean_stop", filename="final-account-123.json")
        result = views.run_view(self.root, self.run_id)
        self.assertEqual(result["terminal"]["event"], "clean_stop")
        self.assertTrue(result["host"]["account_owned"])
        self.assertTrue(result["host"]["started"])  # it ran: a later start is a restart (control.execute)
        self.assertFalse(result["custody"]["released"])
        self.assertFalse(result["custody"]["archived"])
        self.assertTrue(result["account"]["venue_flat"])
        state.append(self.root / "account.jsonl", "released", self.run_id, reason="native_and_venue_flat")
        state.append(self.directory / "lifecycle.jsonl", "recycled", self.run_id, state="clean_stopped", exit_code=0)
        result = views.run_view(self.root, self.run_id)
        self.assertTrue(result["custody"]["released"])
        self.assertTrue(result["custody"]["archived"])
        self.assertFalse(result["host"]["account_owned"])

    def test_prior_terminal_and_archive_do_not_describe_a_later_launch(self):
        self.account(event="clean_stop", filename="final-account-123.json")
        state.append(self.directory / "lifecycle.jsonl", "recycled", self.run_id, state="clean_stopped", exit_code=0)
        self.launch_record(mode="reconcile")
        result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["terminal"])
        self.assertFalse(result["custody"]["archived"])
        self.assertIsNone(result["account"]["venue_flat"])

    def test_venue_flat_at_reconcile_start_or_end_is_observed_without_releasing_custody(self):
        self.launch_record(mode="reconcile")
        for prefix in ("preflight", "final-account"):
            with self.subTest(prefix=prefix):
                self.account(event="venue_flat", filename=f"{prefix}-123.json")
                before = self.files()
                result = views.run_view(self.root, self.run_id)
                self.assertEqual(result["terminal"]["event"], "venue_flat")
                self.assertIsNone(result["terminal"]["source_failed"])
                self.assertTrue(result["account"]["venue_flat"])
                self.assertTrue(result["host"]["account_owned"])
                self.assertFalse(result["custody"]["released"])
                self.assertFalse(result["custody"]["archived"])
                self.assertEqual(before, self.files())

    def test_venue_flat_release_and_archive_preserve_their_distinct_reason(self):
        self.launch_record(mode="reconcile")
        self.account(event="venue_flat", filename="final-account-123.json")
        state.append(self.root / "account.jsonl", "released", self.run_id, reason="venue_flat")
        state.append(self.directory / "lifecycle.jsonl", "recycled", self.run_id, state="venue_flat", exit_code=0)
        before = self.files()
        result = views.run_view(self.root, self.run_id)
        self.assertEqual(result["host"]["state"], "venue_flat")
        self.assertFalse(result["host"]["account_owned"])
        self.assertEqual(result["custody"], {"released": True, "release_reason": "venue_flat", "archived": True})
        self.assertEqual(before, self.files())

    def test_venue_flat_keeps_observation_binding_and_timestamp_checks_for_both_prefixes(self):
        self.launch_record(mode="reconcile")
        for prefix in ("preflight", "final-account"):
            with self.subTest(prefix=prefix):
                path = self.account(event="venue_flat", filename=f"{prefix}-123.json", credential_binding="f" * 64)
                self.assertIsNone(views.run_view(self.root, self.run_id)["account"])
                payload = json.loads(path.read_text())
                payload.update(credential_binding=self.manifest["credential_binding"], observed_ns=124)
                path.write_bytes(state.encode(payload))
                self.assertIsNone(views.run_view(self.root, self.run_id)["account"])
                payload["observed_ns"] = 123
                path.write_bytes(state.encode(payload))
                self.assertTrue(views.run_view(self.root, self.run_id)["account"]["venue_flat"])

    def test_venue_flat_cannot_adopt_other_observation_purposes(self):
        for prefix in ("connected-account", "entry-account"):
            with self.subTest(prefix=prefix):
                self.account(event="venue_flat", filename=f"{prefix}-123.json")
                result = views.run_view(self.root, self.run_id)
                self.assertIsNone(result["account"])
                evidence = next(row for row in result["evidence"] if row["source"] == "account_observation")
                self.assertEqual(evidence["state"], "invalid")

    def test_venue_flat_before_the_latest_launch_does_not_assert_a_current_terminal_or_flat_account(self):
        self.account(event="venue_flat", filename="preflight-123.json")
        self.launch_record(mode="reconcile")
        result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["terminal"])
        self.assertIsNone(result["account"]["venue_flat"])
        self.assertTrue(result["host"]["account_owned"])

    def test_saved_preflight_empty_lists_are_not_a_venue_flat_assertion(self):
        self.account()
        result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["account"]["venue_flat"])

    def test_malformed_custody_does_not_claim_released_or_unowned(self):
        (self.root / "account.jsonl").write_bytes(b'{"event":"released"')
        result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["host"]["account_owned"])
        self.assertIsNone(result["custody"]["released"])

    def test_native_other_run_is_not_adopted(self):
        state.append(self.directory / "out" / "events.jsonl", "clean_stop", "foreign-run")
        result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["terminal"])
        self.assertIsNone(result["orders"])
        self.assertFalse(result["complete"])

    def test_empty_numeric_or_unknown_enum_cannot_leak_free_text(self):
        self.native("order", native={"type": "OrderFilled", "last_px": "SECRET_AMOUNT", "last_qty": "NaN",
                                     "order_side": "SECRET_SIDE", "ts_event": "SECRET_TIME",
                                     "venue_order_id": "/SECRET/PATH"})
        result = views.run_view(self.root, self.run_id)
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertIsNone(result["orders"][0]["last_qty"])

    def test_foreign_observation_binding_and_wrong_purpose_are_unknown(self):
        path = self.account(credential_binding="f" * 64)
        self.assertIsNone(views.run_view(self.root, self.run_id)["account"])
        payload = json.loads(path.read_text())
        payload["credential_binding"] = self.manifest["credential_binding"]
        path.write_bytes(state.encode(payload))
        self.native("clean_stop", observation=path.name)
        self.assertIsNone(views.run_view(self.root, self.run_id)["account"])

    def test_structurally_malformed_native_values_do_not_raise_or_leak(self):
        self.native("order", native={"type": {"secret": "SECRET"}})
        result = views.run_view(self.root, self.run_id)
        self.assertEqual(result["orders"], [])
        self.assertNotIn("SECRET", json.dumps(result))
        path = self.directory / "out" / "events.jsonl"
        path.write_bytes(state.encode({"event": {"secret": "SECRET"}, "run_id": self.run_id, "observed_ns": 1}))
        result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["orders"])
        self.assertNotIn("SECRET", json.dumps(result))

    def test_stop_file_before_journal_append_is_already_an_intent_without_reading_its_body(self):
        state.write_new(self.directory / "out" / "STOP", b"SECRET_BODY_NOT_READ")
        before = self.files()
        result = views.run_view(self.root, self.run_id)
        self.assertTrue(result["stop_requested"])
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertEqual(before, self.files())
        self.assertEqual(next(row for row in result["evidence"] if row["source"] == "stop_intent")["state"], "complete")

    def test_a_stop_that_cannot_be_looked_up_is_unknown_never_absent(self):
        with patch.object(views.Path, "lstat", autospec=True, side_effect=PermissionError):
            self.assertEqual(views._stop_marker(self.directory / "out" / "STOP").status, "invalid")

    def test_a_stop_asked_for_while_the_run_is_read_is_not_told_as_absent(self):
        def observe(*_):
            state.write_new(self.directory / "out" / "STOP", b"operator stop\n")
            return {}
        with patch.object(runs, "observe", side_effect=observe):
            self.assertIsNone(views.run_view(self.root, self.run_id)["stop_requested"])
        self.assertTrue(views.run_view(self.root, self.run_id)["stop_requested"])

    def test_stop_symlink_is_unknown_and_never_read(self):
        (self.directory / "out" / "STOP").symlink_to(self.credentials)
        result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["stop_requested"])
        self.assertNotIn("example-secret", json.dumps(result))

    def test_prepared_without_custody_or_native_journal_keeps_host_state(self):
        (self.root / "account.jsonl").unlink()
        (self.directory / "out" / "events.jsonl").unlink()
        before = self.files()
        self.assertEqual(runs.observe(self.root, self.run_id)["state"], "prepared")
        result = views.run_view(self.root, self.run_id)
        self.assertEqual(result["host"]["state"], "prepared")
        self.assertIsNone(result["host"]["account_owned"])
        for key in ("account", "terminal", "orders", "positions", "minute_results"):  # unknown, not zero or flat
            self.assertIsNone(result[key], key)
        self.assertFalse(result["complete"])
        evidence = {row["source"]: row for row in result["evidence"]}
        self.assertTrue(evidence["host"]["complete"])
        self.assertEqual(evidence["custody"]["state"], "missing")
        self.assertEqual(evidence["native"]["state"], "missing")
        self.assertEqual(before, self.files())

    def test_launched_without_native_keeps_running_or_unresolved_not_clean(self):
        self.launch_record()
        (self.directory / "out" / "events.jsonl").unlink()
        before = self.files()
        for running, expected in ((True, "running"), (False, "unresolved"), (None, "unresolved")):
            resources = {} if running is None else self.inspected(running=running)  # None: no container is left
            with self.subTest(running=running), patch.object(
                    host_runtime, "docker", side_effect=self.docker_view(resources, [])):
                self.assertEqual(runs.observe(self.root, self.run_id)["state"], expected)
                result = views.run_view(self.root, self.run_id)
            self.assertEqual(result["host"]["state"], expected)
            self.assertTrue(result["host"]["account_owned"])
            self.assertFalse(result["custody"]["released"])
            self.assertIsNone(result["terminal"])
            self.assertIsNone(result["account"])
            self.assertFalse(result["complete"])
        self.assertEqual(before, self.files())

    def test_retained_release_and_archive_explain_host_without_native(self):
        self.launch_record()
        state.append(self.root / "account.jsonl", "released", self.run_id, reason="native_and_venue_flat")
        state.append(self.directory / "lifecycle.jsonl", "recycled", self.run_id, state="clean_stopped", exit_code=0)
        (self.directory / "out" / "events.jsonl").unlink()
        before = self.files()
        with patch.object(host_runtime, "docker", side_effect=AssertionError("archived resources inspected")):
            result = views.run_view(self.root, self.run_id)
        self.assertEqual(result["host"]["state"], "clean_stopped")
        self.assertFalse(result["host"]["account_owned"])
        self.assertTrue(result["custody"]["released"])
        self.assertTrue(result["custody"]["archived"])
        self.assertIsNone(result["terminal"])
        self.assertIsNone(result["account"])
        self.assertFalse(result["complete"])
        self.assertEqual(before, self.files())

    def test_a_failed_account_check_shows_the_known_code_of_its_kept_output_only(self):
        state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id, mode="preflight", container="runner")
        state.append(self.directory / "lifecycle.jsonl", "recycled", self.run_id, state="preflight_failed", exit_code=2)
        state.private_directory(self.directory / "containers")
        log = runs._log_file(self.directory, "runner")
        for text, code in (("SECRET_STDOUT\nLIVE_MARGIN_MODE: the trial requires cross margin on SECRET\n", "LIVE_MARGIN_MODE"),
                           ("LIVE_FUNDS: earlier\nSECRET_CODE: printed last\n", None), ("", None)):
            with self.subTest(code=code, text=text):
                log.write_text(text)
                result = views.run_view(self.root, self.run_id)
                self.assertEqual((result["host"]["state"], result["host"]["refusal"]), ("preflight_failed", code))
                self.assertNotIn("SECRET", json.dumps(result))
        self.assertIsNone(views._refusal(self.directory, "../inputs/manifest.json"))  # never outside the kept output
        log.unlink()
        log.symlink_to(self.directory / "inputs" / "manifest.json")
        self.assertIsNone(views.run_view(self.root, self.run_id)["host"]["refusal"])

    def test_native_appearing_between_reads_is_changed_not_stable_missing(self):
        (self.directory / "out" / "events.jsonl").unlink()
        original = views._sample
        reads = []

        def sample(path, source, **kwargs):
            value = original(path, source, **kwargs)
            if source == "native" and not reads:
                reads.append(source)
                self.assertEqual(value.status, "missing")
                self.native("unresolved", reason="SECRET_RACE")
            return value

        with patch.object(views, "_sample", side_effect=sample):
            result = views.run_view(self.root, self.run_id)
        self.assertIsNone(result["host"]["state"])
        self.assertIsNone(result["terminal"])
        self.assertIsNone(result["account"])
        self.assertIsNone(result["orders"])
        self.assertFalse(result["complete"])
        self.assertNotIn("SECRET", json.dumps(result))
        evidence = {row["source"]: row for row in result["evidence"]}
        self.assertEqual(evidence["native"]["state"], "changed")
        self.assertEqual(evidence["host"]["state"], "unknown")
