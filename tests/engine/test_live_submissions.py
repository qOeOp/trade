"""An order whose submission Binance's answer did not settle (engine.live_session.follow_submissions), without a node.

The loopback runs (tests.live_loopback.test_unknown_submit) show it against the rc7 adapter."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from nautilus_trader.model import OrderStatus

from engine import live, live_connection, live_session
from engine.live_records import strategy_ids
from tests.engine.test_live_gate import SYMBOL, manifest


class SubmissionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name)
        self.session = live.Session(manifest("binding"), self.output, "run", account_verified=True)
        self.source = mock.Mock()
        self.session.sources, self.session.submitted = {SYMBOL: self.source}, {}  # the start has looked before
        self.order = SimpleNamespace(client_order_id="O-1", status=OrderStatus.SUBMITTED, is_closed=False, venue_order_id=None,
                                     strategy_id=strategy_ids(self.session.manifest)[SYMBOL])
        self.cache = SimpleNamespace(orders_inflight=lambda strategy_id=None: [self.order])
        query = mock.patch.object(live_session.Strategy, "query_order")
        self.query = query.start()
        self.addCleanup(query.stop)

    def follow(self, now):
        self.session.follow_submissions(self.cache, now)

    def events(self, name):
        path = self.output / "events.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [row for row in rows if row["event"] == name]

    def test_an_inherited_one_closes_entries_and_is_asked_for_at_the_first_look(self):
        self.session.submitted = None  # a start that has not looked yet
        self.follow(1000.0)
        self.assertEqual(self.query.call_count, 1)
        self.assertIn("unverified", self.session.connection.closed)
        self.follow(1001.0)
        self.assertEqual(self.query.call_count, 1)

    def test_a_submitted_order_is_queried_natively_every_interval(self):
        self.follow(1000.0)
        self.follow(1000.0 + live_session.SUBMISSION_QUERY_SECONDS - 1)
        self.query.assert_not_called()
        self.follow(1000.0 + live_session.SUBMISSION_QUERY_SECONDS)
        self.follow(1000.0 + live_session.SUBMISSION_QUERY_SECONDS + 1)
        self.assertEqual(self.query.call_args_list, [mock.call(self.source, self.order)])
        self.assertIn("unverified", self.session.connection.closed)  # no further entry until the venue agrees
        self.assertEqual(self.events("entries_closed")[0]["client_order_id"], "O-1")
        self.follow(1000.0 + 2 * live_session.SUBMISSION_QUERY_SECONDS)
        self.assertEqual(self.query.call_count, 2)
        self.assertFalse(self.session.stopping)

    def test_one_still_unsettled_after_the_bound_takes_the_stop_path_failed(self):
        self.follow(1000.0)
        self.follow(1000.0 + live_session.SUBMISSION_UNRESOLVED_SECONDS - 1)
        self.assertFalse(self.session.stopping)
        self.follow(1000.0 + live_session.SUBMISSION_UNRESOLVED_SECONDS)
        self.assertTrue(self.session.stopping and self.session.failed)
        [row] = self.events("submission_unresolved")
        self.assertEqual((row["client_order_id"], row["seconds"]), ("O-1", live_session.SUBMISSION_UNRESOLVED_SECONDS))
        self.follow(1000.0 + live_session.SUBMISSION_UNRESOLVED_SECONDS + 1)
        self.assertEqual(len(self.events("submission_unresolved")), 1)

    def test_one_asked_for_during_a_stop_leaves_the_stops_account_read(self):
        """#6818: the read began again, so the first close waited for a second bound."""
        self.follow(1000.0)
        self.session.begin_stop("requested")
        read = self.session.account_observation = mock.Mock(purpose="stop")
        self.follow(1000.0 + live_session.SUBMISSION_QUERY_SECONDS)
        self.assertEqual(self.query.call_count, 1)
        live_connection.hold_queued(self.session)  # the gate closes for another reason meanwhile: a socket drops
        self.assertIs(self.session.account_observation, read)
        read.result.cancel.assert_not_called()

    def test_one_whose_cancel_is_unanswered_too_is_still_asked_for(self):
        self.follow(1000.0)
        self.order.status, self.order.venue_order_id = OrderStatus.PENDING_CANCEL, None
        self.follow(1000.0 + live_session.SUBMISSION_QUERY_SECONDS)
        self.assertEqual(self.query.call_args_list, [mock.call(self.source, self.order)])

    def test_a_held_start_asks_for_an_inherited_order_and_neither_closes_the_gate_nor_stops(self):
        self.session.mode, self.session.sources = "held", {}
        keeper = mock.Mock()
        self.session.keepers = {SYMBOL: keeper}
        self.follow(1000.0)
        self.follow(1000.0 + live_session.SUBMISSION_UNRESOLVED_SECONDS)
        self.assertEqual(self.query.call_args_list, [mock.call(keeper, self.order)])
        self.assertEqual((self.session.connection.closed, self.session.stopping, self.session.failed), ({}, False, False))

    def test_a_settled_order_is_no_longer_followed(self):
        self.follow(1000.0)
        self.order.status, self.order.venue_order_id = OrderStatus.PENDING_CANCEL, "1"  # Binance has it
        self.follow(1000.0 + live_session.SUBMISSION_UNRESOLVED_SECONDS)
        self.query.assert_not_called()
        self.assertEqual((self.session.submitted, self.session.stopping), ({}, False))


if __name__ == "__main__":
    unittest.main()
