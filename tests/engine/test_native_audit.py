"""Corruption rejection for native report reconciliation, without a replay."""

import contextlib
import copy
from collections import defaultdict
from decimal import Decimal
from itertools import pairwise
import ast
import io
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import pandas as pd

from engine import audit_prices
from engine.audit import audit, audit_main, event_report_findings, live_fill_changes, uncovered_intervals
from engine.protection import LIVE_DETECTION_NS
from engine.protection import ALLOWANCE_NS as BAR_NS
from tests.engine.helpers import write_csv

BAR_CLOSE = 59_999_000_000  # a one-minute bar's stamp after its open


START = "2026-01-01 00:00:00+00:00"
ENTRY = "2026-01-01 00:05:00+00:00"
FUNDING = "2026-01-01 00:07:00+00:00"
EXIT = "2026-01-01 00:10:00+00:00"
SCOPE = {"strategy_id": "R1-BTC", "instrument_id": "BTCUSDT-PERP.BINANCE", "account_id": "BINANCE-001"}
COMMIT = "c" * 32
RATES = {"maker_fee": "0.01", "taker_fee": "0.01"}  # 1 USDT on a 100 or 110 fill, within the half unit of "1"


def order(identity, side, kind="LIMIT", quantity="1", status="FILLED", **changes):
    return {**SCOPE, "client_order_id": identity, "side": side, "type": kind,
            "quantity": quantity, "filled_qty": quantity if status == "FILLED" else "0",
            "status": status, "ts_init": str(pd.Timestamp(START).value),
            "commissions": "['1 USDT']" if status == "FILLED" else "",
            "linked_order_ids": "[]", "parent_order_id": "", "tags": "",
            "is_reduce_only": "False", **changes}


def fill(identity, side, timestamp, price):
    return {**SCOPE, "client_order_id": identity, "event_id": "event-" + identity,
            "trade_id": "trade-" + identity, "order_side": side, "order_type": "LIMIT",
            "last_qty": "1", "last_px": price, "commission": "1 USDT", "liquidity_side": "MAKER",
            "ts_event": timestamp}


def reports(open_position=False, short=False):
    entry = fill("entry", "SELL" if short else "BUY", ENTRY, "100")
    close = fill("close", "BUY" if short else "SELL", EXIT, "110")
    fills = [entry] if open_position else [entry, close]
    events = [{**value, "type": "OrderFilled", "ts_event": pd.Timestamp(value["ts_event"]).value}
              for value in fills]
    adjustment = {**SCOPE, "type": "PositionAdjusted", "event_id": "funding-1",
                  "adjustment_type": "FUNDING", "quantity_change": None, "pnl_change": "1 USDT",
                  "ts_event": pd.Timestamp(FUNDING).value}
    position = {**SCOPE, "position_id": "position-1", "events": repr(events),
                "adjustments": repr([adjustment]), "commissions": "['1 USDT']" if open_position else "['2 USDT']",
                "opening_order_id": "entry", "closing_order_id": "" if open_position else "close",
                "side": ("SHORT" if short else "LONG") if open_position else "FLAT",
                "quantity": "1" if open_position else "0",
                "buy_qty": "0" if open_position and short else "1",
                "sell_qty": "0" if open_position and not short else "1",
                "ts_closed": "" if open_position else EXIT, "realized_pnl": "0 USDT" if open_position else "9 USDT",
                "multiplier": "1", "avg_px_open": "100.0"}
    orders = [order("entry", entry["order_side"])]
    side = "BUY" if short else "SELL"
    orders[0]["linked_order_ids"] = "['stop']"
    if open_position:
        orders += [order("stop", side, "STOP_MARKET", status="ACCEPTED", parent_order_id="entry", is_reduce_only="True"),
                   order("first", side, quantity="0.5", status="ACCEPTED", is_reduce_only="True"),
                   order("last", side, quantity="0.5", status="ACCEPTED", is_reduce_only="True")]
    else:
        orders += [order("stop", side, "STOP_MARKET", status="CANCELED", parent_order_id="entry", is_reduce_only="True"),
                   order("close", close["order_side"], is_reduce_only="True")]
    accounts = [{"ts_event": START, "total": "100000", "locked": "0", "free": "100000",
                 "currency": "USDT", "base_currency": "USDT", "account_id": "BINANCE-001"},
                {"ts_event": ENTRY, "total": "99999", "locked": "0", "free": "99999",
                 "currency": "USDT", "base_currency": "USDT", "account_id": "BINANCE-001"},
                {"ts_event": FUNDING, "total": "100000", "locked": "0", "free": "100000",
                 "currency": "USDT", "base_currency": "USDT", "account_id": "BINANCE-001"},
                {"ts_event": EXIT, "total": "100000" if open_position else "100009", "locked": "0",
                 "free": "100000" if open_position else "100009", "currency": "USDT",
                 "base_currency": "USDT", "account_id": "BINANCE-001"}]
    summary = {"signal_variant": "daily-pivot", "integrity_passed": True, "denied_orders": 0, "market_day": COMMIT,
               "rejected_orders": 0, "closed_trades": 0 if open_position else 1,
               "winning_trades": 0 if open_position else 1, "starting_balance_usdt": "100000",
               "final_equity_usdt": "100010" if open_position else "100009", "period_end_utc": EXIT,
               "input_start_utc": START, "period_start_utc": START,
               "trade_start_by_strategy": {SCOPE["strategy_id"]: pd.Timestamp(START).value}}
    # The replay's last valuation, a millisecond before the end: marked at 110 the open position is 10 USDT up.
    exposures = [{"ts_event_ns": pd.Timestamp(EXIT).value - 1_000_000, "position_id": "position-1",
                  "notional_value": "90 USDT" if short else "110 USDT", "unrealized_pnl": "10 USDT",
                  "realized_pnl": "0 USDT"}] if open_position else []
    return {"orders": orders, "fills": fills, "positions": [position], "account": accounts, "summary": summary,
            "exposures": exposures}


def order_events(values):
    """A native event history matching the order and fill reports: accepted at submission, fills
    as reported, and cancellation or expiry at the last fill."""
    events, end = [], max(pd.Timestamp(row["ts_event"]).value for row in values["fills"])
    for row in values["orders"]:
        identity, at = row["client_order_id"], int(row["ts_init"])
        scope = {name: row[name] for name in ("strategy_id", "instrument_id", "client_order_id")}
        events += [{**scope, "type": "OrderInitialized", "event_id": identity + "-0", "ts_event": at,
                    "order_side": row["side"], "order_type": row["type"], "quantity": row["quantity"],
                    "reduce_only": row["is_reduce_only"] == "True"},
                   {**scope, "type": "OrderSubmitted", "event_id": identity + "-1", "ts_event": at}]
        if row["status"] in ("DENIED", "REJECTED"):
            events.append({**scope, "type": "Order" + row["status"].title(), "event_id": identity + "-2",
                           "ts_event": at})
            continue
        events.append({**scope, "type": "OrderAccepted", "event_id": identity + "-2", "ts_event": at})
        events += [{**scope, "type": "OrderFilled", "event_id": value.get("event_id"), "trade_id": value["trade_id"],
                    "order_side": value["order_side"], "last_qty": value["last_qty"],
                    "last_px": value["last_px"], "position_id": "position-1", "ts_event": pd.Timestamp(value["ts_event"]).value}
                   for value in values["fills"] if value["client_order_id"] == identity]
        if row["status"] in ("CANCELED", "EXPIRED"):
            events.append({**scope, "type": "Order" + row["status"].title(), "event_id": identity + "-3",
                           "ts_event": end})
    return events


class NativeAuditTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "reports"  # the auditor reads the receipt from its parent
        self.root.mkdir()

    def check(self, values):
        summary = values["summary"]
        receipt = values.get("coverage", {
            "format": "execution-input-coverage-v1", "input_identity": {"market_day": summary["market_day"]},
            "effective_config": {"start": summary["input_start_utc"], "trade_start": summary["period_start_utc"],
                                 "end": summary["period_end_utc"]},
            "membership": {"market_day": summary["market_day"], "membership": {
                "BTCUSDT": [[pd.Timestamp(summary["input_start_utc"]).value, pd.Timestamp(summary["period_end_utc"]).value]]}},
            "export_receipts": {"BTCUSDT": {"assumed": RATES, "pieces": [{"index": None, "instrument_id": SCOPE["instrument_id"],
                "last_bar_ns": pd.Timestamp(summary["period_end_utc"]).value - 1_000_000, "episode": None}]}}})
        coverage_path = self.root.parent / "input-coverage.json"
        if receipt is None:
            coverage_path.unlink(missing_ok=True)
        else:
            coverage_path.write_text(json.dumps(receipt))
        for name in ("orders", "fills", "positions", "account"):
            write_csv(self.root / f"{name}.csv", values[name])
        (self.root / "summary.json").write_text(json.dumps(values["summary"]))
        (self.root / "returns_series.csv").write_text("ts_event_ns,native_return\n")
        markets = values.get("markets") or {row.get("event_id"): (row["last_px"], row["last_px"]) for row in values["fills"]}
        stamps = {row["event_id"]: pd.Timestamp(row["ts_event"]).value for row in values["fills"] if "event_id" in row}
        write_csv(self.root / "fill_volumes.csv", [{"event_id": key, "price_low": low, "price_high": high,
                                                    "ts_event_ns": stamps.get(key, ""),  # each fill at its bar's stamp
                                                    "bar_ts_open_ns": stamps[key] - BAR_CLOSE if key in stamps else "",
                                                    "bar_volume": values.get("bar_volume", "")}
                                                   for key, (low, high) in markets.items()] or [{"event_id": ""}])
        with gzip.open(self.root / "exposures.csv.gz", "wt", encoding="utf-8") as stream:
            stream.write("ts_event_ns,position_id,notional_value,unrealized_pnl,realized_pnl\n")
            stream.writelines(",".join(str(value) for value in row.values()) + "\n" for row in values.get("exposures", []))
        events = values["events"] if "events" in values else order_events(values)
        if events is not None:
            with gzip.open(self.root / "order_events.jsonl.gz", "wt", encoding="utf-8") as stream:
                stream.writelines(json.dumps(event) + "\n" for event in events)
        return audit(self.root)

    def test_closed_native_economics_and_short_links_pass(self):
        for short in (False, True):
            value = self.check(reports(short=short))
            self.assertTrue(value["passed"], value["findings"])
            self.assertEqual(value["native_economics"]["reported_funding_usdt"], "1")
            self.assertEqual(value["native_economics"]["fill_commissions_usdt"], "2")
            self.assertIn("ledgers reconciled with each other", value["scope"])

    def test_a_bars_run_refuses_a_limit_filled_above_its_bar_volume_at_one_stamp(self):
        """#5209: in bars execution a limit fills at most its bar's four quarters at the bar's stamp, read from the
        bar volumes the runner wrote beside the reports."""
        def bars(volume):
            values = reports()
            values["summary"]["execution"] = "bars"
            values["bar_volume"] = volume
            return [item.split(":")[0] for item in self.check(values)["findings"]]
        self.assertEqual(bars("4"), [])
        self.assertEqual(bars(""), [])  # a minute without a bar is not checked
        self.assertEqual(bars("0"), ["FILL_ABOVE_BAR_VOLUME"] * 2)

    def test_a_live_clock_counts_an_account_update_as_the_fill_it_follows_within_a_second(self):
        """Paper's Sandbox stamps the account update a fill causes after the fill (user 2026-11-12, option A): on a
        live clock it counts as that fill's when it equals the fill's effect and lags at most a second; a replay
        reconciles no funding with the account (ceremony audit C1)."""
        def lagged(lag_ns, clock="live", **position):
            values = reports()
            values["positions"][0].update(position)
            for row in values["account"]:
                if row["ts_event"] in (ENTRY, EXIT):
                    row["ts_event"] = str(pd.Timestamp(row["ts_event"]) + pd.Timedelta(lag_ns, "ns"))
            if clock:
                values["summary"]["clock"] = clock
            return self.check(values)
        result = lagged(700_000)
        self.assertTrue(result["passed"], result["findings"])
        self.assertEqual((result["native_economics"]["fill_account_updates"],
                          result["native_economics"]["fill_account_lag_ns_max"]), (2, 700_000))
        self.assertEqual(codes(lagged(700_000, clock=None)), set())  # a replay reconciles no ledger (ceremony audit C1)
        self.assertEqual(codes(lagged(1_000_000_001)), {"FUNDING_BALANCE_MISMATCH"})
        self.assertIn("FUNDING_BALANCE_MISMATCH", codes(lagged(700_000, realized_pnl="8 USDT")),
                      "the closing fill's change must match the position's PnL")

    def test_a_live_clock_accepts_a_venue_cancel_crossing_the_strategys_request_within_a_second(self):
        """The Sandbox cancels a reduce-only stop itself when a fill closes its position, and the strategy, called on
        that fill first, asks to cancel it too (user 2026-11-13, option A): on a live clock the request then precedes the
        earlier-stamped cancel. Within a second and after the closing fill that crossing is no finding."""
        close = pd.Timestamp(EXIT).value

        def crossed(request_ns=close + 5_000_000, cancel_ns=close + 60_000, clock="live", reduce_only=True,
                    extra=None):
            values = reports()
            values["events"] = order_events(values)
            stop = [event for event in values["events"] if event["client_order_id"] == "stop"]
            stop[0]["reduce_only"] = reduce_only
            canceled = stop[-1]
            assert canceled["type"] == "OrderCanceled"
            canceled["ts_event"] = cancel_ns
            request = {**canceled, "type": "OrderPendingCancel", "event_id": "stop-request", "ts_event": request_ns}
            values["events"].insert(values["events"].index(canceled), request)
            if extra:
                extra(stop)
            if clock:
                values["summary"]["clock"] = clock
            return self.check(values)
        result = crossed()
        self.assertTrue(result["passed"], result["findings"])
        self.assertEqual((result["venue_cancels"], result["venue_cancel_lead_ns_max"]), (1, 4_940_000))
        replay = crossed(clock=None)
        self.assertEqual(codes(replay), {"EVENT_OUT_OF_ORDER"})  # the replay audit is unchanged
        self.assertNotIn("venue_cancels", replay)
        for name, changed in (
                ("cancel before the closing fill", dict(cancel_ns=close - 1)),
                ("lead over a second", dict(request_ns=close + 1_000_060_001)),
                ("another step back", dict(extra=lambda stop: stop[2].update(ts_event=stop[1]["ts_event"] - 1)))):
            with self.subTest(name):
                found = crossed(**changed)
                self.assertIn("EVENT_OUT_OF_ORDER", codes(found))
                self.assertEqual(found["venue_cancels"], 0)
        # Exactly a second is accepted.
        self.assertTrue(crossed(request_ns=close + 1_000_060_000)["passed"])
        self.assertNotIn("EVENT_OUT_OF_ORDER", codes(crossed(reduce_only=False)))  # an entry's (#6817)

    def test_audit_refuses_warmup_submissions_despite_passing_strategy_self_check(self):
        values = reports()
        values["summary"].update(period_start_utc=ENTRY,
                                  trade_start_by_strategy={SCOPE["strategy_id"]: pd.Timestamp(ENTRY).value})
        result = self.check(values)
        self.assertEqual(codes(result), {"ORDER_BEFORE_TRADE_START"})
        self.assertEqual(len(result["findings"]), len(values["orders"]))
        values["events"] = order_events(values)
        for event in values["events"]:
            if event["type"] in {"OrderSubmitted", "OrderAccepted"}:
                event["ts_event"] = pd.Timestamp(ENTRY).value
        self.assertTrue(self.check(values)["passed"])  # initialization still happened in warm-up
        values["summary"].pop("trade_start_by_strategy")
        self.assertEqual(codes(self.check(values)), {"TRADE_START_INVALID"})

    def test_open_position_with_stop_and_staged_targets_passes(self):
        for short in (False, True):
            value = self.check(reports(open_position=True, short=short))
            self.assertTrue(value["passed"], value["findings"])
            self.assertIn("valuation (exposures)", value["coverage_limits"][-1])

    def test_corrupt_order_fill_position_and_account_reports_are_rejected(self):
        changes = [
            (lambda x: x["orders"].append(copy.deepcopy(x["orders"][0])), "IDENTITY_MISSING_OR_DUPLICATED"),
            (lambda x: x["orders"][0].update(status="UNRECOGNIZED"), "ORDER_STATUS_UNKNOWN"),
            (lambda x: x["orders"][0].update(linked_order_ids="['missing']"), "ORDER_LINK_INVALID"),
            (lambda x: x["fills"][0].update(client_order_id="missing"), "ORDER_FILL_MISMATCH"),
            (lambda x: x["fills"][0].update(last_qty="2"), "ORDER_FILL_MISMATCH"),
            (lambda x: x["orders"][0].update(commissions="['2 USDT']"), "ORDER_FILL_MISMATCH"),
            (lambda x: x["positions"][0].update(events="[]"), "POSITION_FILL_COVERAGE_MISMATCH"),
            (lambda x: x["positions"][0].update(closing_order_id="missing"), "POSITION_FILL_COVERAGE_MISMATCH"),
            (lambda x: x["positions"][0].update(position_id=""), "IDENTITY_MISSING_OR_DUPLICATED"),
            (lambda x: x["positions"][0].update(buy_qty="2"), "POSITION_FILL_COVERAGE_MISMATCH"),
            (lambda x: x["positions"][0].update(commissions="['3 USDT']"), "POSITION_FILL_COVERAGE_MISMATCH"),
            (lambda x: x["positions"][0].update(adjustments=x["positions"][0]["adjustments"].replace("'R1-BTC'", "'R1-ETH'")),
             "FUNDING_BALANCE_MISMATCH"),
            (lambda x: x["positions"][0].update(adjustments=x["positions"][0]["adjustments"].replace("1 USDT", "2 USDT")),
             "FUNDING_BALANCE_MISMATCH"),
            (lambda x: x["positions"][0].update(adjustments="[]"), "FUNDING_BALANCE_MISMATCH"),
            (lambda x: x["account"][-1].update(total="100010", free="100010"), "SUMMARY_TOTALS_MISMATCH"),
            (lambda x: x["account"][-1].update(locked="1"), "ACCOUNT_REPORT_INCONSISTENT"),
            (lambda x: x["account"][-1].update(account_id="BINANCE-002"), "ACCOUNT_REPORT_INCONSISTENT"),
            (lambda x: x["summary"].update(final_equity_usdt="100010"), "SUMMARY_TOTALS_MISMATCH"),
            (lambda x: x["summary"].update(closed_trades=2), "SUMMARY_TOTALS_MISMATCH"),
            (lambda x: x["summary"].update(denied_orders=1), "DENIED_REJECTED_COUNT_MISMATCH"),
            (lambda x: x["fills"][0].update(last_px="nan-price"), "REPORT_PAYLOAD_INVALID"),
        ]
        for index, (change, code) in enumerate(changes):
            with self.subTest(index=index, code=code):
                values = reports()
                change(values)
                research = self.check(copy.deepcopy(values))["findings"]
                value = self.check(paper(values))
                self.assertFalse(value["passed"])
                self.assertIn(code, codes(value))
                # Ceremony audit C1: Nautilus's own ledgers are reconciled in Paper's seal audit only.
                self.assertEqual(code in codes({"findings": research}), code not in LEDGER_FINDINGS, research)

    def test_a_defect_of_the_audit_is_not_a_payload_finding(self):
        # A KeyError or TypeError inside the audit stops it without a result, so it is never read as the run's
        # REPORT_PAYLOAD_INVALID; a value that does not parse still is one (above).
        for target in ("engine.audit_prices.stop_findings", "engine.audit.uncovered_intervals"):
            for error in (KeyError("audit"), TypeError("audit")):
                with self.subTest(target=target, error=error), mock.patch(target, side_effect=error):
                    with self.assertRaises(type(error)):
                        self.check(reports())

    def test_each_commission_is_recomputed_from_the_receipt_rate(self):
        values = reports()
        for row, side in zip(values["fills"], ("MAKER", "TAKER"), strict=True):
            row.update(liquidity_side=side, last_qty="0.229", last_px="43599.90")
        rates = {"maker_fee": "0.0002", "taker_fee": "0.0005"}
        exact = ("1.99687542 USDT", "4.99218855 USDT")  # 0.229 x 43599.90 x the side's rate
        for commissions, rate, found in ((exact, rates, None),
                                         (("1.99687542 USDT", "0.00000000 USDT"), rates, "differs"),
                                         (exact, {"maker_fee": "0.0002"}, "has no receipt rate")):
            changed = copy.deepcopy(values)
            for row, value in zip(changed["fills"], commissions, strict=True):
                row["commission"] = value
            result = self.check_rates(changed, rate)
            mismatches = [item for item in result["findings"] if item.startswith("COMMISSION_RATE_MISMATCH")]
            with self.subTest(commissions=commissions, rate=rate):
                self.assertEqual(bool(mismatches), found is not None, mismatches)
                if found:
                    self.assertIn(found, mismatches[0])

    def test_a_fill_better_than_its_market_is_refused(self):
        """#5182: a buy below its bar's low or a sell above its high is refused; a worse price is the fill model's."""
        for side, market, refused in (("entry", ("101", "105"), True), ("entry", ("90", "99"), False),
                                      ("close", ("100", "109"), True), ("close", ("111", "120"), False)):
            values = reports()
            values["markets"] = {"event-entry": ("100", "100"), "event-close": ("110", "110"),
                                 f"event-{side}": market}
            found = [item for item in self.check(values)["findings"] if item.startswith("FILL_BEYOND_MARKET")]
            with self.subTest(side=side, market=market):
                self.assertEqual(bool(found), refused, found)
        values = reports()
        values["markets"] = {"event-entry": ("100", "100"), "event-close": ("109", "109.99")}
        found, = [item for item in self.check(values)["findings"] if item.startswith("FILL_BEYOND_MARKET")]
        self.assertIn("at 110.00 at", found)  # #6435: with the decimals of the market's bounds
        self.assertIn("offered 109.00 to 109.99", found)
        values = reports()
        values["markets"] = {"event-entry": ("100", "100")}
        self.assertIn("FILL_BEYOND_MARKET", codes(self.check(values)))  # the close has no market

    def test_a_limit_filled_past_its_market_off_its_own_price_is_refused(self):
        """#5317: a buy limit at 105 filled at 100 in a minute that traded 90 to 99 met an earlier minute's level
        (rc7 keeps it for an order that reaches its contract before that contract's bar); at its own 100 it rested
        and the bar gapped through it."""
        for limit, refused in (("105", True), ("100", False)):
            values = reports()
            values["orders"][0]["price"] = limit
            values["markets"] = {"event-entry": ("90", "99"), "event-close": ("110", "110")}
            found = [item for item in self.check(values)["findings"] if item.startswith("FILL_BEYOND_MARKET")]
            with self.subTest(limit=limit):
                self.assertEqual(bool(found), refused, found)
                if refused:
                    self.assertIn("LIMIT at 105) at 100 at", found[0])

    def test_a_stop_past_the_account_is_refused(self):
        """#5182: a long's stop accepted where its quantity would lose more than the balance protects nothing."""
        for trigger, refused in (("90", False), ("0.01", True)):
            values = reports(open_position=True)
            values["fills"][0]["last_qty"] = values["orders"][0]["quantity"] = values["orders"][0]["filled_qty"] = "1100"
            events = order_events(values)
            for event in events:
                if event["client_order_id"] == "stop" and event["type"] == "OrderInitialized":
                    event.update(trigger_price=trigger, quantity="1100")
                    break
            found = audit_prices.stop_findings(events, values["account"], values["positions"])
            with self.subTest(trigger=trigger):
                self.assertEqual(bool(found), refused, found)
                if refused:
                    self.assertTrue(found[0].startswith("STOP_BEYOND_ACCOUNT: stop stop "), found)

    def test_a_reduction_filled_in_its_entrys_nanosecond_does_not_hide_the_stop(self):
        """#5182: one nanosecond's orders are written by ID, so a reduce-only fill may come before its entry's fill;
        the position keeps its opening order's side and its stop is still held to the account."""
        at = pd.Timestamp(ENTRY).value
        scope = {"strategy_id": SCOPE["strategy_id"], "instrument_id": SCOPE["instrument_id"]}

        def order(identity, side, kind, quantity, **extra):
            return [{**scope, "client_order_id": identity, "type": "OrderInitialized", "ts_event": at,
                     "order_side": side, "order_type": kind, "quantity": quantity, **extra},
                    {**scope, "client_order_id": identity, "type": "OrderAccepted", "ts_event": at}]

        def filled(identity, side, quantity):
            return {**scope, "client_order_id": identity, "type": "OrderFilled", "ts_event": at, "order_side": side,
                    "last_qty": quantity, "last_px": "100", "position_id": "position-1"}
        events = [*order("0-target", "SELL", "LIMIT", "100", reduce_only=True), filled("0-target", "SELL", "100"),
                  *order("1-entry", "BUY", "LIMIT", "2100", reduce_only=False), filled("1-entry", "BUY", "2100"),
                  *order("2-stop", "SELL", "STOP_MARKET", "2000", reduce_only=True, trigger_price="0.01")]
        positions = [{"position_id": "position-1", "opening_order_id": "1-entry",
                      "instrument_id": SCOPE["instrument_id"], "multiplier": "1"}]
        found = audit_prices.stop_findings(events, reports()["account"], positions)
        self.assertEqual(len(found), 1, found)
        self.assertTrue(found[0].startswith("STOP_BEYOND_ACCOUNT: stop 2-stop "), found)

    def test_open_positions_final_equity_is_their_last_valuation(self):
        """#5182: with a position open at the end, final equity is the balance plus its last valued unrealized PnL."""
        changes = [(lambda x: x["summary"].update(final_equity_usdt="100011"), "final equity"),
                   (lambda x: x["exposures"][0].update(unrealized_pnl="11 USDT"), "unrealized"),
                   (lambda x: x["exposures"].clear(), "last valuation")]
        for change, detail in changes:
            values = reports(open_position=True)
            change(values)
            found = [item for item in self.check(values)["findings"] if item.startswith("OPEN_EQUITY_MISMATCH")]
            with self.subTest(detail=detail):
                self.assertTrue(found and detail in found[0], found)

    def check_rates(self, values, rates):
        self.check(values)  # writes the default receipt
        coverage = json.loads((self.root.parent / "input-coverage.json").read_text())
        coverage["export_receipts"]["BTCUSDT"]["assumed"] = rates
        values["coverage"] = coverage
        return self.check(values)

    def test_missing_report_fields_are_an_audit_failure(self):
        values = reports()
        for row in values["fills"]:
            row.pop("event_id")
        value = self.check(values)
        self.assertFalse(value["passed"])
        self.assertEqual(codes(value), {"REPORT_FIELDS_MISSING"})

    def test_filled_status_requires_complete_quantity_but_canceled_partial_is_valid(self):
        values = paper(reports())
        values["orders"][0]["quantity"] = "2"
        value = self.check(values)
        self.assertFalse(value["passed"])
        self.assertTrue(any(finding.startswith("ORDER_FILL_MISMATCH: FILLED order is not fully filled")
                            for finding in value["findings"]))
        values["orders"][0]["status"] = "CANCELED"
        value = self.check(values)
        self.assertTrue(value["passed"], value["findings"])

    def test_position_opening_and_closing_links_follow_first_and_last_fill(self):
        for opening, closing in (("close", "close"), ("entry", "entry"), ("close", "entry")):
            with self.subTest(opening=opening, closing=closing):
                values = paper(reports())
                values["positions"][0].update(opening_order_id=opening, closing_order_id=closing)
                self.assertFalse(self.check(values)["passed"])
        values = paper(reports())
        position = values["positions"][0]
        position["opening_order_id"], position["closing_order_id"] = "close", "entry"
        position["events"] = repr(list(reversed(ast.literal_eval(position["events"]))))
        value = self.check(values)
        self.assertFalse(value["passed"])
        self.assertTrue(any(finding.startswith("POSITION_FILL_COVERAGE_MISMATCH") and "out of time order" in finding
                            for finding in value["findings"]))

    def test_multiple_staged_exit_fills_keep_last_closing_link(self):
        values = reports()
        first = values["fills"][-1]
        first.update(last_qty="0.4", last_px="100", commission="0.4 USDT")  # 0.4 x 100 x the 0.01 rate
        final_time = "2026-01-01 00:15:00+00:00"
        last = {**first, "client_order_id": "last", "last_qty": "0.6", "commission": "0.6 USDT",
                "event_id": "event-last", "trade_id": "trade-last", "ts_event": final_time}
        values["fills"].append(last)
        values["orders"][-1].update(quantity="0.4", filled_qty="0.4", commissions="['0.4 USDT']")
        values["orders"].append(order("last", "SELL", quantity="0.6", commissions="['0.6 USDT']"))
        events = [{**value, "type": "OrderFilled", "ts_event": pd.Timestamp(value["ts_event"]).value}
                  for value in values["fills"]]
        values["positions"][0].update(events=repr(events), closing_order_id="last", ts_closed=final_time)
        values["account"][-1]["ts_event"] = final_time
        value = self.check(values)
        self.assertTrue(value["passed"], value["findings"])

    def test_known_denial_or_runner_failure_remains_a_failure(self):
        for change in (lambda x: x["summary"].update(integrity_passed=False),
                       lambda x: x["orders"][0].update(status="DENIED")):
            values = reports()
            change(values)
            self.assertIn("INTEGRITY_REPORTED_FAILED", codes(self.check(values)))

    def test_denial_reasons_are_shown_once_each_with_their_count(self):
        values = reports()
        values["orders"][0].update(status="DENIED")
        values["summary"].update(denied_orders=1)
        values["events"] = order_events(values)
        denied = next(event for event in values["events"] if event["type"] == "OrderDenied")
        denied["reason"] = "RATE_LIMIT_EXCEEDED"
        values["events"] += [{**denied, "event_id": f"extra-{n}", "reason": reason} for n, reason in enumerate((
            "RATE_LIMIT_EXCEEDED", "NOTIONAL_EXCEEDS_FREE_BALANCE: free=1, notional=2", "NOTIONAL_EXCEEDS_FREE_BALANCE: "
            "free=3.5, notional=4", "order 01606b03-6429-4200 refused"))]
        found = [item for item in self.check(values)["findings"] if item.startswith("INTEGRITY_REPORTED_FAILED")]
        self.assertEqual(len(found), 1, found)
        self.assertTrue(found[0].endswith("(denied NOTIONAL_EXCEEDS_FREE_BALANCE: free=…, notional=… x2, denied "
                                          "RATE_LIMIT_EXCEEDED x2, denied order … refused x1)"), found)

    def test_open_position_needs_its_stop_but_not_a_target(self):
        values = reports(open_position=True)
        values["summary"]["period_end_utc"] = "2026-01-01 01:00:00+00:00"
        values["orders"] = [row for row in values["orders"] if row["client_order_id"] not in ("first", "last")]
        value = self.check(values)
        self.assertTrue(value["passed"], value["findings"])
        values["orders"] = [row for row in values["orders"] if row["client_order_id"] != "stop"]
        value = self.check(values)
        self.assertFalse(value["passed"])
        interval, = value["uncovered_intervals"]
        self.assertTrue(interval["open_at_end"])

    def unprotected(self, delay="10min"):
        """A long position closed after its stop was canceled ``delay`` after entry."""
        values = reports()
        values["fills"][-1]["ts_event"] = str(pd.Timestamp(ENTRY) + pd.Timedelta("1h"))
        values["account"][-1]["ts_event"] = values["fills"][-1]["ts_event"]
        values["positions"][0]["events"] = repr(
            [{**value, "type": "OrderFilled", "ts_event": pd.Timestamp(value["ts_event"]).value}
             for value in values["fills"]])
        values["positions"][0]["ts_closed"] = values["fills"][-1]["ts_event"]
        values["summary"]["period_end_utc"] = values["fills"][-1]["ts_event"]
        events = order_events(values)
        for event in events:
            if event["client_order_id"] == "stop" and event["type"] == "OrderCanceled":
                event["ts_event"] = pd.Timestamp(ENTRY).value + pd.Timedelta(delay).value
        values["events"] = events
        return values

    def test_position_left_without_stop_longer_than_one_bar_is_refused(self):
        value = self.check(self.unprotected())
        self.assertFalse(value["passed"])
        self.assertEqual(len(value["findings"]), 1, value["findings"])
        finding = value["findings"][0]
        self.assertTrue(finding.startswith("UNPROTECTED_POSITION: "))
        for fact in ("BTCUSDT-PERP.BINANCE", "R1-BTC", "1 held with 0 reduce-only stop",
                     "2026-01-01T00:15:00+00:00", "2026-01-01T01:05:00+00:00", "'entry'", "'stop'"):
            self.assertIn(fact, finding)
        interval, = value["uncovered_intervals"]
        self.assertEqual((interval["position_quantity"], interval["stop_quantity"], interval["position_order_ids"],
                          interval["ended_stop_order_ids"], interval["open_at_end"]),
                         ("1", "0", ["entry"], ["stop"], False))

    def test_one_bar_without_stop_is_allowed(self):
        value = self.check(self.unprotected(delay="59min"))  # one one-minute bar before the exit fill
        self.assertTrue(value["passed"], value["findings"])
        self.assertEqual(value["uncovered_intervals"], [])
        self.assertEqual(codes(self.check(self.unprotected(delay="58min"))), {"UNPROTECTED_POSITION"})

    def test_inconsistent_event_history_is_refused(self):
        values = reports()
        for change, expected in (
                (lambda events: events.pop(), {"EVENT_ORDER_STATE_MISMATCH", "EVENT_FILL_MISMATCH"}),
                (lambda events: events[3].update(last_qty="0.5"), {"EVENT_ORDER_STATE_MISMATCH", "EVENT_FILL_MISMATCH"}),
                (lambda events: events.append({**events[-1], "type": "OrderExpired", "event_id": "late"}),
                 {"EVENT_ORDER_STATE_MISMATCH"}),
                (lambda events: events.append({**events[0], "client_order_id": "ghost"}), {"EVENT_ORDER_SET_MISMATCH"}),
                (lambda events: events.insert(1, dict(events[0])), {"EVENT_NOT_INITIALIZED"}),
                (lambda events: events[1].update(ts_event=events[1]["ts_event"] - 1), {"EVENT_OUT_OF_ORDER"}),
                (lambda events: events[1].update(strategy_id="R1-ETH"), {"EVENT_SCOPE_CHANGED"}),
                (lambda events: events.append({**events[-1], "type": "OrderMystery", "event_id": "odd"}),
                 {"REPORT_PAYLOAD_INVALID"})):
            with self.subTest(expected=expected):
                values = reports()
                values["events"] = order_events(values)
                change(values["events"])
                found = self.check(values)
                self.assertLessEqual(expected, codes(found))
                if expected == {"REPORT_PAYLOAD_INVALID"}:
                    self.assertTrue(any("EVENT_PAYLOAD_INVALID: unknown native order event type OrderMystery" in item
                                        for item in found["findings"]), found["findings"])

    def test_the_auditor_runs_only_on_complete_reports_and_lifecycle_counts_need_the_coverage_receipt(self):
        output = Path(self.directory.name) / "audit" / "audit.json"
        self.check(reports())
        self.assertIsNone(audit_main(self.root, output))
        values = reports()
        values["summary"]["per_coin"] = [{"instrument": SCOPE["instrument_id"], "counts": {"instrument_close": 1}}]
        values["coverage"] = None
        self.check(values)
        self.assertEqual(self.exit_code(output), 1)
        self.assertTrue(json.loads(output.read_text())["findings"][0].startswith("LIFECYCLE_COVERAGE_MISSING"))
        output.unlink()
        (self.root / "order_events.jsonl.gz").unlink()
        self.assertEqual(self.exit_code(output), 2)
        self.assertFalse(output.exists())

    def exit_code(self, output: Path) -> int:
        with self.assertRaises(SystemExit) as caught, contextlib.redirect_stderr(io.StringIO()):
            audit_main(self.root, output)
        return caught.exception.code


# Nautilus's own ledger findings, which only Paper's seal audit (a live clock) reports (ceremony audit C1).
LEDGER_FINDINGS = {"ORDER_STATUS_UNKNOWN", "IDENTITY_MISSING_OR_DUPLICATED", "ORDER_LINK_INVALID", "ORDER_FILL_MISMATCH",
                   "POSITION_FILL_COVERAGE_MISMATCH", "FUNDING_BALANCE_MISMATCH", "ACCOUNT_REPORT_INCONSISTENT",
                   "SUMMARY_TOTALS_MISMATCH"}


def paper(values: dict) -> dict:
    """The reports as Paper's seal audit reads them: a live clock (Sandbox)."""
    values["summary"]["clock"] = "live"
    return values


def codes(value) -> set[str]:
    """The finding codes of an audit result (every finding starts with its code)."""
    return {finding.split(":", 1)[0] for finding in value["findings"]}


class LifecycleAuditTests(unittest.TestCase):
    """A contract terminated without a settlement price must be flat with no working order before it."""

    COMMIT = "m" * 32
    setUp = NativeAuditTests.setUp

    def status(self, action, at):
        return {"type": "InstrumentStatus", "instrument_id": SCOPE["instrument_id"], "action": action,
                "ts_event": pd.Timestamp(at).value, "ts_init": pd.Timestamp(at).value, "reason": None,
                "trading_event": None, "is_trading": None, "is_quoting": None, "is_short_sell_restricted": None}

    def run_audit(self, events, counts=None, bundle="lifecycle-x", values=None, receipt_counts=None, last_bar=None,
                  sources=("notice.txt",), listed=None, **coverage):
        values = values or reports()
        counted = {"instrument_status": sum(item["type"] == "InstrumentStatus" for item in events),
                   "instrument_close": sum(item["type"] == "InstrumentClose" for item in events)}
        values["summary"].update(input_start_utc="2026-01-01T00:00:00Z", period_end_utc="2026-01-02T00:00:00Z",
                                 market_day=self.COMMIT,
                                 per_coin=[{"instrument": SCOPE["instrument_id"], "counts": counts or counted}])
        ends = [item["ts_event"] for item in events if item.get("action") == "CLOSE" or item["type"] == "InstrumentClose"]
        last = (None if last_bar == "none" else pd.Timestamp(last_bar).value if last_bar
                else min(ends, default=pd.Timestamp("2026-01-02").value) - 1_000_000)
        receipt = {"assumed": RATES, "pieces": [{"index": None, "instrument_id": SCOPE["instrument_id"], "catalog_dir": "",
                               "counts": receipt_counts or counted, "last_bar_ns": last,
                               "episode": ({"symbol": "BTCUSDT", "instrument_id": SCOPE["instrument_id"], "start_ns": 0,
                                            "events": events, "sources": list(sources)} if bundle or events else None)}]}
        if listed is not None:  # a derived episode from the contract's listing on
            receipt["pieces"][0]["episode"] = {"symbol": "BTCUSDT", "instrument_id": SCOPE["instrument_id"], "events": [],
                                               "start_ns": pd.Timestamp(listed).value, "sources": []}
        receipt_file = {"format": "execution-input-coverage-v1",
                        "membership": {"market_day": self.COMMIT, "membership": {"BTCUSDT": [[0, 10**20]]}},
                        "effective_config": {"start": "2026-01-01T00:00:00Z", "trade_start": "2026-01-01T00:00:00Z",
                                             "end": "2026-01-02T00:00:00Z"},
                        "input_identity": {"market_day": self.COMMIT, "lifecycle_bundle": bundle},
                        "export_receipts": {"BTCUSDT": receipt}, **coverage}
        values["coverage"] = receipt_file
        return NativeAuditTests.check(self, values)

    def test_flat_before_an_unpriced_termination_passes(self):
        value = self.run_audit([self.status("PRE_CLOSE", "2026-01-01 00:15:00+00:00"),
                                self.status("CLOSE", "2026-01-01 00:20:00+00:00")])
        self.assertTrue(value["passed"], value["findings"])

    def test_a_position_or_order_left_at_termination_and_late_events_are_refused(self):
        value = self.run_audit([self.status("CLOSE", "2026-01-01 00:08:00+00:00")])
        self.assertEqual(codes(value), {"POSITION_OPEN_AT_TERMINATION", "ORDER_OPEN_AT_TERMINATION"})
        self.assertTrue(any("position-1" in item for item in value["findings"]))
        # one finding per order: the stop and the exit were open, and their later events are named there
        opened = [item for item in value["findings"] if item.startswith("ORDER_OPEN_AT_TERMINATION")]
        self.assertEqual(len(opened), 2)
        self.assertTrue(all("at or after it" in item for item in opened))

    def requested(self, *kinds, identity="stop", before="OrderCanceled", drop=False):
        """The audit of a 00:20 termination with `kinds` in the history of `identity` just before its event `before`
        (which is left out with `drop`)."""
        values = reports()
        values["events"] = order_events(values)
        found = next(event for event in values["events"]
                     if event["client_order_id"] == identity and event["type"] == before)
        at = values["events"].index(found)
        values["events"][at:at + drop] = [{**found, "type": kind, "event_id": f"{identity}-{kind}"} for kind in kinds]
        return self.run_audit([self.status("CLOSE", "2026-01-01 00:20:00+00:00")], values=values)

    def test_an_order_that_ends_or_fills_with_a_request_in_flight_is_not_open_at_termination(self):
        for kinds in (("OrderPendingCancel",), ("OrderPendingUpdate",), ("OrderPendingUpdate", "OrderPendingCancel")):
            with self.subTest(kinds):
                canceled = self.requested(*kinds)
                self.assertTrue(canceled["passed"], canceled["findings"])
                filled = self.requested(*kinds, identity="close", before="OrderFilled")
                self.assertTrue(filled["passed"], filled["findings"])
                # a request no event answers leaves the order open
                self.assertIn("ORDER_OPEN_AT_TERMINATION", codes(self.requested(*kinds, drop=True)))
        self.assertLessEqual({"LIFECYCLE_EVIDENCE_INCONSISTENT", "REPORT_PAYLOAD_INVALID"}, codes(self.requested("OrderUnheardOf")))

    def late_order(self, values, identity="late", at="2026-01-01 00:30:00+00:00"):
        """An order placed (and rejected by the closed market) after the termination."""
        values["orders"].append(order(identity, "BUY", "MARKET", status="REJECTED", ts_init=str(pd.Timestamp(at).value)))
        values["summary"]["rejected_orders"] = 1
        values["summary"]["integrity_passed"] = False
        return values

    def test_an_order_created_after_a_termination_is_late_with_or_without_a_price(self):
        close = self.close("2026-01-01 00:20:00+00:00")
        for events in ([self.status("CLOSE", "2026-01-01 00:20:00+00:00")],
                       [self.status("CLOSE", "2026-01-01 00:20:00+00:00"), close]):
            with self.subTest(priced=len(events) == 2):
                value = self.run_audit(events, values=self.late_order(reports()))
                late = [item for item in value["findings"] if item.startswith("LATE_ORDER_EVENT")]
                self.assertEqual(len(late), 1, value["findings"])
                self.assertIn("order late created at 2026-01-01T00:30:00+00:00", late[0])

    def test_the_engines_expiration_order_at_a_settlement_is_not_late(self):
        values = self.late_order(reports(), "EXPIRATION-BINANCE-1", "2026-01-01 00:20:00+00:00")
        values["orders"][-1].update(status="ACCEPTED", is_reduce_only="True")
        values["summary"].update(rejected_orders=0, integrity_passed=True)
        close = self.close("2026-01-01 00:20:00+00:00")
        value = self.run_audit([self.status("CLOSE", "2026-01-01 00:20:00+00:00"), close], values=values)
        self.assertTrue(value["passed"], value["findings"])
        unpriced = self.run_audit([self.status("CLOSE", "2026-01-01 00:20:00+00:00")], values=values)
        self.assertIn("LATE_ORDER_EVENT", codes(unpriced))

    def test_bars_that_stop_before_the_window_end_need_a_termination(self):
        self.assertTrue(self.run_audit([], bundle=None)["passed"])  # bars to the window's end
        early = self.run_audit([], bundle=None, last_bar="2026-01-01 18:00:00+00:00")
        self.assertEqual(codes(early), {"DATA_ENDS_WITHOUT_TERMINATION"})
        self.assertIn("the window end is 2026-01-02T00:00:00+00:00", early["findings"][0])
        empty = self.run_audit([], bundle=None, last_bar="none")  # a contract with no bar in the input window
        self.assertEqual(codes(empty), {"DATA_ENDS_WITHOUT_TERMINATION"})
        self.assertIn("the input holds no bar of it, the window end is", empty["findings"][0])
        for listed, missing in (("2026-01-02T00:00:00Z", set()), ("2026-01-01T23:59:00Z", {"DATA_ENDS_WITHOUT_TERMINATION"})):
            found = self.run_audit([], bundle=None, last_bar="none", listed=listed)  # listed at the window's end, before it
            self.assertEqual(codes(found) & {"DATA_ENDS_WITHOUT_TERMINATION"}, missing)
        # a trailing hole within the MARK carry limit is a hole, not an end
        self.assertTrue(self.run_audit([], bundle=None, last_bar="2026-01-01 23:30:00+00:00")["passed"])
        terminated = [self.status("CLOSE", "2026-01-01 18:20:00+00:00")]
        self.assertTrue(self.run_audit(terminated, last_bar="2026-01-01 18:00:00+00:00")["passed"])
        stopped = self.run_audit(terminated, last_bar="2026-01-01 12:00:00+00:00")
        self.assertEqual(codes(stopped), {"DATA_ENDS_WITHOUT_TERMINATION"})
        self.assertIn("the termination is 2026-01-01T18:20:00+00:00", stopped["findings"][0])

    def test_a_derived_stop_needs_no_bundle_and_a_position_held_across_it_is_refused(self):
        stop = [self.status("CLOSE", "2026-01-01 00:20:00+00:00")]
        self.assertTrue(self.run_audit(stop, bundle=None, sources=())["passed"])
        held = self.run_audit([self.status("CLOSE", "2026-01-01 00:08:00+00:00")], bundle=None, sources=())
        self.assertEqual(codes(held), {"POSITION_OPEN_AT_TERMINATION", "ORDER_OPEN_AT_TERMINATION"})
        # a derived termination says so, so an input defect does not read as the strategy's; a noticed one names it
        derived = "(derived from the data end)"
        self.assertTrue(all(derived in item for item in held["findings"]), held["findings"])
        noticed = self.run_audit([self.status("CLOSE", "2026-01-01 00:08:00+00:00")])
        self.assertTrue(all("(notice notice.txt)" in item and derived not in item for item in noticed["findings"]),
                        noticed["findings"])
        # a stop that is not where the exported bars end, or an episode citing a source, still needs a bundle
        moved = self.run_audit(stop, bundle=None, sources=(), last_bar="2026-01-01 00:10:00+00:00")
        self.assertIn("LIFECYCLE_BUNDLE_MISSING", codes(moved))
        self.assertIn("LIFECYCLE_BUNDLE_MISSING", codes(self.run_audit(stop, bundle=None)))
        # stopped before the window: no bar and no event in it, so no data-end finding (the fixture's entry lies
        # outside the now empty membership)
        before = self.run_audit([self.status("CLOSE", "2025-12-30 09:00:00+00:00")], bundle=None, sources=(),
                                counts={"instrument_status": 0, "instrument_close": 0},
                                receipt_counts={"instrument_status": 0, "instrument_close": 0})
        self.assertEqual(codes(before), {"ENTRY_ORDER_OUTSIDE_MEMBERSHIP"})

    def close(self, at):
        return {"type": "InstrumentClose", "instrument_id": SCOPE["instrument_id"], "close_price": "105",
                "close_type": "CONTRACT_EXPIRED", "ts_event": pd.Timestamp(at).value, "ts_init": pd.Timestamp(at).value}

    def test_a_settlement_price_leaves_the_termination_to_the_engine(self):
        close = {"type": "InstrumentClose", "instrument_id": SCOPE["instrument_id"], "close_price": "105",
                 "close_type": "CONTRACT_EXPIRED", "ts_event": pd.Timestamp("2026-01-01 00:08:00+00:00").value,
                 "ts_init": pd.Timestamp("2026-01-01 00:08:00+00:00").value}
        value = self.run_audit([self.status("CLOSE", "2026-01-01 00:08:00+00:00"), close])
        self.assertTrue(value["passed"], value["findings"])

    def test_evidence_that_does_not_reconcile_is_not_replayed(self):
        values = reports()
        values["positions"][0]["events"] = "[]"
        value = self.run_audit([self.status("CLOSE", "2026-01-01 00:20:00+00:00")], values=values)
        self.assertIn("LIFECYCLE_EVIDENCE_INCONSISTENT", codes(value))
        self.assertNotIn("POSITION_OPEN_AT_TERMINATION", codes(value))

    def test_the_lifecycle_events_must_agree_with_the_receipt_and_the_summary(self):
        close = self.status("CLOSE", "2026-01-01 00:20:00+00:00")
        cases = [
            ({"counts": {"instrument_status": 2, "instrument_close": 0}}, "LIFECYCLE_COUNT_MISMATCH"),
            ({"receipt_counts": {"instrument_status": 2}, "counts": {"instrument_status": 2}},
             "LIFECYCLE_COUNT_MISMATCH"),
            ({"counts": {"instrument_status": -1}}, "LIFECYCLE_NATIVE_COUNT_INVALID"),
            ({"bundle": None}, "LIFECYCLE_BUNDLE_MISSING"),
            ({"format": "other"}, "LIFECYCLE_COVERAGE_MISMATCH"),
            ({"effective_config": {"start": "2026-01-01T00:00:00Z", "end": "2026-01-03T00:00:00Z"}},
             "LIFECYCLE_COVERAGE_MISMATCH"),
        ]
        for options, code in cases:
            with self.subTest(code=code, options=options):
                expected = {code, "TRADE_START_INVALID"} if "effective_config" in options else {code}
                if any(key in options for key in ("effective_config", "bundle", "format")):
                    expected.add("ENTRY_SCOPE_INVALID")
                self.assertEqual(codes(self.run_audit([close], **options)), expected)
        self.assertEqual(codes(self.run_audit([close, dict(close)])), {"LIFECYCLE_DUPLICATE_EVENT"})
        self.assertEqual(codes(self.run_audit([{**close, "ts_init": close["ts_init"] + 1}])),
                         {"LIFECYCLE_EVENT_INVALID", "ENTRY_SCOPE_INVALID"})
        self.assertEqual(codes(self.run_audit([{**close, "type": "InstrumentHalt"}])),
                         {"LIFECYCLE_EVENT_INVALID", "ENTRY_SCOPE_INVALID"})


def event(kind, identity, at, **fields):
    return {"type": kind, "client_order_id": identity, "strategy_id": "S", "instrument_id": "AAA",
            "ts_event": at, **fields}


def placed(identity, at, side, kind, quantity, reduce_only):
    return [event("OrderInitialized", identity, at, order_side=side, order_type=kind, quantity=quantity,
                  reduce_only=reduce_only),
            event("OrderSubmitted", identity, at), event("OrderAccepted", identity, at)]


def filled(identity, at, side, quantity, position_id="P"):
    return event("OrderFilled", identity, at, order_side=side, last_qty=quantity, position_id=position_id)


def interleavings(*sequences):
    """Every merge of the sequences that keeps each one's own order (one order's events within a nanosecond)."""
    sequences = [sequence for sequence in sequences if sequence]
    if not sequences:
        yield []
    for index, sequence in enumerate(sequences):
        for rest in interleavings(*sequences[:index], sequence[1:], *sequences[index + 1:]):
            yield [sequence[0], *rest]


class UncoveredIntervalTests(unittest.TestCase):
    def test_fills_of_one_position_in_one_nanosecond_are_applied_together(self):
        """#5477: the event file groups a nanosecond's events by order ID, so a reducing stop may come first."""
        for name, before, now, end in (
                ("an entry grows and its stop closes the position",
                 [*placed("entry", 0, "BUY", "LIMIT", "2", False), filled("entry", 0, "BUY", "1"),
                  *placed("a-stop", 0, "SELL", "STOP_MARKET", "2", True)],
                 [[filled("entry", 10, "BUY", "1")], [filled("a-stop", 10, "SELL", "2")]], 10 + 2 * BAR_NS),
                ("a new position opens and its stop reduces it",
                 [*placed("entry", 0, "BUY", "LIMIT", "2", False), *placed("a-stop", 0, "SELL", "STOP_MARKET", "1", True),
                  *placed("c-stop", 0, "SELL", "STOP_MARKET", "1", True)],
                 [[filled("entry", 10, "BUY", "2")], [filled("a-stop", 10, "SELL", "1")]], 10 + 2 * BAR_NS)):
            for order in interleavings(*now):
                with self.subTest(name=name, order=[item["client_order_id"] for item in order]):
                    self.assertEqual(uncovered_intervals(before + order, end), [])
        with self.assertRaisesRegex(ValueError, "below zero"):
            uncovered_intervals([*placed("entry", 0, "BUY", "MARKET", "1", False), filled("entry", 0, "BUY", "1"),
                                 *placed("a-stop", 0, "SELL", "STOP_MARKET", "2", True),
                                 filled("a-stop", 10, "SELL", "2")], 10 + 2 * BAR_NS)

    def test_an_uncovered_position_stays_uncovered_in_every_same_nanosecond_order(self):
        opening = [[*placed("entry", 0, "BUY", "MARKET", "2", False), filled("entry", 0, "BUY", "2")],
                   placed("a-stop", 0, "SELL", "STOP_MARKET", "1", True)]
        growing = [[*placed("b-add", 10, "BUY", "MARKET", "1", False), filled("b-add", 10, "BUY", "1")],
                   [filled("a-stop", 10, "SELL", "1")]]
        found = set()
        for first in interleavings(*opening):
            for second in interleavings(*growing):
                interval, = uncovered_intervals(first + second, 10 + 2 * BAR_NS)
                found.add((interval["start_ns"], interval["open_at_end"], interval["position_quantity"],
                           interval["stop_quantity"], tuple(interval["position_order_ids"])))
        self.assertEqual(found, {(0, True, "2", "1", ("entry",))})

    def test_partial_entry_after_expired_parent_and_canceled_child(self):
        events = [*placed("entry", 0, "BUY", "LIMIT", "16.339", False),
                  event("OrderInitialized", "stop", 0, order_side="SELL", order_type="STOP_MARKET",
                        quantity="16.339", reduce_only=True),
                  event("OrderSubmitted", "stop", 0), filled("entry", 5, "BUY", "0.250"),
                  event("OrderAccepted", "stop", 5), event("OrderExpired", "entry", 100),
                  event("OrderCanceled", "stop", 100)]
        interval, = uncovered_intervals(events, 100 + 2 * BAR_NS)
        self.assertEqual((interval["start_ns"], interval["end_ns"], interval["open_at_end"],
                          interval["position_quantity"], interval["ended_stop_order_ids"]),
                         (100, 100 + 2 * BAR_NS, True, "0.250", ["stop"]))
        protected = events + placed("reprotect", 100, "SELL", "STOP_MARKET", "0.250", True)
        self.assertEqual(uncovered_intervals(protected, 100 + 2 * BAR_NS), [])

    def test_only_working_reduce_only_stops_on_the_closing_side_cover(self):
        entry = [*placed("entry", 0, "SELL", "MARKET", "2", False), filled("entry", 0, "SELL", "2")]
        for name, protection in (("plain stop", placed("x", 0, "BUY", "STOP_MARKET", "2", False)),
                                 ("wrong side", placed("x", 0, "SELL", "STOP_MARKET", "2", True)),
                                 ("target", placed("x", 0, "BUY", "LIMIT", "2", True)),
                                 ("too small", placed("x", 0, "BUY", "STOP_MARKET", "1.5", True)),
                                 ("not accepted", placed("x", 0, "BUY", "STOP_MARKET", "2", True)[:2])):
            with self.subTest(name=name):
                self.assertEqual(len(uncovered_intervals(entry + protection, 2 * BAR_NS)), 1)
        covered = entry + placed("x", 0, "BUY", "TRAILING_STOP_MARKET", "1", True) + placed(
            "y", 0, "BUY", "STOP_LIMIT", "1", True)
        self.assertEqual(uncovered_intervals(covered, 2 * BAR_NS), [])

    def test_a_triggered_stop_protects_while_it_fills_every_minute(self):
        """#5474 (trial 1482): a STOP_LIMIT that closed the position over three thin minutes refused the whole run."""
        def closing(*minutes, quantity="4", left=()):
            return [*placed("entry", 0, "BUY", "MARKET", "4", False), filled("entry", 0, "BUY", "4"),
                    *placed("stop", 0, "SELL", "STOP_LIMIT", quantity, True), event("OrderTriggered", "stop", BAR_NS),
                    *(filled("stop", minute * BAR_NS, "SELL", "1") for minute in minutes), *left]
        self.assertEqual(uncovered_intervals(closing(1, 2, 3, 4), 9 * BAR_NS), [], "closed, never a minute without a fill")
        interval, = uncovered_intervals(closing(1, 2, 4, 5), 9 * BAR_NS)
        self.assertEqual((interval["start_ns"], interval["end_ns"], interval["position_quantity"],
                          interval["ended_stop_order_ids"]), (2 * BAR_NS, 4 * BAR_NS, "2", ["stop"]), "one minute without")
        interval, = uncovered_intervals(closing(), 9 * BAR_NS)
        self.assertEqual((interval["start_ns"], interval["open_at_end"]), (BAR_NS, True), "triggered, nothing filled")
        interval, = uncovered_intervals(closing(1, 2, left=[event("OrderCanceled", "stop", 2 * BAR_NS + 1)]), 9 * BAR_NS)
        self.assertEqual((interval["start_ns"], interval["position_quantity"]), (2 * BAR_NS, "2"), "canceled while closing")
        interval, = uncovered_intervals(closing(1, 2, 3, quantity="3"), 9 * BAR_NS)
        self.assertEqual((interval["start_ns"], interval["stop_quantity"]), (0, "3"), "a stop smaller than the position")

    def test_a_live_clock_waits_for_the_next_bar_only_while_a_stop_closes(self):
        """Paper's seal: fills are stamped as their bars arrive, a little over a minute apart."""
        late = BAR_NS + 150_000_000
        def closing(*left):
            return [*placed("entry", 0, "BUY", "MARKET", "3", False), filled("entry", 0, "BUY", "3"),
                    *placed("stop", 0, "SELL", "STOP_LIMIT", "3", True), event("OrderTriggered", "stop", BAR_NS),
                    filled("stop", BAR_NS, "SELL", "1"), *left]
        for margin, found in ((0, 2), (LIVE_DETECTION_NS, 0)):
            events = closing(filled("stop", BAR_NS + late, "SELL", "1"), filled("stop", BAR_NS + 2 * late, "SELL", "1"))
            self.assertEqual(len(uncovered_intervals(events, 9 * BAR_NS, margin)), found)
        for name, events in (("no more fill", closing()), ("canceled", closing(event("OrderCanceled", "stop", BAR_NS + 1)))):
            with self.subTest(name=name):
                self.assertEqual(len(uncovered_intervals(events, 3 * BAR_NS, LIVE_DETECTION_NS)), 1)
        self.assertEqual(len(uncovered_intervals(closing(event("OrderCanceled", "stop", BAR_NS + 1)), BAR_NS + late,
                                                 LIVE_DETECTION_NS)), 1, "no stop is closing: no margin")
        naked = [*placed("entry", 0, "BUY", "MARKET", "1", False), filled("entry", 0, "BUY", "1"),
                 *placed("stop", BAR_NS + 1, "SELL", "STOP_LIMIT", "1", True), event("OrderTriggered", "stop", BAR_NS + 1),
                 filled("stop", BAR_NS + 2, "SELL", "1")]
        self.assertEqual(len(uncovered_intervals(naked, 9 * BAR_NS, LIVE_DETECTION_NS)), 1, "late before any stop closed")

    def test_two_stops_of_one_position_protect_by_either_fill(self):
        events = [*placed("entry", 0, "BUY", "MARKET", "4", False), filled("entry", 0, "BUY", "4"),
                  *placed("a", 0, "SELL", "STOP_LIMIT", "1", True), *placed("b", 0, "SELL", "STOP_LIMIT", "3", True),
                  event("OrderTriggered", "a", BAR_NS), event("OrderTriggered", "b", BAR_NS),
                  filled("a", 2 * BAR_NS, "SELL", "1"), filled("b", 3 * BAR_NS, "SELL", "3")]
        self.assertEqual(uncovered_intervals(events, 9 * BAR_NS), [], "the first stop's last fill counts")

    def test_a_filling_stop_never_hides_another_position(self):
        """A resting stop names no position, so with two positions on a side no fill starts the interval again."""
        for name, second in (("no stop", []), ("its own stop does not fill", [
                *placed("y-stop", 0, "SELL", "STOP_LIMIT", "2", True), event("OrderTriggered", "y-stop", BAR_NS)])):
            with self.subTest(name=name):
                events = [*placed("x", 0, "BUY", "MARKET", "4", False), filled("x", 0, "BUY", "4", "X"),
                          *placed("x-stop", 0, "SELL", "STOP_LIMIT", "9", True), event("OrderTriggered", "x-stop", BAR_NS),
                          *placed("y", BAR_NS, "BUY", "MARKET", "2", False), filled("y", BAR_NS, "BUY", "2", "Y"), *second,
                          *(filled("x-stop", minute * BAR_NS, "SELL", "1", "X") for minute in (1, 2, 3))]
                events.sort(key=lambda found: found["ts_event"])
                interval, = uncovered_intervals(events, 3 * BAR_NS)
                self.assertEqual((interval["start_ns"], interval["open_at_end"]), (BAR_NS, True))

    def test_growth_beyond_the_stop_and_a_shrunk_stop_are_uncovered(self):
        base = [*placed("entry", 0, "BUY", "LIMIT", "2", False), filled("entry", 0, "BUY", "1"),
                *placed("stop", 0, "SELL", "STOP_MARKET", "1", True)]
        grown = base + [filled("entry", 10, "BUY", "1")]
        interval, = uncovered_intervals(grown, 10 + BAR_NS + 1)
        self.assertEqual((interval["start_ns"], interval["position_quantity"], interval["stop_quantity"],
                          interval["ended_stop_order_ids"]), (10, "2", "1", []))
        self.assertEqual(uncovered_intervals(grown, 10 + BAR_NS), [])
        shrunk = base + [event("OrderUpdated", "stop", 10, quantity="0.5")]
        self.assertEqual(len(uncovered_intervals(shrunk, 10 + BAR_NS + 1)), 1)

    def test_a_triggered_stop_no_longer_covers(self):
        """engine.protection: only an ACCEPTED stop covers; a triggered stop limit the market left behind does not."""
        base = [*placed("entry", 0, "BUY", "LIMIT", "1", False), filled("entry", 0, "BUY", "1"),
                *placed("stop", 0, "SELL", "STOP_LIMIT", "1", True)]
        self.assertEqual(uncovered_intervals(base, 10 + BAR_NS + 1), [])
        interval, = uncovered_intervals(base + [event("OrderTriggered", "stop", 10)], 10 + BAR_NS + 1)
        self.assertEqual((interval["start_ns"], interval["stop_quantity"]), (10, "0"))

    def test_a_contract_its_paper_run_saw_delisted_needs_no_stop_from_then_on(self):
        """#6390: its stops end at the delisting and its position closes minutes later. A gap before it still counts."""
        base = [*placed("entry", 0, "BUY", "LIMIT", "1", False), filled("entry", 0, "BUY", "1"),
                *placed("stop", 0, "SELL", "STOP_MARKET", "1", True), event("OrderCanceled", "stop", 10)]
        iid = base[0]["instrument_id"]
        for delisted, found in ((None, 1), ({iid: 5}, 0), ({iid: 10 + BAR_NS}, 0), ({iid: 11 + BAR_NS}, 1), ({"OTHER": 5}, 1)):
            with self.subTest(delisted=delisted):
                self.assertEqual(len(uncovered_intervals(base, 10 * BAR_NS, 0, delisted)), found)

    def test_each_side_of_several_positions_is_covered_by_its_own_stops(self):
        """Two longs and a short on one contract (HEDGING): a side is covered by the stops that close it."""
        held = []
        for identity, side in (("long-1", "BUY"), ("long-2", "BUY"), ("short", "SELL")):
            held += [*placed(identity, 0, side, "LIMIT", "1", False), filled(identity, 0, side, "1", identity)]
        both = held + placed("s1", 0, "SELL", "STOP_MARKET", "1", True) + placed(
            "s2", 0, "SELL", "STOP_MARKET", "1", True) + placed("b", 0, "BUY", "STOP_MARKET", "1", True)
        self.assertEqual(uncovered_intervals(both, 2 * BAR_NS), [])
        for name, removed, side, quantity in (("one long's stop", "s2", "LONG", "2"),
                                              ("the short's stop", "b", "SHORT", "1")):
            with self.subTest(name=name):
                interval, = uncovered_intervals([item for item in both if item["client_order_id"] != removed],
                                                2 * BAR_NS)
                self.assertEqual((interval["side"], interval["position_quantity"]), (side, quantity))

    def test_a_rejected_cancel_restores_coverage(self):
        base = [*placed("entry", 0, "BUY", "LIMIT", "1", False), filled("entry", 0, "BUY", "1"),
                *placed("stop", 0, "SELL", "STOP_MARKET", "1", True)]
        pending = base + [event("OrderPendingCancel", "stop", 10)]
        self.assertEqual(len(uncovered_intervals(pending, 10 + BAR_NS + 1)), 1)
        restored = pending + [event("OrderCancelRejected", "stop", 20)]
        self.assertEqual(uncovered_intervals(restored, 10 + BAR_NS + 1), [])
        twice = pending + [event("OrderPendingCancel", "stop", 11), event("OrderCancelRejected", "stop", 20)]
        self.assertEqual(uncovered_intervals(twice, 10 + BAR_NS + 1), [], "one refusal answers both, as natively")
        asked = [item for item in base if (item["client_order_id"], item["type"]) != ("stop", "OrderAccepted")] + [
            event(kind, "stop", at) for at, kind in enumerate(("OrderPendingCancel", "OrderAccepted", "OrderCancelRejected"), 1)]
        self.assertEqual(uncovered_intervals(asked, 10 + BAR_NS), [], "accepted after the request")

    def test_a_fill_after_a_stop_ended_or_was_asked_to_go_hides_no_gap(self):
        base = [*placed("entry", 0, "BUY", "LIMIT", "3", False), filled("entry", 0, "BUY", "3"),
                *placed("stop", 0, "SELL", "STOP_MARKET", "3", True)]
        for kind in ("OrderCanceled", "OrderExpired", "OrderPendingCancel"):
            with self.subTest(kind=kind):
                interval, = uncovered_intervals([*base, event(kind, "stop", 10), filled("stop", BAR_NS, "SELL", "1")], 11 + BAR_NS)
                self.assertEqual((interval["start_ns"], interval["open_at_end"]), (10, True))


BURST = Path(__file__).with_name("paper_fill_burst.json")  # synthetic: one position, timed like a Paper Sandbox burst


class PaperFillBurstTests(unittest.TestCase):
    """A live clock's burst of partial fills (synthetic, timed as in Paper run 3): the Sandbox resizes the working
    reduce-only exits after each fill while the strategy's cancel request is already queued, and stamps each fill's
    account update after the burst. The replay's simulated clock keeps the exact rules."""

    def setUp(self):
        self.data = json.loads(BURST.read_text(encoding="utf-8"))

    def changes(self):
        changes: defaultdict[int, Decimal] = defaultdict(Decimal)
        for rows in self.data["account_segments"]:
            for left, right in pairwise(rows):
                changes[pd.Timestamp(right["ts_event"]).value] += Decimal(right["total"]) - Decimal(left["total"])
        return changes

    def test_the_venues_resizes_before_the_cancel_request_are_no_finding_on_a_live_clock_only(self):
        data, leads = self.data, []
        self.assertEqual(event_report_findings(data["events"], data["orders"], data["fills"], leads), [])
        self.assertEqual(len(leads), 1)  # the closing exit the venue canceled before the request (option A)
        replay = event_report_findings(data["events"], data["orders"], data["fills"])
        self.assertEqual({item.split(":")[0] for item in replay}, {"EVENT_OUT_OF_ORDER"})
        self.assertEqual(len(replay), 3)

    def test_interleaved_cancel_requests_and_resizes_in_one_burst_are_no_finding_on_a_live_clock_only(self):
        """#5170: in Sandbox each OrderUpdated returns a PENDING_CANCEL reduce-only stop to ACCEPTED, so later fills
        in the same burst can queue another OrderPendingCancel interleaved with earlier-stamped OrderUpdated events."""
        events = copy.deepcopy(self.data["events"])
        first_req = next(event for event in events if event["type"] == "OrderPendingCancel"
                         and any(e["client_order_id"] == event["client_order_id"] and e["type"] == "OrderUpdated"
                                 for e in events))
        cid = first_req["client_order_id"]
        updates = [i for i, e in enumerate(events) if e["client_order_id"] == cid and e["type"] == "OrderUpdated"]
        self.assertGreaterEqual(len(updates), 2)
        second_req = {**first_req, "ts_event": int(first_req["ts_event"]) + 500_000}
        events.insert(updates[1], second_req)  # OrderPendingCancel -> OrderUpdated -> OrderPendingCancel -> OrderUpdated
        self.assertEqual(event_report_findings(events, self.data["orders"], self.data["fills"], []), [])
        replay = event_report_findings(events, self.data["orders"], self.data["fills"])
        self.assertIn(f"EVENT_OUT_OF_ORDER: {cid} events go back in time", replay)

    def test_other_steps_back_around_a_cancel_request_stay_findings(self):
        requested: set[str] = set()
        crossed = []  # the exits resized after their cancel request was recorded
        for event in self.data["events"]:
            if event["type"] == "OrderPendingCancel":
                requested.add(event["client_order_id"])
            elif event["type"] == "OrderUpdated" and event["client_order_id"] in requested:
                crossed.append(event["client_order_id"])
        crossed = sorted(set(crossed))
        self.assertEqual(len(crossed), 2)

        def update_after_cancel(events):
            update = next(event for event in events if event["client_order_id"] == crossed[0]
                          and event["type"] == "OrderUpdated")
            events.remove(update)
            events.append(update)

        def not_canceled(events):
            events.remove(next(event for event in events if event["client_order_id"] == crossed[0] and event["type"] == "OrderCanceled"))

        def outside_the_burst(events):
            own = [event for event in events if event["client_order_id"] == crossed[0]]
            accepted = next(event["ts_event"] for event in own if event["type"] == "OrderAccepted")
            for event in own:
                if event["type"] == "OrderUpdated":
                    event["ts_event"] = accepted  # in time order, but its last fill is a minute before the request
        for name, change in (("an update after the cancel", update_after_cancel),
                             ("never canceled", not_canceled),
                             ("an update outside the burst", outside_the_burst)):
            with self.subTest(name):
                events = copy.deepcopy(self.data["events"])
                change(events)
                found = event_report_findings(events, self.data["orders"], self.data["fills"], [])
                self.assertIn(f"EVENT_OUT_OF_ORDER: {crossed[0]} events go back in time", found)

    def test_an_entry_canceled_at_its_first_partial_fill_and_every_other_step_back(self):
        """#6817, as a rc7 LiveNode records it: the burst's later fills are stamped before the request and recorded after it."""
        def found(*events, live=True, reduce_only=False):
            history = [{**event(kind, "entry", at), **({"event_id": f"f{at}", "trade_id": f"t{at}", "last_qty": "1"} if kind == "OrderFilled" else {})}
                       for kind, at in events]
            history[0].update(quantity="9", order_side="BUY", order_type="LIMIT", reduce_only=reduce_only)
            return any(item.startswith("EVENT_OUT_OF_ORDER") for item in event_report_findings(history, [], [], [] if live else None))
        head = (("OrderInitialized", 0), ("OrderSubmitted", 1), ("OrderAccepted", 2))
        burst = (*head, ("OrderFilled", 700_452_000), ("OrderPendingCancel", 700_592_000), ("OrderFilled", 700_468_000),
                 ("OrderFilled", 700_474_000), ("OrderCanceled", 700_700_000))
        self.assertFalse(found(*burst))
        self.assertTrue(found(*burst, live=False))
        second = 10**9
        for name, events in (
                ("two fills of the burst", (*burst[:5], burst[6], burst[5], burst[7])),
                ("a fill after the cancel", (*burst[:6], burst[7], burst[6])),
                ("a fill after a late cancel", (*head, ("OrderPendingCancel", 9), ("OrderCanceled", 7), ("OrderFilled", 8))),
                ("a fill after a cancel in time", (*head, ("OrderFilled", 7), ("OrderCanceled", 10), ("OrderPendingCancel", 12), ("OrderFilled", 11))),
                ("a fill after a cancel behind a late fill", (*head, ("OrderPendingCancel", 9), ("OrderFilled", 8), ("OrderCanceled", 10), ("OrderFilled", 11))),
                ("a request after a late cancel", (*head, ("OrderPendingCancel", 9), ("OrderCanceled", 7), ("OrderPendingCancel", 10))),
                ("a fill before the acceptance", (*head[:2], ("OrderFilled", 5), ("OrderAccepted", 2))),
                ("two requests", (*head, ("OrderPendingCancel", 9), ("OrderUpdated", 8), ("OrderPendingCancel", 7))),
                ("a request after a later venue event", (*head, ("OrderFilled", 9), ("OrderPendingCancel", 8))),
                ("an answer before its request", (*head, ("OrderPendingCancel", 9), ("OrderCancelRejected", 8))),
                ("a submission before a request", (head[0], ("OrderPendingCancel", 9), ("OrderSubmitted", 8))),
                ("over a second late", (*head, ("OrderPendingCancel", 9 + second), ("OrderFilled", 8)))):
            with self.subTest(name):
                self.assertTrue(found(*events))
        for kind in ("OrderPendingCancel", "OrderPendingUpdate"):
            self.assertFalse(found(*head, (kind, 9 + second), ("OrderFilled", 9)))
        late = (*head, ("OrderFilled", 7), ("OrderPendingCancel", 9), ("OrderFilled", 8), ("OrderCanceled", 10))
        self.assertEqual([found(*late, reduce_only=value) for value in (False, True)], [False, True])  # an exit's late fill stays one

    def test_a_bursts_account_changes_match_its_fills_in_order(self):
        data = self.data
        changes = self.changes()
        attributed, lags, found = live_fill_changes(data["fills"], data["positions"], changes)
        self.assertEqual(found, [])
        self.assertEqual(len(attributed), len(data["fills"]))
        self.assertTrue(all(0 < lag <= 10**9 for lag in lags))

    def test_a_burst_with_mismatched_missing_or_extra_changes_is_not_attributed(self):
        data = self.data
        fills = sorted(pd.Timestamp(row["ts_event"]).value for row in data["fills"])
        changes = self.changes()
        moved = sorted(time for time, value in changes.items() if value)
        opening = [time for time in moved if fills[1] < time < fills[3]]  # the two partial entry fills' changes
        self.assertEqual(len(opening), 2)
        swapped = dict(changes)
        swapped[opening[0]], swapped[opening[1]] = changes[opening[1]], changes[opening[0]]
        missing = {time: value for time, value in changes.items() if time != opening[1]}
        extra = {**changes, opening[1] + 1: Decimal("-0.1")}
        for name, values, unmatched in (("mismatched amounts", swapped, set(opening)),
                                        ("a missing change", missing, {opening[0]}),
                                        ("an extra change", extra, {opening[1] + 1})):
            with self.subTest(name):
                attributed, _, found = live_fill_changes(data["fills"], data["positions"], values)
                self.assertFalse(attributed & unmatched)
                if name != "an extra change":
                    self.assertTrue(found, "the position's attributed changes no longer equal its PnL")



class VolumeFindingsTests(unittest.TestCase):
    """engine.audit_prices.volume_findings: a limit's fills at one bar stamp within four rounded-up quarters (#5209)."""

    def found(self, kind, quantities, volume, stamps=None, opened=0):
        orders = [{"client_order_id": "O-1", "type": kind}]
        stamps = stamps or [BAR_CLOSE] * len(quantities)
        fills = [{"client_order_id": "O-1", "event_id": f"E-{index}", "last_qty": quantity, "ts_event": str(stamp)}
                 for index, (quantity, stamp) in enumerate(zip(quantities, stamps, strict=True))]
        with tempfile.TemporaryDirectory() as directory:
            write_csv(Path(directory) / "fill_volumes.csv",
                      [{"event_id": row["event_id"], "ts_event_ns": row["ts_event"], "bar_ts_open_ns": opened,
                        "bar_volume": volume} for row in fills])
            return audit_prices.volume_findings(orders, fills, Path(directory))

    def test_a_limit_is_held_to_four_quarters_of_its_bar_at_one_stamp(self):
        self.assertEqual(self.found("LIMIT", ["10.000"] * 4, "40.000"), [])
        expected = [f"FILL_ABOVE_BAR_VOLUME: order O-1 filled 50.000 at {BAR_CLOSE}, bar volume 40.000"]
        self.assertEqual(self.found("LIMIT", ["10.000"] * 5, "40.000"), expected)
        self.assertEqual(self.found("STOP_LIMIT", ["10.000"] * 5, "40.000"), expected)
        self.assertEqual(self.found("LIMIT", ["10.000"] * 5, "40.000", stamps=[BAR_CLOSE] * 4 + [BAR_CLOSE + 1]), [])

    def test_a_fill_between_bar_stamps_met_the_previous_bar_and_is_not_held_to_its_minute(self):
        self.assertEqual(self.found("LIMIT", ["10.000"], "4.000", stamps=[30_000_000_000]), [])

    def test_quarters_round_up_to_the_size_step_and_market_orders_are_not_held(self):
        # Nautilus rounds a quarter of 0.002 to one step of 0.001; four of them exceed the bar's volume legitimately.
        self.assertEqual(self.found("LIMIT", ["0.001"] * 4, "0.002"), [])
        self.assertEqual(self.found("MARKET", ["10.000", "90.000"], "40.000"), [])
        self.assertEqual(self.found("STOP_MARKET", ["10.000", "90.000"], "40.000"), [])
