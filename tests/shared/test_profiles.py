"""One profile structure: `holds` says research, paper or market, `kind` the lifecycle."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from ledger import db
from shared import profiles
from tests.helpers import refused


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        patcher = mock.patch.dict(os.environ, {"TRADE_LEDGER_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, name: str, value: dict) -> None:
        (self.home / f"{name}.json").write_text(json.dumps(value))

    def test_markets_and_ledgers_are_told_apart_by_what_they_hold(self):
        ledger = db.LedgerProfile(name="research", database="research", service_root=Path("/srv"), kind="active")
        self.assertEqual(ledger.as_json()["holds"], "research")
        self.write("research", ledger.as_json())
        self.write("market", {"name": "market", "holds": "market", "kind": "active", "root": "/srv/market"})
        self.write("copy", {"name": "copy", "holds": "market", "kind": "isolated", "root": "/srv/copy"})
        self.assertEqual(sorted(db.profiles()), ["research"])
        self.assertEqual(profiles.market(None)["root"], "/srv/market")
        for named in ("copy", str(self.home / "copy.json")):
            self.assertEqual(profiles.market(named)["kind"], "isolated")
        self.assertEqual(refused(profiles.market, "research").code, "LEDGER_KIND")
        self.write("rootless", {"name": "rootless", "holds": "market", "kind": "isolated"})
        self.assertEqual(refused(profiles.market, "rootless").code, "LEDGER_KIND")

    def test_two_active_markets_or_a_dangling_link_are_refused_not_chosen(self):
        self.write("a", {"name": "a", "holds": "market", "kind": "active", "root": "/srv/a"})
        self.write("b", {"name": "b", "holds": "market", "kind": "active", "root": "/srv/b"})
        self.assertEqual(refused(profiles.market, None).code, "LEDGER_UNKNOWN")
        (self.home / "gone.json").symlink_to(self.home / "nowhere.json")
        self.assertEqual(refused(profiles.new_file, "gone").code, "PROFILE_EXISTS")

