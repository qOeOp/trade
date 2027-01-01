"""Input identity: path-free export fingerprints, market input export AS OF the pinned commit, and
lifecycle evidence read from the ledger."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ledger import evidence
from registration import inputs, seams
from tests.ledger.dolt import BINARY, MARKET_DAY, SKIP, product_bundle
from tests.registration.world import LINE_WINDOW, FakeMarket, World, months_rows
from tests.helpers import refused, tempdir


class FingerprintTests(unittest.TestCase):
    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="fp-", dir="/tmp")

    def export(self, name: str, seconds: float, **receipt) -> dict:
        root = self.root / name / "export"
        (root / "AAAUSDT").mkdir(parents=True)
        (root / "AAAUSDT" / "bars.parquet").write_bytes(b"bars")
        (root / "AAAUSDT" / "export.json").write_text(json.dumps({
            "symbol": "AAAUSDT", "seconds": seconds, "assumed": {"taker_fee": "0.0005"},
            "pieces": [{"episode": None, "counts": {"last": 1}}], **receipt}, indent=1))
        membership = self.root / name / "membership.json"
        membership.write_text('{"market_day": "c", "universe_rule": "r", "membership": {}}')
        return {"root": root, "membership_file": membership, "symbols": ["AAAUSDT"]}

    def test_the_semantic_identity_is_what_a_replay_reads(self):
        base = self.export("base", 1.0)
        kept = inputs.export_fingerprint(base, semantic=True)
        unread = self.export("unread", 1.0, commit="c2", terms_observed_at=2, coverage={"interpretation": "another"},
                             pieces=[{"episode": None, "counts": {"last": 2}}])
        unread["membership_file"].write_text('{"market_day": "c2", "universe_rule": "r2", "membership": {}}')
        (unread["root"] / "lifecycle-evidence").mkdir()
        (unread["root"] / "lifecycle-evidence" / "lifecycle.json").write_text('{"market_day": "c2"}')
        self.assertEqual(inputs.export_fingerprint(unread, semantic=True), kept)
        self.assertNotEqual(inputs.export_fingerprint(unread, semantic=False), inputs.export_fingerprint(base, semantic=False))
        for name, receipt in (("fees", {"assumed": {"taker_fee": "0.0007"}}),
                              ("episode", {"pieces": [{"episode": {"index": 1}, "counts": {"last": 1}}]})):
            with self.subTest(read=name):
                self.assertNotEqual(inputs.export_fingerprint(self.export(name, 1.0, **receipt), semantic=True), kept)
        (base["root"] / "AAAUSDT" / "export.json").write_text('{"symbol": "AAAUSDT"}')
        self.assertEqual(refused(inputs.export_fingerprint, base, semantic=True).code, "EXPORT_CONTENT_INVALID")

    def test_the_semantic_identity_ignores_location_and_export_time(self):
        first, second = self.export("a", 1.5), self.export("b", 9.0)
        semantic = inputs.export_fingerprint(first, semantic=True)
        self.assertEqual(semantic, inputs.export_fingerprint(second, semantic=True))
        self.assertNotEqual(inputs.export_fingerprint(first, semantic=False)["export_content_sha256"],
                            inputs.export_fingerprint(second, semantic=False)["export_content_sha256"])
        (second["root"] / "AAAUSDT" / "bars.parquet").write_bytes(b"other bars")
        self.assertNotEqual(semantic, inputs.export_fingerprint(second, semantic=True))
        second["membership_file"].write_text('{"membership": {"BBBUSDT": []}}')
        self.assertNotEqual(inputs.export_fingerprint(first, semantic=True),
                            inputs.export_fingerprint({**first, "membership_file": second["membership_file"]},
                                                      semantic=True))

    def test_other_contracts_in_a_shared_cache_root_are_not_part_of_the_identity(self):
        selected = self.export("selected", 1.0)
        (selected["root"] / "lifecycle-evidence").mkdir()
        (selected["root"] / "lifecycle-evidence" / "lifecycle.json").write_text('{"market_day": "c"}')
        # The values the whole-root walk gave for a root holding exactly the selected contracts.
        pinned = {True: "34ed3ee27289f79a3fb73efac833e91c476acb7a945a6e210b093f24829e0105",
                  False: "6ea285768bd9b9d4c73a683b44ed585957b77252e0f943b7baeae71ffcfd098b"}
        for semantic, value in pinned.items():
            with self.subTest(semantic=semantic):
                self.assertEqual(inputs.export_fingerprint(selected, semantic)["export_content_sha256"], value)
        other = selected["root"] / "BBBUSDT"
        other.mkdir()
        (other / "bars.parquet").write_bytes(b"other contract")
        for semantic, value in pinned.items():
            with self.subTest(semantic=semantic, shared=True):
                self.assertEqual(inputs.export_fingerprint(selected, semantic)["export_content_sha256"], value)
        both = {**selected, "symbols": ["AAAUSDT", "BBBUSDT"]}
        self.assertNotEqual(inputs.export_fingerprint(both, semantic=True)["export_content_sha256"], pinned[True])
        os.symlink(other / "bars.parquet", other / "alias.parquet")
        self.assertEqual(inputs.export_fingerprint(selected, True)["export_content_sha256"], pinned[True])
        self.assertEqual(refused(inputs.export_fingerprint, both, semantic=True).code, "EXPORT_CONTENT_INVALID")

    def test_links_and_a_missing_membership_file_are_refused(self):
        linked = self.export("linked", 1.0)
        os.symlink(linked["root"] / "AAAUSDT" / "bars.parquet", linked["root"] / "AAAUSDT" / "alias.parquet")
        missing = self.export("missing", 1.0)
        missing["membership_file"].unlink()
        moved = self.export("moved", 1.0)
        os.symlink(moved["membership_file"], self.root / "moved" / "link.json")
        for value in (linked, missing, {**moved, "membership_file": self.root / "moved" / "link.json"}):
            with self.subTest(value=value):
                caught = refused(inputs.export_fingerprint, value, semantic=True)
            self.assertEqual(caught.code, "EXPORT_CONTENT_INVALID")


class MarketInputTests(unittest.TestCase):
    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="mi-", dir="/tmp")
        patcher = patch.object(tempfile, "tempdir", str(self.root))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.market = FakeMarket({MARKET_DAY: months_rows(), "e" * 32: [],
                                  "o" * 32: months_rows(months=["2025-06"], symbols=["OLDUSDT"])})

    def test_the_identity_names_the_notices_a_run_gave_its_source_and_no_other_inputs_change(self):
        """engine.load takes a PRE_CLOSE without a lifecycle bundle from this name only."""
        with seams.use(market=lambda profile: profile), patch.object(
                self.market, "export_catalogs", wraps=self.market.export_catalogs) as exported:
            identity = inputs.market_inputs(self.market, MARKET_DAY, LINE_WINDOW, {"symbols": ["BBBUSDT"]}, None, False, None,
                                            klines=tuple, notices={"BBBUSDT": 7})["identity"]
        self.assertEqual((identity.pop("run_notices"), exported.call_args.kwargs["notices"]), ({"BBBUSDT": 7}, {"BBBUSDT": 7}))
        self.assertEqual(identity, self.call(selection={"symbols": ["BBBUSDT"]})["identity"])

    def call(self, market=None, at=MARKET_DAY, selection=None, lifecycle_bundle=None, window=LINE_WINDOW):
        with seams.use(market=lambda profile: profile):
            return inputs.market_inputs(market or self.market, at, window,
                                        {"universe": True} if selection is None else selection,
                                        lifecycle_bundle, True, None, klines=tuple)

    def code(self, **kwargs) -> str:
        return refused(lambda: self.call(**kwargs)).code

    def test_the_universe_selection_takes_every_member_intersecting_the_trading_window(self):
        exported = self.call()
        identity = exported["identity"]
        self.assertEqual((identity["market_day"], identity["universe_rule"], identity["symbols"]),
                         (MARKET_DAY, "usdt-perp-listed30d-v1", ["AAAUSDT", "BBBUSDT"]))
        self.assertNotIn("membership", identity, "the membership file holds it")
        window = (LINE_WINDOW["start"], LINE_WINDOW["end"])
        path = self.market.membership_path(MARKET_DAY, window[1])["membership"]
        self.assertEqual(json.loads(exported["membership_file"].read_text())["membership"],
                         {symbol: [[max(lo, window[0]), min(hi, window[1])] for lo, hi in path[symbol] if lo < window[1]
                                   and window[0] < hi] for symbol in ("AAAUSDT", "BBBUSDT")},
                         "the file a strategy reads holds the input window only")
        again = self.call()
        self.assertEqual(again["identity"], identity)
        chosen = self.call(selection={"symbols": ["BBBUSDT"]})["identity"]
        self.assertEqual(chosen["symbols"], ["BBBUSDT"])
        self.assertNotEqual(chosen["export_content_sha256"], identity["export_content_sha256"])

    def test_halts_split_only_when_the_membership_ends_with_the_input_window(self):
        given = []
        export = self.market.export_catalogs

        def recorded(*args, **kwargs):
            given.append((kwargs["split_halts"], kwargs["bars"]))
            return export(*args, **kwargs)
        with patch.object(self.market, "export_catalogs", recorded), seams.use(market=lambda profile: profile):
            inputs.market_inputs(self.market, MARKET_DAY, LINE_WINDOW, {"universe": True}, None, True, None, klines=tuple)
            found = inputs.market_inputs(self.market, MARKET_DAY, LINE_WINDOW, {"universe": True}, None, True, None, klines=tuple,
                                         membership_end=LINE_WINDOW["end"], bars={"AAAUSDT": {7: None}})
        self.assertEqual(given, [(True, None), (False, {"AAAUSDT": {7: None}})])
        self.assertEqual(found["identity"]["run_bars"], {"AAAUSDT": {"7": None}})  # #6622: not a replay of the whole inputs

    def test_cleanup_removes_a_fresh_export_root_and_keeps_a_shared_one(self):
        for fresh in (True, False):
            with self.subTest(fresh=fresh):
                root = Path(tempfile.mkdtemp(dir=self.root))
                membership = Path(tempfile.mkdtemp(dir=self.root)) / "membership.json"
                membership.write_text("{}")
                inputs.cleanup({"root": root, "fresh": fresh, "membership_file": membership})
                self.assertFalse(membership.parent.exists())
                self.assertEqual(root.exists(), not fresh, "a cache root other replays read stays")

    def test_an_export_lies_where_the_service_says_on_docker_desktop_alone(self):
        """#6550: in a directory shared with the computer each file of an export holds a host file open."""
        own = tempdir(self.addCleanup, prefix="own-", dir="/tmp") / "exports"
        for desktop, fresh, there in ((True, True, True), (False, True, False), (True, False, True),
                                      (False, False, False)):
            with self.subTest(desktop=desktop, fresh=fresh), patch.dict(os.environ, TRADE_EXPORTS=str(own)), \
                    seams.use(market=lambda profile: profile), patch.object(inputs.runtime_inputs, "wanted", return_value=desktop):
                found = inputs.market_inputs(self.market, MARKET_DAY, LINE_WINDOW, {"universe": True}, None, fresh, None, klines=tuple)
                self.assertEqual(found["root"].parent == own, there)
                self.assertNotEqual(found["membership_file"].parent.parent, own)  # the stages read it by its path
                inputs.cleanup({**found, "fresh": True})
                self.assertFalse(found["root"].exists())
        from market import export
        for fresh, place in ((True, own), (False, own / export.default_cache().name)):  # where the start sweep looks for it
            with patch.object(export, "export_catalogs", return_value={"root": own, "receipts": {}}) as made:
                seams.Market({"name": "m"}).export_catalogs(MARKET_DAY, [], 0, 1, None, None, fresh, root=own)
            self.assertEqual(made.call_args.args[8], place)

    def test_selection_universe_timeframe_and_market_day_refusals(self):
        for selection in ({"universe": True, "symbols": ["AAAUSDT"]}, {}, {"symbols": ["AAAUSDT", "AAAUSDT"]},
                          {"symbols": []}, {"symbols": [""]}, {"universe": False}):
            with self.subTest(selection=selection):
                self.assertEqual(self.code(selection=selection), "SYMBOL_SELECTION_INVALID")
        self.assertEqual(self.code(at="e" * 32), "UNIVERSE_EMPTY")
        self.assertEqual(self.code(at="o" * 32), "UNIVERSE_EMPTY")
        self.assertEqual(self.code(at="x" * 32), "MARKET_DAY_UNRESOLVED")
        gone = seams.Market({"name": "m", "root": "/no/such/market"})  # no day's fault (#6941)
        for read in (gone.resolve_day, gone.days):
            self.assertEqual(refused(read, MARKET_DAY).code, "MARKET_UNREACHABLE")
        from types import SimpleNamespace
        from cli import research_commands
        from shared.refusals import refuse
        with seams.use(resolve_runtime=lambda _: (_ for _ in ()).throw(refuse("RUNTIME_UNAVAILABLE", "no docker"))):
            self.assertEqual(refused(research_commands.source_review, SimpleNamespace(runtime="main")).code,
                             "RUNTIME_UNAVAILABLE")
        self.assertEqual(self.code(market=FakeMarket({MARKET_DAY: months_rows()}, timeframe="5m")),
                         "EXPORT_TIMEFRAME")


@unittest.skipUnless(BINARY, SKIP)
class LifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World("lifecycle")
        cls.addClassCleanup(cls.world.close)
        manifest = {"market_day": MARKET_DAY, "episodes": {"AAAUSDT": [{"symbol": "AAAUSDT"}]}}
        product_bundle(cls.world.conn, "lifecycle-" + MARKET_DAY, {"lifecycle.json": json.dumps(manifest).encode(),
                                                                      "sources/delisting.html": b"<p>delisted</p>"},
                       kind="lifecycle")
        product_bundle(cls.world.conn, "lifecycle-" + "n" * 32, {"notes.txt": b"no manifest"}, kind="lifecycle")
        product_bundle(cls.world.conn, "lifecycle-" + "q" * 32,  # names another commit
                       {"lifecycle.json": json.dumps(manifest).encode()}, kind="lifecycle")

    def test_a_lifecycle_bundle_is_validated_against_the_pinned_market_day_and_exported(self):
        world = self.world
        episodes, files = inputs.load_lifecycle(world.profile, "lifecycle-" + MARKET_DAY, MARKET_DAY,
                                                market=world.market)
        self.assertEqual(episodes, {"AAAUSDT": [{"symbol": "AAAUSDT"}]})
        self.assertEqual(files["sources/delisting.html"], b"<p>delisted</p>")
        exported = inputs.market_inputs(world.market, MARKET_DAY, LINE_WINDOW, {"universe": True},
                                        "lifecycle-" + MARKET_DAY, True, world.profile, klines=tuple)
        self.assertEqual(exported["identity"]["lifecycle_bundle"], "lifecycle-" + MARKET_DAY)
        self.assertTrue((Path(exported["root"]) / "lifecycle-evidence" / "sources" / "delisting.html").is_file())
        plain = inputs.market_inputs(world.market, MARKET_DAY, LINE_WINDOW, {"universe": True}, None, True, None, klines=tuple)
        self.assertNotEqual(plain["identity"]["export_content_sha256"], exported["identity"]["export_content_sha256"])

    def test_missing_unbound_or_damaged_lifecycle_evidence_is_refused(self):
        world = self.world
        cases = [("lifecycle-" + "z" * 32, MARKET_DAY), ("lifecycle-" + "n" * 32, MARKET_DAY),
                 ("lifecycle-" + MARKET_DAY, "n" * 32), ("lifecycle-" + "q" * 32, MARKET_DAY)]
        for bundle, commit in cases:
            with self.subTest(bundle=bundle, commit=commit):
                caught = refused(inputs.load_lifecycle, world.profile, bundle, commit, market=world.market)
            self.assertEqual(caught.code, "LIFECYCLE_INPUT")
        real = evidence._fetch

        def altered(conn, bundle):
            head, rows = real(conn, bundle)
            return head, [(path, content + b" ", stored) for path, content, stored in rows]

        with patch.object(evidence, "_fetch", altered):
            caught = refused(inputs.load_lifecycle, world.profile, "lifecycle-" + MARKET_DAY, MARKET_DAY,
                             market=world.market)
        self.assertEqual(caught.code, "LIFECYCLE_INPUT")
        self.assertEqual(refused(inputs.market_inputs, world.market, MARKET_DAY, LINE_WINDOW, {"universe": True},
                                 "lifecycle-" + "n" * 32, True, world.profile, klines=tuple).code, "LIFECYCLE_INPUT")

    def test_an_export_names_the_intervals_imported_on_demand_it_holds(self):
        with tempfile.TemporaryDirectory() as temp:
            for period in ("1-MINUTE", "15-MINUTE", "1-DAY"):
                (Path(temp) / f"BTCUSDT/data/bars/BTCUSDT-PERP.BINANCE-{period}-LAST-EXTERNAL").mkdir(parents=True)
            self.assertEqual(inputs._exported_on_demand(Path(temp)), [])
            (Path(temp) / "BTCUSDT/data/bars/BTCUSDT-PERP.BINANCE-5-MINUTE-LAST-EXTERNAL").mkdir()
            self.assertEqual(inputs._exported_on_demand(Path(temp)), ["5m"])
