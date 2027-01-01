"""The sealed single-run report and its parts, on small native report sets: reconciliations that empty
only their own metric, the bar-close mark-equity path, daily series and the position-cycle rows."""

from __future__ import annotations

import contextlib
import csv
from decimal import Decimal
import gzip
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ledger import metrics, native_reports
from report import runs
from shared import clock
from shared.errors import Refusal
from tests.helpers import refused
from tests.ledger.dolt import DAY, JAN


LABEL = DAY - 1_000_000  # bars are stamped 1 ms before each boundary
IID = "AAAUSDT-PERP.BINANCE"


def iso(ns: int) -> str:
    from datetime import UTC, datetime
    return datetime.fromtimestamp(ns // 10**9, UTC).strftime("%Y-%m-%d %H:%M:%S.%f+00:00")


def fill(order: str, side: str, px: str, ts: int, event: str, liquidity: str = "MAKER") -> dict:
    return {"client_order_id": order, "instrument_id": IID, "order_side": side, "last_qty": "1", "last_px": px,
            "liquidity_side": liquidity, "event_id": event, "ts_event": iso(ts), "commission": "0.10000000 USDT"}


def order(order_id: str, side: str, ts_init: int, ts_last: int, plan: str | None, parent: str = "",
          kind: str = "LIMIT", status: str = "FILLED", extra_tags: tuple = ()) -> dict:
    tags = ([plan] if plan else []) + list(extra_tags)
    return {"client_order_id": order_id, "instrument_id": IID, "side": side, "type": kind, "status": status,
            "filled_qty": "1" if status == "FILLED" else "0", "ts_init": str(ts_init), "ts_last": str(ts_last),
            "tags": repr(tags), "parent_order_id": parent, "is_reduce_only": "True" if parent else "False"}


def position(pid: str, fills: list[dict], closed: bool, realized: str, opening: str, closing: str) -> dict:
    events = [{"event_id": f["event_id"], "order_side": f["order_side"], "last_qty": f["last_qty"],
               "last_px": f["last_px"], "ts_event": clock.utc_ns(f["ts_event"])} for f in fills]
    last = max(event["ts_event"] for event in events)
    return {"position_id": pid, "events": repr(events), "adjustments": "[]", "instrument_id": IID,
            "opening_order_id": opening, "closing_order_id": closing if closed else "", "entry": fills[0]["order_side"],
            "side": "FLAT" if closed else "LONG", "multiplier": "1", "is_inverse": "False",
            "ts_opened": iso(events[0]["ts_event"]), "ts_last": str(last), "ts_closed": iso(last) if closed else "",
            "realized_pnl": f"{realized} USDT", "commissions": repr([f"{Decimal('0.1') * len(fills):.8f} USDT"]),
            "is_snapshot": "True" if closed else "False"}


def native() -> native_reports.Reports:
    """Four daily bars from 2026-01-01: a long closed on day 1 (+9.8), then a long opened on day 2 and
    still open at the end, marked +100, -400 and -200 at the day-2, day-3 and day-4 bar closes."""
    hour = 3_600 * 10**9
    fills = [fill("O-1", "BUY", "100", JAN + hour, "E-1"), fill("O-2", "SELL", "110", JAN + 2 * hour, "E-2", "TAKER"),
             fill("O-3", "BUY", "100", JAN + DAY + hour, "E-3")]
    orders = [order("O-1", "BUY", JAN, JAN + hour, "plan:a"),
              order("O-2", "SELL", JAN, JAN + 2 * hour, "plan:a", parent="O-1", extra_tags=("exit:target",)),
              order("O-3", "BUY", JAN + DAY, JAN + DAY + hour, "plan:b"),
              order("O-4", "SELL", JAN + DAY, JAN + DAY + hour, "plan:b", parent="O-3", kind="STOP_MARKET",
                    status="ACCEPTED")]
    positions = [position(f"{IID}-P-1", fills[:2], True, "9.80000000", "O-1", "O-2"),
                 position(f"{IID}-P", fills[2:], False, "-0.10000000", "O-3", "")]
    account = [{"ts_event": iso(JAN), "total": "100000.00000000", "locked": "0"},
               {"ts_event": iso(JAN + 2 * hour), "total": "100009.80000000", "locked": "0"},
               {"ts_event": iso(JAN + DAY + hour), "total": "100009.70000000", "locked": "100.00000000"}]
    exposures = [{"ts_event_ns": str(JAN + day * DAY + LABEL), "position_id": f"{IID}-P", "notional_value": f"{notional} USDT",
                  "unrealized_pnl": f"{unrealized} USDT", "realized_pnl": "-0.10000000 USDT"}
                 for day, notional, unrealized in ((1, "1100", "100"), (2, "600", "-400"), (3, "800", "-200"))]
    final = Decimal("100009.70000000") - 200
    returns = [(JAN, 0.000098), (JAN + DAY, float(Decimal("100109.7") / Decimal("100009.8") - 1)),
               (JAN + 2 * DAY, float(Decimal("99609.7") / Decimal("100109.7") - 1)),
               (JAN + 3 * DAY, float(final / Decimal("99609.7") - 1))]
    summary = {"starting_balance_usdt": "100000", "final_equity_usdt": str(final), "closed_trades": 1,
               "data_interval_minutes": 1440, "input_start_utc": "2026-01-01T00:00:00Z",
               "period_start_utc": "2026-01-01T00:00:00Z", "period_end_utc": "2026-01-05T00:00:00Z"}
    audit = {"passed": True, "findings": [], "native_economics": {
        "reported_realized_pnl_usdt": "9.70000000", "fill_commissions_usdt": "0.30000000",
        "reported_funding_usdt": "0", "final_balance_usdt": "100009.70000000"}}
    volumes = [{"event_id": event, "instrument_id": IID, "bar_ts_open_ns": minute, "bar_volume": volume}
               for event, minute, volume in (("E-1", "1", "4"), ("E-2", "2", "10"), ("E-3", "3", "2"))]
    return native_reports.Reports(summary=summary, audit=audit, orders=orders, fills=fills, positions=positions,
                           account=account, returns=returns, exposures=exposures, order_events=[],
                           fill_volumes=volumes)


def report(reports: native_reports.Reports) -> dict:
    return metrics.metrics(reports)


class SealedReportTests(unittest.TestCase):
    def test_a_directory_outside_a_git_checkout_is_refused_by_name(self):
        with tempfile.TemporaryDirectory() as directory:
            caught = refused(metrics.product_commit, Path(directory))
        self.assertEqual(caught.code, "SOURCE_UNKNOWN")
        self.assertIn("git clone", str(caught))

    def test_the_bar_close_mark_path_gives_drawdown_capital_and_the_daily_notional(self):
        sealed = report(native())
        drawdown, capital = sealed["drawdown"], sealed["capital"]
        self.assertAlmostEqual(drawdown["mark_max_drawdown"]["value"], float(Decimal(500) / Decimal("100109.7")))
        self.assertEqual((drawdown["peak_utc"]["value"], drawdown["trough_utc"]["value"]),
                         ("2026-01-02T23:59", "2026-01-03T23:59"))
        self.assertEqual(drawdown["duration_days"]["value"], 1.0)
        self.assertEqual((drawdown["top_instrument"]["value"], drawdown["top_instrument_share_in_drawdown"]["value"]),
                         (IID, 1.0))
        self.assertEqual((capital["peak_gross_notional"]["value"], capital["peak_utc"]["value"]),
                         ("1100.00000000", "2026-01-02T23:59"))
        self.assertEqual(capital["time_in_market"]["value"], 0.75)
        self.assertEqual(capital["peak_locked_margin"]["value"], "100.00000000")
        self.assertEqual(sealed["fees_by_liquidity_side"]["TAKER"], {"commissions": "0.10000000",
                                                                      "notional": "110.00000000", "fills": 1})
        self.assertEqual(sealed["order_funnel"], {"FILLED": 2})
        self.assertEqual(sealed["populations"], {"bars": 4})
        self.assertEqual(set(sealed), {"populations", "activity", "drawdown", "capital", "fees_by_liquidity_side",
                                       "order_funnel", "limitations"})
        self.assertTrue(all(fact["passed"] for fact in sealed["activity"].values()), sealed["activity"])
        self.assertEqual(sealed["limitations"], [])
        daily = metrics.daily_rows(native())
        self.assertEqual([mean for _, _, mean in daily], [Decimal(0), Decimal(1100), Decimal(600), Decimal(800)])
        self.assertEqual(capital["participation"]["value"],
                         {"execution": None, "fills": 3, "median": 0.25, "p95": 0.5, "p99": 0.5, "max": 0.5,
                          "minute_max": 0.5, "no_bar": 0, "zero_volume": 0, "above_volume": 0, "engine_fills": 0})

    def test_the_order_funnel_leaves_out_every_child_and_every_reduce_only_order(self):
        reports = native()
        close = order("O-5", "SELL", JAN + DAY, JAN + DAY + 1, "plan:b", kind="MARKET", status="CANCELED")
        close["is_reduce_only"] = "True"
        child = order("O-6", "BUY", JAN + DAY, JAN + DAY + 1, "plan:b", parent="O-3", status="CANCELED")
        child["is_reduce_only"] = "False"
        reports.orders += [close, child]
        self.assertEqual(report(reports)["order_funnel"], {"FILLED": 2})

    def test_participation_divides_each_fill_by_its_minute_volume_and_counts_the_rest_apart(self):
        reports = native()
        reports.summary["execution"] = "bars"
        reports.fill_volumes = [{"event_id": "E-1", "instrument_id": IID, "bar_ts_open_ns": "1", "bar_volume": "4"},
                                {"event_id": "E-2", "instrument_id": IID, "bar_ts_open_ns": "2", "bar_volume": ""},
                                {"event_id": "E-3", "instrument_id": IID, "bar_ts_open_ns": "3", "bar_volume": "0.5"}]
        sealed = report(reports)
        self.assertEqual(sealed["capital"]["participation"]["value"],
                         {"execution": "bars", "fills": 2, "median": 0.25, "p95": 2.0, "p99": 2.0, "max": 2.0,
                          "minute_max": 2.0, "no_bar": 1, "zero_volume": 0, "above_volume": 1, "engine_fills": 0})
        self.assertEqual(sealed["limitations"], [])
        fills = [{"client_order_id": order_id, "event_id": event, "last_qty": quantity}
                 for order_id, event, quantity in (("O-1", "A", "1"), ("O-2", "B", "3"), ("O-3", "C", "2"),
                                                   ("EXPIRATION-1", "D", "9"), ("LIQUIDATION-BINANCE-x", "E", "9"))]
        volumes = [{"event_id": event, "instrument_id": IID, "bar_ts_open_ns": minute, "bar_volume": volume}
                   for event, minute, volume in (("A", "1", "10"), ("B", "1", "10"), ("C", "2", "0"))]
        found = metrics.participation(fills, volumes, {event: Decimal(1) for event in "ABC"}, "quotes")
        self.assertEqual(found, {"execution": "quotes", "fills": 2, "median": 0.1, "p95": 0.3, "p99": 0.3, "max": 0.3,
                                 "minute_max": 0.4, "no_bar": 0, "zero_volume": 1, "above_volume": 0,
                                 "engine_fills": 2})
        caught = refused(metrics.participation, fills, volumes[:1], {event: Decimal(1) for event in "ABC"}, "bars",
                         error=native_reports.Unreconciled)
        self.assertEqual(caught.code, "FILL_VOLUME_MISSING")

    def test_the_sealed_report_leaves_the_runners_limitations_to_its_summary(self):
        written = native()  # the runner's limitation beside one of the report's own
        written.summary["limitations"] = ["Liquidation is not modelled", "CURRENT_SNAPSHOT_APPROXIMATION: terms"]
        written.orders[3]["tags"] = "[]"
        found = report(written)["limitations"]
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("PLAN_TAG_MISSING"))

    def test_a_sealed_exposure_file_is_read_twice_and_its_equity_path_built_once(self):
        """A seal's report, daily rows and cycle rows read the exposure file once at load and once for the drawdown's
        peak and trough, the last label's rows kept from load, and build the equity path once (#4794); they equal
        those of the same rows held in memory, and a row that does not type names the same reason."""
        def sealed(reports):
            return (report(reports), metrics.daily_rows(reports),
                    metrics.cycle_rows(reports, metrics.cycles(reports.positions, reports.fills)))

        def packed(rows):
            text = io.StringIO()
            writer = csv.DictWriter(text, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
            return gzip.compress(text.getvalue().encode())
        reads, real = [], native_reports.ExposureRows.__iter__
        streamed = native()
        with mock.patch.object(native_reports.ExposureRows, "__iter__", lambda rows: reads.append(1) or real(rows)), \
                mock.patch.object(metrics, "_labels", wraps=metrics._labels) as path:
            streamed.exposures = native_reports.ExposureRows(packed(streamed.exposures))
            found = sealed(streamed)
        self.assertEqual((len(reads), path.call_count), (2, 1))
        self.assertEqual(found, sealed(native()))
        listed = native()
        listed.exposures[1]["unrealized_pnl"] = "-400 BTC"
        streamed = native()
        streamed.exposures = native_reports.ExposureRows(packed(listed.exposures))
        self.assertIsNone(streamed.exposures.table)
        self.assertEqual(report(streamed)["limitations"], report(listed)["limitations"])
        self.assertTrue(any(item.startswith("NON_USDT_MONEY") for item in report(listed)["limitations"]))

    def test_a_failed_reconciliation_empties_only_its_own_metric(self):
        untagged = native()
        untagged.orders[3]["tags"] = "[]"
        sealed = report(untagged)
        self.assertIsNotNone(sealed["drawdown"])
        self.assertTrue(any(item.startswith("PLAN_TAG_MISSING") for item in sealed["limitations"]))
        off_grid = native()
        off_grid.exposures[0]["ts_event_ns"] = str(JAN + DAY + 7)
        sealed = report(off_grid)
        self.assertEqual((sealed["drawdown"], sealed["capital"]), (None, None))
        self.assertTrue(any(item.startswith("EXPOSURE_GRID_MISMATCH") for item in sealed["limitations"]))
        self.assertFalse(any(item.split(":")[0] in metrics.PLAN_CONTRACT_CODES for item in sealed["limitations"]))
        unreadable = native()  # an account row the plan contract does not read
        del unreadable.account[1]["locked"]
        sealed = report(unreadable)
        self.assertTrue(any(item.startswith("NATIVE_VALUE_UNREADABLE") for item in sealed["limitations"]))
        self.assertFalse(any(item.split(":")[0] in metrics.PLAN_CONTRACT_CODES for item in sealed["limitations"]))
        broken = native()
        broken.positions[0]["realized_pnl"] = "9.00000000 USDT"
        sealed = report(broken)
        self.assertEqual(sealed["activity"]["cycles_reconcile_audit"]["code"], "CYCLE_IDENTITY_FAILED")
        self.assertTrue(sealed["activity"]["cycles_cover_fills"]["passed"])
        missing = native()
        missing.exposures = None
        self.assertTrue(any(item.startswith("EXPOSURE_REPORT_MISSING") for item in report(missing)["limitations"]))

    def test_plans_follow_the_plan_contract(self):
        cases = []
        doubled = native()
        doubled.orders[0]["tags"] = repr(["plan:a", "plan:c"])
        cases.append((doubled, "PLAN_TAG_MULTIPLE"))
        shared = native()
        shared.orders[2]["tags"] = shared.orders[3]["tags"] = repr(["plan:a"])
        cases.append((shared, "PLAN_MULTI_CYCLE"))
        mixed = native()
        mixed.orders[1]["tags"] = repr(["plan:z"])
        cases.append((mixed, "CYCLE_MULTI_PLAN"))
        for reports, code in cases:
            with self.subTest(code=code):
                limitations = report(reports)["limitations"]
                self.assertIn(code, metrics.PLAN_CONTRACT_CODES)
                self.assertTrue(any(item.startswith(code + ":") for item in limitations), limitations)
        # Plans may overlap: HEDGING gives each entry its own position (engine.order_rules).
        overlap = native()
        overlap.orders[2]["ts_init"] = overlap.orders[3]["ts_init"] = str(JAN + 1)
        self.assertFalse([item for item in report(overlap)["limitations"]
                          if item.split(":")[0] in metrics.PLAN_CONTRACT_CODES])
        reports = native()
        found = metrics.cycles(reports.positions, reports.fills)
        self.assertIsNone(metrics.plan_metrics(reports.orders, reports.fills, reports.positions, found, [], ()))

    def test_cycles_cover_every_fill_once_and_stay_linear_usdt(self):
        uncovered = native()
        uncovered.fills.append(fill("O-9", "BUY", "1", JAN + 5, "E-9"))
        self.assertEqual(report(uncovered)["activity"]["cycles_cover_fills"]["code"], "FILL_COVERAGE_MISMATCH")
        for change, code in ((("is_inverse", "True"), "UNSUPPORTED_INSTRUMENT"),
                             (("realized_pnl", "9.8 BTC"), "NON_USDT_MONEY"),
                             (("adjustments", repr([{"adjustment_type": "TRANSFER", "quantity_change": None}])),
                              "UNSUPPORTED_ADJUSTMENT")):
            reports = native()
            reports.positions[0][change[0]] = change[1]
            with self.subTest(code=code):
                caught = refused(metrics.cycles, reports.positions, reports.fills, error=native_reports.Unreconciled)
            self.assertEqual(caught.code, code)

    def test_daily_returns_must_cover_each_day_and_compound_to_final_equity(self):
        reports = native()
        limitations = []
        self.assertEqual(len(metrics.daily_returns(reports.returns, reports.summary, limitations)), 4)
        gap = [item for index, item in enumerate(reports.returns) if index != 2]
        self.assertIsNone(metrics.daily_returns(gap, reports.summary, limitations))
        drift = [(ts, value + 0.001) for ts, value in reports.returns]
        self.assertIsNone(metrics.daily_returns(drift, reports.summary, limitations))
        self.assertEqual([item.split(":")[0] for item in limitations], ["RETURN_CLOCK_GAP", "RETURN_COMPOUNDING_MISMATCH"])
        drift_report = native()
        drift_report.returns = drift
        self.assertEqual(report(drift_report)["activity"]["returns_compound_to_equity"]["passed"], False)

    def test_cycle_rows_record_open_marks_and_the_closing_order(self):
        reports = native()
        rows = metrics.cycle_rows(reports, metrics.cycles(reports.positions, reports.fills))
        closed, opened = rows
        self.assertEqual((closed["ts_closed_ns"], closed["realized_pnl"], closed["open_unrealized"],
                          closed["closing_order_type"], closed["closing_order_tag"], closed["plan_tag"]),
                         (JAN + 7_200 * 10**9, Decimal("9.8"), None, "LIMIT", "exit:target", "plan:a"))
        self.assertEqual((opened["ts_closed_ns"], opened["realized_pnl"], opened["open_unrealized"], opened["side"]),
                         (None, Decimal("-0.1"), Decimal(-200), "long"))

    def test_metrics_need_readable_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            reports = Path(directory) / "reports"
            reports.mkdir()
            (reports / "exposures.csv.gz").write_bytes(b"not gzip")
            self.assertEqual(refused(native_reports.load_directory, Path(directory)).code, "REPORT_UNREADABLE")

    def test_only_regular_files_and_the_audit_directory_count(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "reports").mkdir()
            (root / "audit").mkdir()
            outside = root / "elsewhere.csv"
            outside.write_text("client_order_id\nO-1\n")
            (root / "reports" / "orders.csv").symlink_to(outside)
            (root / "reports" / "audit.json").write_text('{"passed": true}')
            loaded = native_reports.load_directory(root)
            self.assertEqual((loaded.orders, loaded.audit, "orders.csv" in loaded.present), ([], None, False))
            (root / "audit" / "audit.json").write_text('{"passed": false}')
            self.assertEqual(native_reports.load_directory(root).audit, {"passed": False})

    def test_the_product_commit_is_the_checkout_head_whatever_the_work_tree_holds(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env ={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x.invalid", "GIT_COMMITTER_NAME": "t",
                   "GIT_COMMITTER_EMAIL": "t@x.invalid", "GIT_CONFIG_GLOBAL": "/dev/null", "PATH": "/usr/bin:/bin"}
            for argv in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "c"]):
                subprocess.run(["git", *argv], cwd=root, env=env, check=True, capture_output=True)
            head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
            self.assertEqual(metrics.product_commit(root), head)
            (root / "uncommitted.py").write_text("changed = True\n")
            self.assertEqual(metrics.product_commit(root), head)


class MarkEquityTests(unittest.TestCase):
    SUMMARY = {"starting_balance_usdt": "100000", "data_interval_minutes": 1440,
               "period_start_utc": "2026-01-01T00:00:00Z", "period_end_utc": "2026-01-04T00:00:00Z"}

    def test_equity_at_a_label_never_reads_a_later_account_row(self):
        """A long marked +100 at the day-1 close and closed an hour into day 2 for +100: the bar-close
        equity is 100000 -> 100100 -> 100100, never the +200 of pairing the day-1 mark with the day-2 close."""
        account = [{"ts_event": iso(JAN), "total": "100000"},
                   {"ts_event": iso(JAN + DAY + 3_600 * 10**9), "total": "100100"}]
        exposures = [{"ts_event_ns": JAN + LABEL, "position_id": "P", "notional_value": Decimal(1000),
                      "unrealized_pnl": Decimal(100)}]
        path = metrics.equity_path(self.SUMMARY, account, exposures)
        self.assertEqual([point.equity for point in path], [Decimal(100100), Decimal(100100), Decimal(100100)])
        self.assertEqual(metrics.mark_drawdown(self.SUMMARY, path)["max_drawdown"], 0.0)

    def test_a_position_closed_after_the_trough_label_counts_once_in_the_drawdown_split(self):
        # The day-2 long closes 30 s after the day-3 trough label: that label's exposure row holds it as of the label
        # (marked -400), and its closed cycle counts only from a later label (issue 3652).
        reports, closing = native(), JAN + 2 * DAY + LABEL + 30 * 10**9
        exit_fill = fill("O-4", "SELL", "70", closing, "E-4", "TAKER")
        reports.fills.append(exit_fill)
        reports.orders[-1].update(status="FILLED", filled_qty="1", ts_last=str(closing))
        reports.positions[-1] = position(f"{IID}-P", [reports.fills[2], exit_fill], True, "-30.20000000", "O-3", "O-4")
        reports.account.append({"ts_event": iso(closing), "total": "99979.60000000", "locked": "0"})
        reports.exposures.pop()
        drawdown = report(reports)["drawdown"]
        self.assertEqual(drawdown["trough_utc"]["value"], "2026-01-03T23:59")
        self.assertEqual(drawdown["top_instrument"]["null_reason"], None)
        self.assertEqual(drawdown["top_instrument_share_in_drawdown"]["value"], 1.0)

    def test_each_development_year_reads_its_own_mark_drawdown_from_the_carried_peak(self):
        """2024-03-01 to 2026-06-01: two whole years and a part year. The peak of year 1 carries into year 2, whose
        fall from it is year 2's drawdown; the largest year is the window's."""
        def at(text: str) -> int:
            return clock.utc_ns(text + "T00:00:00Z")
        summary = {"starting_balance_usdt": "100", "period_start_utc": "2024-03-01T00:00:00Z",
                   "period_end_utc": "2026-06-01T00:00:00Z"}
        path = [metrics.Bar(at(day), 0, Decimal(value), Decimal(0)) for day, value in
                (("2024-04-01", 120), ("2024-05-01", 108), ("2025-04-01", 90), ("2025-05-01", 130),
                 ("2026-04-01", 117))]
        found = metrics.mark_drawdown(summary, path)
        self.assertEqual([(year["mark_max_drawdown"], year["peak_utc"], year["trough_utc"]) for year in found["years"]],
                         [(0.1, "2024-04-01T00:00", "2024-05-01T00:00"), (0.25, "2024-04-01T00:00", "2025-04-01T00:00"),
                          (0.1, "2025-05-01T00:00", "2026-04-01T00:00")])
        self.assertEqual(found["max_drawdown"], max(year["mark_max_drawdown"] for year in found["years"]))
        self.assertIsNone(metrics.mark_drawdown(self.SUMMARY, path)["years"], "a window of one year or less")

    def test_account_rows_tied_on_time_keep_report_order(self):
        account = [{"ts_event": iso(JAN), "total": "100000", "locked": "0"},
                   {"ts_event": iso(JAN + 3_600 * 10**9), "total": "100050", "locked": "0"},
                   {"ts_event": iso(JAN + 3_600 * 10**9), "total": "99990", "locked": "0"}]
        path = metrics.equity_path(self.SUMMARY, account, [])
        self.assertEqual(path.equity[0], Decimal(99990))
        reports = native()
        reports.account = [*reports.account, {**reports.account[-1], "total": "100020.00000000"},
                           {**reports.account[-1]}]
        self.assertTrue(report(reports)["activity"]["account_endpoints_match"]["passed"])


class FeeAndPlanTests(unittest.TestCase):
    def test_fee_notional_includes_the_contract_multiplier(self):
        reports = native()
        for row in reports.positions:
            row["multiplier"] = "10"
        self.assertEqual(report(reports)["fees_by_liquidity_side"]["TAKER"]["notional"], "1100.00000000")

    def test_a_plan_tag_longer_than_its_column_breaks_the_plan_contract(self):
        reports = native()
        long = "plan:" + "x" * 200
        reports.orders[0]["tags"] = reports.orders[1]["tags"] = repr([long])
        sealed = report(reports)
        self.assertTrue(any(item.startswith("PLAN_TAG_TOO_LONG:") for item in sealed["limitations"]))
        rows = metrics.cycle_rows(reports, metrics.cycles(reports.positions, reports.fills))
        self.assertIsNone(rows[0]["plan_tag"])


class ReportReadMemoryTests(unittest.TestCase):
    def test_a_read_holds_room_by_the_bars_of_its_window_not_by_the_bytes_of_its_exposure_report(self):
        """#6248: six per byte held 1.29 GiB for a read that used 1.9 GiB and 5 GiB for one that used 2.8."""
        held = []
        with tempfile.TemporaryDirectory() as tmp:
            reports = Path(tmp) / "reports"
            reports.mkdir()
            self.assertIsInstance(native_reports.room(Path(tmp)), contextlib.nullcontext, "nothing to read")
            os.mkfifo(reports / "account.csv")  # no report: a read does not open it, nor does its room
            self.assertEqual(native_reports._lines(reports / "account.csv"), 0)
            (reports / "account.csv").unlink()
            for name, size in (("fills.csv", 200), ("order_events.jsonl.gz", 30), ("exposures.csv.gz", 5000)):
                (reports / name).write_bytes(b"x" * size)
            (reports / "account.csv").write_bytes(b"a row of the account\n" * 50)  # 1,050 bytes
            summary = json.dumps({"period_start_utc": "2024-01-01T00:00:00Z", "period_end_utc": "2024-01-02T00:00:00Z",
                                  "data_interval_minutes": 1}).encode()
            with mock.patch.object(native_reports.pools, "room", lambda *asked: held.append(asked)):
                native_reports.room(Path(tmp))  # no summary: the window is unknown
                (reports / "summary.json").write_bytes(summary)
                (Path(tmp) / "audit").mkdir()
                (Path(tmp) / "audit" / "audit.json").write_bytes(b"x" * 70)
                native_reports.room(reports, "the run's ingest")
                (reports / "account.csv").write_bytes(b"\n" * 2**20 + b"x" * 2**23 + b"\n")
                native_reports.room(reports)  # every line counted: a sample of pieces held 706 MiB for 790 used
        parts = 2**28 + 8 * 200 + 2 * 30  # the account report by its rows, whatever their length
        rest = 8 * len(summary) + 3 * 70 + 5000 + 2**9 * 1440
        self.assertEqual(held, [(parts + 2**10 * 50 + 6 * 5000, 1, "the report read"),
                                (parts + 2**10 * 50 + rest, 1, "the run's ingest"),
                                (parts + 2**10 * (2**20 + 1) + rest, 1, "the report read")])

    def test_a_read_streams_the_account_report_and_the_order_events_and_keeps_only_what_a_report_reads(self):
        """#6270: a year on 116 contracts wrote an account report of 2.7 GiB (a row lists every contract's margin);
        held whole and as rows, its read met the MCP service's 4 GiB alone."""
        def sealed(reports):
            return (report(reports), metrics.daily_rows(reports),
                    metrics.cycle_rows(reports, metrics.cycles(reports.positions, reports.fills)))

        def text(rows):
            found = io.StringIO()
            writer = csv.DictWriter(found, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
            return found.getvalue()
        rows = native()
        account = [{**row, "margins": "[{'type': 'MarginBalance', 'instrument_id': 'AAAUSDT-PERP.BINANCE'}]"}
                   for row in rows.account]
        events = [{"type": kind, "client_order_id": "O-1", "ts_event": JAN} for kind in ("OrderInitialized", "OrderFilled")]
        with tempfile.TemporaryDirectory() as tmp:
            reports = Path(tmp) / "reports"
            reports.mkdir()
            for name, table in (("orders.csv", rows.orders), ("fills.csv", rows.fills), ("positions.csv", rows.positions),
                                ("account.csv", account), ("fill_volumes.csv", rows.fill_volumes),
                                ("returns_series.csv", [{"ts_event_ns": at, "native_return": value}
                                                        for at, value in rows.returns])):
                (reports / name).write_text(text(table), newline="")
            (reports / "exposures.csv.gz").write_bytes(gzip.compress(text(rows.exposures).encode()))
            (reports / "order_events.jsonl.gz").write_bytes(gzip.compress(
                "".join(json.dumps(event) + "\n" for event in events).encode()))
            (reports / "summary.json").write_text(json.dumps(rows.summary))
            (Path(tmp) / "audit").mkdir()
            (Path(tmp) / "audit" / "audit.json").write_text(json.dumps({**rows.audit, "native_orders": [1, 2]}))
            whole, real = [], native_reports.paths.read_regular
            with mock.patch.object(native_reports.paths, "read_regular", lambda path: whole.append(path.name) or real(path)):
                loaded = native_reports.load_directory(Path(tmp))
            self.assertNotIn("account.csv", whole, "never held as bytes")
            self.assertEqual((type(loaded.account), type(loaded.order_events)),
                             (native_reports.AccountRows, native_reports.OrderEvents), "never held as rows")
            self.assertEqual((list(loaded.account), len(loaded.account), list(loaded.account.kept())),
                             (account, 3, rows.account))
            with mock.patch.object(native_reports.AccountRows, "__iter__", side_effect=AssertionError("read again")):
                table = runs._account(loaded.account)  # as often as it is listed (#6973)
                self.assertEqual((list(table), list(table), len(table)), (rows.account, rows.account, 3))
            self.assertEqual((list(loaded.order_events), len(loaded.order_events)), (events, 2))
            self.assertEqual(loaded.audit, {"passed": True, "native_economics": rows.audit["native_economics"]})
            self.assertIs(loaded.orders[0]["instrument_id"], loaded.orders[1]["instrument_id"], "one string a value")
            self.assertEqual(sealed(loaded), sealed(rows))
            was, same = os.stat(reports / "account.csv"), (reports / "account.csv").read_bytes()
            with open(reports / "account.csv", "r+b") as edited:  # as long, in place, its times put back
                edited.write(same.replace(b"MarginBalance", b"MarginBalancf"))
            os.utime(reports / "account.csv", ns=(was.st_atime_ns, was.st_mtime_ns))
            self.assertEqual(os.stat(reports / "account.csv")[6:9:2], was[6:9:2], "size and modification time as read")
            with self.assertRaises(Refusal) as edited_in_place:
                list(loaded.account)
            self.assertEqual(edited_in_place.exception.code, "REPORT_UNREADABLE", "the change time is no writer's")
            (reports / "account.csv").write_text(text(account[:2]), newline="")  # after the read, before its print
            with self.assertRaises(Refusal) as changed:
                list(native_reports.Listed(loaded.account))
            self.assertEqual(changed.exception.code, "REPORT_UNREADABLE", "#6277: never rows the report did not read")
            (reports / "account.csv").unlink()
            with self.assertRaises(Refusal) as gone:
                list(loaded.account)
            self.assertEqual(gone.exception.code, "REPORT_UNREADABLE")

    def test_exposure_rows_out_of_label_order_aggregate_as_rows_in_order(self):
        rows = [{"ts_event_ns": label, "position_id": "A", "notional_value": Decimal(notional),
                 "realized_pnl": Decimal(0), "unrealized_pnl": Decimal(mark)}
                for label, notional, mark in ((300, -5, 1), (100, 2, 2), (300, 1, 3), (200, 4, -4), (100, 1, 1))]
        table = native_reports.ExposureTable(rows)
        self.assertEqual(list(table.labels), [100, 200, 300])
        self.assertEqual([table.at(label) for label in (100, 200, 300, 250)],
                         [(2, Decimal(3), Decimal(3)), (1, Decimal(-4), Decimal(4)), (2, Decimal(4), Decimal(6)),
                          (0, Decimal(0), Decimal(0))])

