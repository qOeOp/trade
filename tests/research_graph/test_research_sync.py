"""A research mirror syncs itself and starts no sync on request."""
import json
import threading
import unittest
from unittest import mock

from tests.research_graph.test_serve import ask, started
from ledger import replica


class ResearchSyncTests(unittest.TestCase):
    def setUp(self):
        self.sync = mock.Mock()
        self.sync.status.return_value = {"state": "idle", "ledger_commit": "a" * 32}
        self.sync.request.return_value = {"state": "syncing"}
        self.upstream = started(self, replica.handler(self.sync, frozenset()))
        host = f"127.0.0.1:{self.upstream.server_port}"
        self.upstream.RequestHandlerClass = replica.handler(self.sync, frozenset({host}))

    def test_the_mirror_syncs_on_its_own_until_stopped(self):
        stop, calls = threading.Event(), []
        sync = mock.Mock()
        sync.request.side_effect = lambda: calls.append(1) or (stop.set() if len(calls) == 3 else None)
        worker = threading.Thread(target=replica.keep_synced, args=(sync, stop, 0.01), daemon=True)
        worker.start()
        worker.join(5)
        self.assertFalse(worker.is_alive(), "the loop ends once stopped")
        self.assertEqual(len(calls), 3, "a sync at start and one per interval, none after stop")

    def test_the_mirror_answers_its_status_and_starts_no_sync_on_request(self):
        host = f"127.0.0.1:{self.upstream.server_port}"
        status = ask(self, self.upstream, "GET", "/api/research/sync", Host=host)
        self.assertEqual((status.status, json.loads(status.read())), (200, {"state": "idle", "ledger_commit": "a" * 32}))
        for method in ("POST", "PUT", "DELETE"):
            self.assertEqual(ask(self, self.upstream, method, "/api/research/sync", Host=host,
                                 **{"Sec-Fetch-Site": "same-origin"}).status, 404, method)
        self.sync.request.assert_not_called()
