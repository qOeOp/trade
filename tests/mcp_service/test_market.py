"""market_follow: the call refuses a range as `market follow` refuses it, writes the range to market-import's scope
file and answers a task that ends with market-import's first finished round on that range. If this fails, an Agent
cannot set what market-import keeps, or waits on a round that never names its range."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time
import unittest
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

import anyio
import mcp

from cli.main import build_parser
from market import health, scope as ranges
from mcp_service import market, server, tasks
from shared.errors import Refusal


def finished(found: tasks.Tasks, task_id: str) -> tuple:
    for _ in range(400):
        status, _ = found.status(task_id)
        if status["state"] == "finished":
            return found.result(task_id)
        time.sleep(0.01)
    raise AssertionError(f"task {task_id} did not finish")


class MarketFollowTests(unittest.TestCase):
    def setUp(self) -> None:
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.market = market.Market(self.home / "scope" / "scope.json", self.home / "status.json", build_parser())
        self.tool = market.tool(build_parser())
        self.tasks = tasks.Tasks(self.home)
        self.addCleanup(self.tasks.stop, 5)
        patcher = patch.object(market, "POLL_SECONDS", 0.01)
        patcher.start()
        self.addCleanup(patcher.stop)

    def submit(self, arguments: dict) -> tuple:
        scope = self.market.range_of(self.tool, arguments)
        return self.tasks.submit(self.tool, arguments, work=lambda stopped: self.market.work(scope, stopped),
                                 progress=self.market.progress)

    def round_of(self, record: dict, **status) -> None:
        health.write_status(self.market.status, {"at": datetime.now(UTC).isoformat(), "kinds": {},
                                                 "next_round": None, "scope": record, **status})

    def test_the_state_is_the_range_and_the_last_status_as_written(self) -> None:
        self.assertEqual(self.market.state(), {"scope": None, "status": None})
        answer, error = self.submit({"bars_from": "2025-01"})
        self.assertFalse(error, answer)
        record = json.loads(self.market.scope.read_text())
        self.round_of(record, waiting_for="scope")
        self.assertEqual(self.market.progress()[1:], ["market-import waits for its scope"])
        self.assertNotIn("None", self.market.progress()[0])
        self.assertEqual(self.market.state()["scope"], record)
        self.assertEqual(self.market.state()["status"]["waiting_for"], "scope")
        self.market.status.write_text("{")
        with self.assertRaises(Refusal) as caught:
            self.market.state()
        self.assertEqual(caught.exception.code, "MARKET_IMPORT_UNREADABLE")

    def test_its_options_are_market_follows_range_options(self) -> None:
        self.assertEqual(set(self.tool.schema["properties"]),
                         {"bar_symbols", "bars_from", "symbols", "metrics_from", "metrics_pool", "trades_from"})
        self.assertEqual(self.tool.schema["required"], ["bars_from"])

    def test_a_range_market_follow_refuses_is_refused_and_writes_nothing(self) -> None:
        for arguments, code in (({"bars_from": "2025-13"}, "USAGE_ERROR"),
                                ({"bars_from": "2025-01", "symbols": ["BTCUSDT"]}, "USAGE_ERROR"),
                                ({"bars_from": "2025-01", "bar_symbols": ["BTCUSDT", "BTCUSDT"]}, "EMPTY_SYMBOLS"),
                                # dropped by the range, so the call would succeed and import neither (#6605)
                                ({"bars_from": "2025-01", "trades_from": "2025-02"}, "USAGE_ERROR"),
                                ({"bars_from": "2025-01", "metrics_from": "2025-02-01"}, "USAGE_ERROR"),
                                ({"bars_from": "2025-01", "metrics_from": "2025-02-01", "metrics_pool": True,
                                  "trades_from": "2025-02"}, "USAGE_ERROR")):
            with self.subTest(code=code), self.assertRaises(Exception) as refused:
                self.market.range_of(self.tool, arguments)
            self.assertEqual(getattr(refused.exception, "code", None), code)
        self.assertFalse(self.market.scope.exists())

    def test_the_task_ends_with_the_first_finished_round_on_its_range(self) -> None:
        submitted, error = self.submit({"bars_from": "2025-01", "symbols": ["BTCUSDT"], "metrics_from": "2025-01-05",
                                        "trades_from": "2025-02"})
        self.assertFalse(error)
        record = json.loads(self.market.scope.read_text())
        self.assertEqual(ranges.read_scope(self.market.scope), ranges.scope_of(
            date(2025, 1, 1), ["BTCUSDT"], date(2025, 1, 5), date(2025, 2, 1)))
        old = datetime.now(UTC) - timedelta(hours=1)
        health.write_status(self.market.status, {"at": old.isoformat(), "kinds": {}, "scope": record})  # before it
        self.round_of(record, running_since="2025-03-01T00:00:00+00:00",  # still running
                      kinds={"trades": {"BTCUSDT": {"state": "lagging", "next_month": "2025-02", "rows": 9}}})
        time.sleep(0.1)
        running = self.tasks.status(submitted["task_id"])[0]
        self.assertEqual(running["state"], "running")
        self.assertEqual(running["progress"], ["market-import round running since 2025-03-01T00:00:00+00:00",
                                               "trades BTCUSDT: lagging (next_month 2025-02)"])
        self.round_of(record, kinds={"bars": {"scope": {"state": "caught_up"}}})
        answer, error = finished(self.tasks, submitted["task_id"])
        self.assertFalse(error)
        self.assertEqual(answer["kinds"], {"bars": {"scope": {"state": "caught_up"}}})

    def test_a_refused_round_or_a_stopped_kind_is_an_error(self) -> None:
        for status in ({"round_refusal": {"code": "MARKET_UNREACHABLE"}},
                       {"kinds": {"trades": {"BTCUSDT": {"state": "stopped"}}}}):
            with self.subTest(status=status):
                submitted, _ = self.submit({"bars_from": "2025-01"})
                self.round_of(json.loads(self.market.scope.read_text()), **status)
                self.assertTrue(finished(self.tasks, submitted["task_id"])[1])

    def test_a_cancel_or_a_later_call_ends_the_watch_and_the_range_stays(self) -> None:
        first, _ = self.submit({"bars_from": "2025-01"})
        second, _ = self.submit({"bars_from": "2024-06"})
        answer, error = finished(self.tasks, first["task_id"])
        self.assertTrue(error)
        self.assertIn("replaced", answer["message"])
        self.tasks.cancel(second["task_id"])
        answer, error = finished(self.tasks, second["task_id"])
        self.assertEqual((answer["code"], error), ("TASK_CANCELLED", True))
        self.assertEqual(ranges.read_scope(self.market.scope).bars_from, date(2024, 6, 1))

    def test_through_the_server_and_without_market_import(self) -> None:
        async def session(given):
            async with mcp.Client(server.build(self.home, tasks=self.tasks, market=given)) as client:
                done = await client.call_tool("market_follow", {"bars_from": "2025-01"})
                if given is not None:  # its progress was empty
                    status = await client.call_tool("task_status", {"task_id": json.loads(done.content[0].text)["task_id"]})
                    self.assertEqual(json.loads(status.content[0].text)["progress"],
                                     ["market-import has written no status yet"])
                return done, await client.call_tool("market_follow", {"bars_from": "2025-13"})
        async def twice():
            async with mcp.Client(server.build(self.home, tasks=self.tasks, market=self.market)) as client:
                return [json.loads((await client.call_tool("market_follow", {"bars_from": "2025-02"})).content[0].text)
                        ["task_id"] for _ in range(2)]
        (done, bad), (unset, _) = anyio.run(session, self.market), anyio.run(session, None)
        first, again = anyio.run(twice)

        async def undated():
            async with mcp.Client(server.build(self.home, tasks=self.tasks, market=self.market)) as client:
                return await client.call_tool("market_follow", {"bars_from": "2025-01", "symbols": ["BTCUSDT"]})
        self.assertEqual(json.loads(anyio.run(undated).content[0].text)["missing"], ["metrics_from", "trades_from"],
                         "its own arguments, not a command line's flags (#6605)")
        self.assertEqual(first, again)  # the same range joins the running watch
        self.assertFalse(done.is_error)
        self.assertEqual(json.loads(bad.content[0].text)["code"], "USAGE_ERROR")
        self.assertEqual(json.loads(unset.content[0].text)["code"], "MARKET_IMPORT_UNSET")


if __name__ == "__main__":
    unittest.main()
