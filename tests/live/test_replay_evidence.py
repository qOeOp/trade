"""Live runs a candidate only with a replay of it behind the run (R2, user 2026-11-12): preparation records each
completed, audited replay of that source on Live's instruments in bars, inside a window its research already saw, by the
replay code of the execution image, and a run that records none is refused at its start; the runner then needs one that
started near the USDT wallet. A run without one may still check the account, so the wallet a replay must start near is
read first (G-69, 2026-11-21). Throwaway Dolt only."""

from datetime import UTC, datetime
from decimal import Decimal
import hashlib
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from engine.live_errors import LiveRefusal
from engine.live_venue import EVIDENCE_TOLERANCE, require_evidence
from ledger import db
from live import admission, control, dossier, runs, state
from tests.ledger.dolt import BINARY, RUNTIME, SKIP
from tests.live.authority_fixture import IDENTITY, install, launch, prepare
from tests.live.test_runs import LiveFixture
from tests.ledger.dolt import source
from tests.registration.world import ACCOUNT, RUNNER_ARGV, World, capture, config
from report import history
from shared.refusals import refuse
from tests.helpers import refused

UNFALSIFIED = runs.admission.unfalsified  # LiveFixture stands it in; the history test below reads the ledger
CODE = {"source_files_sha256": {"engine/run.py": "1" * 64}, "audit_source_sha256": "2" * 64,
        "dependency_lock_sha256": "3" * 64}


def moment(day: str) -> datetime:
    return datetime.fromisoformat(day).replace(tzinfo=UTC)


def wallet(balance: str) -> dict:
    return {"account": {"assets": [{"asset": "USDT", "walletBalance": balance}]}}


@unittest.skipUnless(BINARY, SKIP)
class ReplayEvidenceTests(LiveFixture):
    PATCH_EVIDENCE = False

    @classmethod
    def setUpClass(cls):
        cls.world = World("live-evidence")
        cls.addClassCleanup(cls.world.close)
        cls.candidate = {"candidate": "rsi@1", "source": source("root")}
        review = cls.world.prechecked(cls.candidate["source"])  # a precheck is no evidence
        registered = cls.world.register(cls.world.body(["rsi@1"], {"rsi@1": review}, comparison=None))
        cls.world.research_trial(registered["registration_id"], cls.candidate["source"])  # trades January 2026

    def prepare(self, run_id: str, evidence_code: dict = CODE, leverage: str = "3", **options) -> dict:
        """Preparation at the ledger's head; the execution image runs CODE, every replay image `evidence_code`."""
        described = lambda identity, _: CODE if identity["image_ref"] == IDENTITY["image_ref"] else evidence_code
        with patch("live.runs.read_universe"), \
                patch.object(runs.image, "resolve",
                             side_effect=lambda ref, **_: IDENTITY if ref == IDENTITY["image_ref"] else {"image_ref": ref}), \
                patch.object(runs.image, "inspect_runtime", side_effect=described), \
                patch.object(runs.image, "require_main_build"), \
                patch.object(runs.image, "declared_warmup", return_value={}):
            return prepare(self.root, run_id, self.world.profile, db.head_commit(self.world.conn),
                           self.candidate["candidate"], ["AAAUSDT"], b"{}", self.credentials, IDENTITY["image_ref"],
                           scope=self.scope, environment="live", drawdown_brake="0.15", duration_seconds=60, leverage=leverage,
                           market_root=Path("unused"), credential_ref="a" * 32, request_id="prepare-" + run_id,
                           **options)

    def read_ahead(self, leverage: str = "3") -> list[dict]:
        """dossier.replay_evidence, which the page shows before preparing, on the same images as prepare."""
        with patch.object(runs.image, "resolve",
                          side_effect=lambda ref, **_: IDENTITY if ref == IDENTITY["image_ref"] else {"image_ref": ref}), \
                patch.object(runs.image, "inspect_runtime", side_effect=lambda identity, _: CODE):
            return dossier.replay_evidence(self.world.profile, db.head_commit(self.world.conn),
                                        hashlib.sha256(self.candidate["source"]).hexdigest(), ["AAAUSDT"], IDENTITY["image_ref"],
                                        leverage)

    def refused(self, run_id: str, **options) -> str:
        caught = refused(lambda: self.prepare(run_id, **options), error=LiveRefusal)
        self.assertFalse((state.directory(self.root, run_id) / "inputs" / "manifest.json").exists())
        return caught.code

    def unbacked(self, run_id: str, **options) -> str:
        """Prepared with no replay recorded, then refused at its start, before any key or container; the runner
        refuses it too. Returns the start's refusal code."""
        manifest = self.prepare(run_id, **options)
        self.assertEqual(manifest["evidence"], [])
        self.assertEqual(refused(require_evidence, wallet("100"), manifest, error=LiveRefusal).code, "LIVE_EVIDENCE_MISSING")
        with patch.object(runs, "_credentials", side_effect=AssertionError("key read")):
            return refused(launch, self.root, run_id, self.credentials, "run", scope=self.scope, error=LiveRefusal).code

    def explore(self, symbols=("AAAUSDT",), days=2, **capture_options) -> int:
        """An explore trading `days` days from 2026-01-06."""
        data = self.candidate["source"]
        trial_id = self.world.open_precheck(data, {"symbols": list(symbols)}, purpose="explore", days=days)
        capture(self.world.conn, trial_id, data, purpose="explore", fingerprint={"fills": {"sha256": "f" * 64}},
                **capture_options)
        return trial_id

    def test_a_start_is_refused_without_evidence_and_accepted_with_it(self):
        self.assertEqual(self.unbacked("no-replay"), "LIVE_EVIDENCE_MISSING")
        self.assertEqual(self.read_ahead(), [])
        self.explore(audit_exit=1)  # its audit did not pass
        self.explore(symbols=("BBBUSDT",))  # not Live's instruments
        self.explore(days=40)  # runs past the research window's end: a window research never saw
        self.assertEqual(self.unbacked("unbacked"), "LIVE_EVIDENCE_MISSING")
        backing = self.explore()
        other_code = {**CODE, "audit_source_sha256": "4" * 64}
        self.assertEqual(self.unbacked("other-replay-code", evidence_code=other_code), "LIVE_EVIDENCE_MISSING")
        # The replay traded at leverage 3 (its effective configuration): it backs no run at another leverage.
        self.assertEqual(self.unbacked("other-leverage", leverage="5"), "LIVE_EVIDENCE_MISSING")

        manifest = self.prepare("backed")
        found = {"trial_id": backing, "starting_balance_usdt": "100000", "image_ref": RUNTIME["image_ref"]}
        self.assertEqual(manifest["evidence"], [found])
        self.assertEqual(self.read_ahead(), [found], "the page shows what preparation records")
        self.assertEqual(self.read_ahead("5"), [], "at another leverage too")
        self.assertEqual(manifest["research_at"], db.head_commit(self.world.conn))
        review = runs.review(self.world.profile, manifest)
        self.assertEqual(review["evidence"], [found])

        # The runner compares that balance with the USDT wallet the venue reports when it starts.
        near = Decimal("100000") * (1 + EVIDENCE_TOLERANCE)
        self.assertEqual(require_evidence(wallet(str(near)), manifest), found)
        self.assertEqual(refused(require_evidence, wallet("90"), manifest,
                                 error=LiveRefusal).code, "LIVE_EVIDENCE_BALANCE")


    def test_preparation_needs_a_candidate_its_closing_history_test_passed(self):
        """20261120-06 (user 2026-11-21): report.history.require_unfalsified, read at the research commit, before the replay evidence."""
        self.explore()  # replay evidence that would back the run
        with patch.object(runs.admission, "unfalsified", UNFALSIFIED):
            self.assertEqual(self.refused("untested"), "LIVE_HISTORY_UNDECIDED", "the line has no history trial")
            falsified = refuse("CANDIDATE_FALSIFIED", "fails the closing rule", missing=("rsi-root",))
            with patch.object(history, "require_unfalsified", side_effect=falsified):
                self.assertEqual(self.refused("falsified"), "LIVE_CANDIDATE_FALSIFIED")
            with patch.object(history, "require_unfalsified", return_value={"line": "rsi-root", "judged_on": "holdout"}):
                self.assertTrue(self.prepare("passed")["evidence"])

    def test_a_start_needs_a_reconciled_paper_run_and_preparation_does_not(self):
        """20261120-06 (user 2026-11-21), moved to start by #3894 (owner 2026-11-29): an unreconciled candidate is
        prepared, so it can check the account, but its start is refused before any key or container."""
        asked = []

        def unreconciled(manifest):
            asked.append((manifest["source"]["source_sha256"], manifest["symbols"]))
            raise state.fail("LIVE_PAPER_UNRECONCILED", "no sealed, complete Paper run of this source")
        self.explore()  # replay evidence that backs the run
        self.assertTrue(self.prepare("no-paper")["evidence"])
        with patch.object(runs, "_credentials", side_effect=AssertionError("key read")), \
                patch.object(runs.host_runtime, "checked", side_effect=AssertionError("container")):
            for reconciled in (unreconciled, None):
                self.assertEqual(refused(launch, self.root, "no-paper", self.credentials, "run", scope=self.scope,
                                         reconciled=reconciled, error=LiveRefusal).code, "LIVE_PAPER_UNRECONCILED")
        self.assertEqual(asked, [(hashlib.sha256(self.candidate["source"]).hexdigest(), ["AAAUSDT"])])


@unittest.skipUnless(BINARY, SKIP)
class QuoteResearchEvidenceTests(unittest.TestCase):
    """A source researched with quotes (#3492, #7050): its research trial gives the windows it saw, and only bars replays
    back a run: one inside such a window, or the control's at the wallet of its passed sealed run."""

    def setUp(self):
        self.world = World("live-evidence-quotes")
        self.addCleanup(self.world.close)
        self.source = source("root")
        with patch.dict(ACCOUNT, execution="quotes"):
            review = self.world.prechecked(self.source)
            registered = self.world.register(self.world.body(["rsi@1"], {"rsi@1": review}, comparison=None),
                                             runner_argv=[*RUNNER_ARGV, "--execution", "quotes", "--initial-margin", "0.1",
                                                          "--maintenance-margin", "0.05"])
            self.research = self.world.research_trial(registered["registration_id"], self.source)  # January 2026

    def evidence(self, symbols=("AAAUSDT",), rescaled=()) -> list[dict]:
        with patch.object(runs.admission, "replay_code", return_value=CODE):
            return dossier.evidence(self.world.profile, db.head_commit(self.world.conn),
                                    hashlib.sha256(self.source).hexdigest(), list(symbols),
                                    admission.Probe(IDENTITY, CODE, []), "3", rescaled)

    def found(self, symbols=("AAAUSDT",)) -> list[int]:
        return [row["trial_id"] for row in self.evidence(symbols)]

    def explore(self, execution: str, days: int = 2) -> int:
        with patch.dict(ACCOUNT, execution=execution):
            trial_id = self.world.open_precheck(self.source, effective_config=config(symbols=["AAAUSDT"]),
                                                purpose="explore", days=days)
        capture(self.world.conn, trial_id, self.source, purpose="explore", fingerprint={"fills": {"sha256": "f" * 64}})
        self.assertEqual(self.world.conn.rows("SELECT execution FROM trial WHERE trial_id = %s", (trial_id,)),
                         [(execution,)])
        return trial_id

    def test_a_bars_explore_inside_the_quote_research_window_backs_a_run_and_one_outside_does_not(self):
        self.assertEqual(self.world.conn.rows("SELECT execution FROM trial WHERE trial_id = %s", (self.research,)),
                         [("quotes",)])
        self.explore("bars", days=40)  # past the research window's end
        self.assertEqual(self.found(), [])
        backing = self.explore("bars")
        self.assertEqual(self.found(), [backing])

    def test_no_quote_replay_backs_a_run(self):
        self.explore("quotes")
        self.assertEqual(self.found(), [], "an audited explore in quotes")
        capture(self.world.conn, self.research, self.source, purpose="research")
        self.world.seal_run(self.research)
        self.assertEqual(self.found(("AAAUSDT", "BBBUSDT")), [], "a passed sealed run in quotes")

    def test_the_controls_bars_replay_of_a_passed_quote_run_backs_a_run_and_the_quote_run_itself_does_not(self):
        """#7050 (owner, 2027-01-02): the environment research chose decides nothing; the replay at the wallet does."""
        from live import wallet_replay
        replayed = [{"trial_id": self.research, "starting_balance_usdt": "250"}]
        self.assertEqual(self.evidence(rescaled=replayed), [], "its quote run is not sealed yet")
        capture(self.world.conn, self.research, self.source, purpose="research")
        self.world.seal_run(self.research)
        with db.read_as_of(self.world.profile, db.head_commit(self.world.conn)) as reader:
            self.assertEqual(wallet_replay.base(reader, hashlib.sha256(self.source).hexdigest(), "3"), self.research)
        backed = [{"trial_id": self.research, "starting_balance_usdt": "250", "image_ref": IDENTITY["image_ref"]}]
        for symbols in (("AAAUSDT", "BBBUSDT"), ("AAAUSDT",)):  # the quote run's own contracts, and others
            self.assertEqual(self.evidence(symbols, replayed), backed, "the quote run's own balance is not among them")

    def test_the_replay_at_the_wallet_of_a_quote_run_streams_neither_quotes_nor_single_trades(self):
        """A source that subscribes to single trades is then refused (TRADES_NOT_SERVED), as in Live."""
        from live import wallet_replay
        from registration.runner import runner_inputs
        from replay import reproduce
        account = {**ACCOUNT, "execution": "quotes", "initial_margin_rate": "0.1", "maintenance_margin_rate": "0.05"}
        stored = {"trial": {"input_start": moment("2025-12-31"), "trade_start": moment("2026-01-01"),
                            "trade_end": moment("2026-02-01")},
                  "capture": {"start": {}, "input_coverage": {
                      "input_identity": {"selection": {"universe": True}}, "effective_config": config(account=account),
                      "export_receipts": {"AAAUSDT": {"pieces": [{"counts": {"bar": 1, "quote": 1, "trade": 1, "metrics": 1}}]}}}}}
        trial = stored["trial"]
        _, own, tracks = reproduce.stored_runner_argv(stored, trial["input_start"], trial["trade_start"], trial["trade_end"])
        self.assertEqual((runner_inputs(own)["tracks"], tracks), (("quote", "metrics"), ("quote", "trade", "metrics")))
        given = runner_inputs(wallet_replay.runner_argv(stored, ["CCCUSDT"], "250"))
        self.assertEqual((given["tracks"], given["selection"]), (("metrics",), {"symbols": ["CCCUSDT"]}))


@unittest.skipUnless(BINARY, SKIP)
class WalletReplayEvidenceTests(unittest.TestCase):
    """live.wallet_replay (user 2026-11-29, "Keep gates, add buttons"; #6508): the serving control replays the source's
    newest passed sealed run at Live's leverage on Live's contracts from the wallet, and preparation records its passed replay at
    that balance on the execution image; one naming any other trial records nothing."""

    def setUp(self):
        self.world = World("live-evidence-wallet")
        self.addCleanup(self.world.close)
        self.source = source("root")
        review = self.world.prechecked(self.source)
        registered = self.world.register(self.world.body(["rsi@1"], {"rsi@1": review}, comparison=None))
        self.sealed = self.world.research_trial(registered["registration_id"], self.source)
        capture(self.world.conn, self.sealed, self.source, purpose="research")
        self.world.seal_run(self.sealed)
        self.sha, self.symbols = hashlib.sha256(self.source).hexdigest(), ["AAAUSDT", "BBBUSDT"]  # the run's contracts

    def evidence(self, trial_id: int, leverage: str = "3", symbols: list[str] | None = None) -> list[dict]:
        rescaled = [{"trial_id": trial_id, "starting_balance_usdt": "250"}]
        with patch.object(runs.admission, "replay_code", return_value={**CODE, "audit_source_sha256": "4" * 64}):
            rows = dossier.evidence(self.world.profile, db.head_commit(self.world.conn), self.sha, symbols or self.symbols,
                                    admission.Probe({"image_ref": "live@sha256:" + "e" * 64}, CODE, []), leverage, rescaled)
        return [row for row in rows if row["starting_balance_usdt"] == "250"]

    def test_a_passed_replay_at_the_wallet_backs_the_run_at_that_balance_on_the_execution_image(self):
        from live import wallet_replay
        with db.read_as_of(self.world.profile, db.head_commit(self.world.conn)) as reader:
            self.assertEqual(wallet_replay.base(reader, self.sha, "3"), self.sealed)
            self.assertIsNone(wallet_replay.base(reader, self.sha, "5"), "another leverage")
            self.assertIsNone(wallet_replay.base(reader, "e" * 64, "3"), "a changed source, another candidate's window")
        # The sealed run itself ran other replay code, so only the re-scaled replay backs the run.
        self.assertEqual(self.evidence(self.sealed), [{"trial_id": self.sealed, "starting_balance_usdt": "250",
                                                      "image_ref": "live@sha256:" + "e" * 64}])
        self.assertEqual(self.evidence(self.sealed, symbols=["AAAUSDT"]), self.evidence(self.sealed),
                         "#6508: on other contracts than the sealed run's too, since the control replayed it on them")
        self.assertEqual(self.evidence(self.sealed, leverage="5"), [], "at another leverage")
        self.assertEqual(self.evidence(self.sealed + 1000), [], "a trial that is no passed sealed run of the source")

    def test_only_a_window_a_passed_sealed_run_traded_is_replayed(self):
        """#6508: an exploration's window is none."""
        from live import wallet_replay
        explored = self.world.open_precheck(self.source, {"symbols": self.symbols}, purpose="explore", days=2)
        capture(self.world.conn, explored, self.source, purpose="explore", fingerprint={"fills": {"sha256": "f" * 64}})
        with db.read_as_of(self.world.profile, db.head_commit(self.world.conn)) as reader:
            self.assertEqual(wallet_replay.base(reader, self.sha, "3"), self.sealed)
        self.assertEqual(self.evidence(explored, symbols=["AAAUSDT"]), [], "nor accepted from the control")

    def test_a_passed_run_on_other_contracts_backs_a_run_only_through_the_controls_replay(self):
        """#6508: exactly the run's contracts stay, on the image's own replay code too."""
        def found(symbols, rescaled=()):
            with patch.object(runs.admission, "replay_code", return_value=CODE):
                return dossier.evidence(self.world.profile, db.head_commit(self.world.conn), self.sha, symbols,
                                        admission.Probe({"image_ref": "live@sha256:" + "e" * 64}, CODE, []), "3", rescaled)
        self.assertEqual([row["trial_id"] for row in found(self.symbols)], [self.sealed])
        self.assertEqual(found(["AAAUSDT"]), [])
        replayed = [{"trial_id": self.sealed, "starting_balance_usdt": "250"}]
        self.assertEqual([row["starting_balance_usdt"] for row in found(["AAAUSDT"], replayed)], ["250"])

    def test_the_replay_at_the_wallet_changes_only_the_sealed_runs_contracts_and_starting_balance(self):
        from ledger import sealed_runs
        from live import wallet_replay
        from replay import reproduce
        with db.read_as_of(self.world.profile, db.head_commit(self.world.conn)) as reader:
            stored = sealed_runs.load_run(reader, self.sealed)
        trial = stored["trial"]
        _, own, _ = reproduce.stored_runner_argv(stored, trial["input_start"], trial["trade_start"], trial["trade_end"])
        argv = wallet_replay.runner_argv(stored, ["CCCUSDT"], "250")
        wanted = list(own)
        wanted[own.index("--starting-balance") + 1] = "250"
        at = own.index("--universe")
        wanted[at:at + 2] = ["--symbols", "CCCUSDT"]  # a pool's run, on one contract
        self.assertEqual(argv, wanted, "the window and leverage stay")


@unittest.skipUnless(BINARY, SKIP)
class CandidateReadTests(unittest.TestCase):
    """control.candidate: the page's candidate at the research head and its last research replay's contracts, the
    ones Paper offers (ledger.paper.last_research_symbols)."""

    def test_the_page_reads_the_candidate_at_the_head_with_its_last_research_contracts(self):
        world = World("live-candidate")
        self.addCleanup(world.close)
        data = source("root")
        config = SimpleNamespace(research_ledger=None, market_root=Path("/unused-market"))
        held = {"membership": {"AAAUSDT": [[0, 2**62]], "BBBUSDT": [[0, 2**62]]}}
        self.enterContext(patch("market.universe.selection", return_value=("c", held, ["AAAUSDT", "BBBUSDT"])))
        self.enterContext(patch.object(control.prices, "not_trading", return_value={}))
        registered = world.register(world.body(["rsi@1"], {"rsi@1": world.prechecked(data)}, comparison=None))
        trial_id = world.research_trial(registered["registration_id"], data)
        with patch.object(control, "_profile", return_value=world.profile):
            self.assertIsNone(control.candidate(config, "rsi@1")["last_symbols"], "a research trial that never ran")
            world.seal_run(trial_id)
            found = control.candidate(config, "rsi@1")
            caught = refused(control.candidate, config, "rsi@99", error=LiveRefusal)
            with patch("ledger.execution.recorded_inputs", return_value={"selection": {"symbols": ["AAAUSDT", "BBBUSDT"]}}):
                self.assertFalse(control.candidate(config, "rsi@1")["pool"], "a replay on named contracts")
        self.assertEqual(found, {"candidate": "rsi@1", "research_at": db.head_commit(world.conn),
                                 "source_sha256": hashlib.sha256(data).hexdigest(),
                                 "entry_class": "Fixture", "last_symbols": ["AAAUSDT", "BBBUSDT"], "last_leverage": "3", "pool": True, "outside": [],
                                 "not_trading": {}})
        self.assertEqual(caught.code, "LIVE_SOURCE_MISSING")


class EvidenceReadAheadTests(unittest.TestCase):
    """control.Evidence: replay evidence of what the page asked about, read in the background, display only."""

    KEY = ("a" * 32, "b" * 64, ("BTCUSDT",), "3")
    OTHER = ("a" * 32, "b" * 64, ("BTCUSDT", "ETHUSDT"), "3")

    def setUp(self):
        self.root = Path(self.enterContext(__import__("tempfile").TemporaryDirectory())) / "live-root"
        self.config = install(self, self.root).config

    def test_the_listing_names_no_candidate_or_contracts_and_offers_the_run_defaults(self):
        listing = control.listing(self.config)
        self.assertNotIn("sources", listing)
        self.assertEqual(listing["defaults"], {"environment": "live", "duration_seconds": None, "leverage": "3", "drawdown_brake": "0.15"})

    def test_the_listing_before_live_has_a_root_lists_each_environment_without_keys(self):
        config = __import__("dataclasses").replace(self.config, root=self.root.parent / "not-yet")
        self.assertEqual(control.listing(config)["credentials"], {"live": [], "demo": []})

    def test_the_listing_refuses_a_runs_directory_holding_anything_but_run_directories(self):
        runs_dir = self.root / "runs"
        runs_dir.mkdir(exist_ok=True)
        (runs_dir / "r1").symlink_to(self.root.parent)
        with self.assertRaises(LiveRefusal) as caught:
            control.listing(self.config)
        self.assertEqual(caught.exception.code, "LIVE_RECORD_UNAVAILABLE")

    def test_only_asked_keys_are_read_checking_then_the_answer_and_only_an_unknown_one_again(self):
        evidence = control.Evidence()
        with patch.object(control, "_profile"), patch.object(dossier, "replay_evidence") as read:
            evidence.check(self.config)
        read.assert_not_called()  # nothing asked, nothing read
        self.assertEqual(evidence.view(self.KEY), {"state": "checking", "replays": [], "tolerance": str(EVIDENCE_TOLERANCE)})
        with patch.object(control, "_profile"), \
                patch.object(dossier, "replay_evidence", side_effect=RuntimeError("image unreadable")) as read:
            evidence.check(self.config)
            evidence.check(self.config)  # an unknown answer waits before it is read again
        self.assertEqual(read.call_args_list, [unittest.mock.call(unittest.mock.ANY, "a" * 32, "b" * 64, ["BTCUSDT"],
                                                                  self.config.runtime, "3")])
        self.assertEqual(evidence.view(self.KEY)["state"], "unknown")
        self.assertEqual(evidence.view(self.OTHER)["state"], "checking", "other contracts are another key")
        found = [{"trial_id": 7, "starting_balance_usdt": "1000", "image_ref": "ignored"}]
        with patch.object(control, "_profile"), patch.object(control.Evidence, "RETRY_NS", 0), \
                patch.object(dossier, "replay_evidence", return_value=found) as read:
            evidence.check(self.config)
            evidence.check(self.config)  # found stays: the research commit and image are fixed
        # #5000: the never-answered key goes before the unknown one due again
        self.assertEqual([call.args[3] for call in read.call_args_list], [["BTCUSDT", "ETHUSDT"], ["BTCUSDT"]])
        self.assertEqual(evidence.view(self.KEY), {"state": "found", "tolerance": str(EVIDENCE_TOLERANCE),
                                                   "replays": [{"trial_id": 7, "starting_balance_usdt": "1000"}]})

    def test_the_page_asking_again_reads_an_unknown_answer_again(self):
        """#3937: request() started a read only for a key still checking, so an unknown answer stayed unknown."""
        evidence = control.Evidence()
        found = [{"trial_id": 7, "starting_balance_usdt": "1000"}]
        with patch.object(control, "_profile"), patch.object(control.Evidence, "RETRY_NS", 0), \
                patch.object(control.reconcile.threading, "Thread",
                             side_effect=lambda target, args, daemon: unittest.mock.Mock(start=lambda: target(*args))), \
                patch.object(dossier, "replay_evidence", side_effect=[RuntimeError("image unreadable"), found]):
            evidence.request(self.config, self.KEY)
            self.assertEqual(evidence.request(self.config, self.KEY)["state"], "unknown")
            evidence.request(self.config, self.KEY)
        self.assertEqual(evidence.view(self.KEY)["state"], "found")

    def test_the_most_recently_asked_keys_are_kept(self):
        evidence = control.Evidence()
        keys = [("a" * 32, "b" * 64, (f"K{index}USDT",), "3") for index in range(control.Evidence.LIMIT + 1)]
        for key in keys:
            evidence.view(key)
        with patch.object(control, "_profile"), patch.object(dossier, "replay_evidence", return_value=[]) as read:
            evidence.check(self.config)
        self.assertEqual(read.call_count, control.Evidence.LIMIT)
        self.assertNotIn(keys[0][2], [tuple(call.args[3]) for call in read.call_args_list])
