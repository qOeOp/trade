"""Reproducing a sealed run: the directory is handed over only when the semantic fingerprint its own
fingerprint stage sealed equals the one recorded at sealing; an absent fingerprint is never taken as
a match. Reading a run names a missing capture or fingerprint."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import unittest
from unittest.mock import patch

from engine import config as engine_config
from ledger import db, execution, lines, sealed_runs, strategies, trials
from engine.tracks import FLAGS
from market.tracks import TRACKS
from registration import reproduction
from shared.refusals import refuse
from shared.errors import Refusal
from registration import comparability, inputs as registration_inputs, register, runner as registration_runner
from registration import seams as registration_seams
from replay import entry, reproduce, room
from report import runs, status, testing
from runtime import container
from tests.ledger.dolt import BINARY, MARKET_DAY, RUNTIME, SKIP, context, sha
from tests.registration.world import LINE_WINDOW, RUNNER_ARGV, capture, config
from tests.replay.world import ReplayWorld, registered_grid
from tests.replay.test_precheck_cache import ARGV
from tests.helpers import refused
from tests.runtime.test_pairing import in_image


FINGERPRINT = {"fills": {"rows": 2, "sha256": "1" * 64}}
ALL_TABLES = {table: {"rows": 2, "sha256": str(index) * 64} for index, table in enumerate(
    ("fills", "positions", "exposures", "returns_series", "account", "orders", "order_events"))}
NEW_IMAGE = {**RUNTIME, "image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "9" * 64, "image_digest": "sha256:" + "9" * 64}


class StoredRunnerArgumentTests(unittest.TestCase):
    def test_each_track_comes_back_from_the_receipt_of_the_replay_that_streamed_it(self):
        window = (datetime(2026, 1, 1), datetime(2026, 1, 2), datetime(2026, 1, 3))
        quotes = ["--execution", "quotes", "--initial-margin", "0.05", "--maintenance-margin", "0.025"]
        for tracks, argv in (((), []), (("quote",), quotes), (("quote", "trade"), ["--trade-ticks", *quotes]),
                             *(((name,), [flag]) for name, flag in FLAGS.items())):
            with self.subTest(tracks=tracks):
                given = registration_runner.runner_inputs([*argv, *RUNNER_ARGV])
                identity = {"selection": given["selection"]}
                effective = config(symbols=["AAAUSDT"])
                effective["account"] = {**effective["account"], "execution": "quotes" if "quote" in tracks else "bars",
                                        "initial_margin_rate": "0.05", "maintenance_margin_rate": "0.025"}
                counts = {"last": 1, "quote": 0, **dict.fromkeys(given["tracks"], 1)}
                stored = {"capture": {"start": {"input_identity": identity}, "input_coverage": {
                    "input_identity": identity, "effective_config": effective,
                    "export_receipts": {"AAAUSDT": {"pieces": [{"counts": counts}]}}}}}
                _, again, recorded = reproduce.stored_runner_argv(stored, *window)
                self.assertEqual((given["tracks"], recorded), (tracks, tracks))
                self.assertEqual(lines.required_tables(recorded),  # quotes are inferred from the trades
                                 ("agg_trade",) if "quote" in tracks else tracks, "the months it requires")
                self.assertEqual(registration_runner.runner_inputs([*["--trade-ticks"] * ("trade" in tracks), *again])["tracks"],
                                 tracks)


@unittest.skipUnless(BINARY, SKIP)
class ReproduceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = world = ReplayWorld("reproduce")
        cls.addClassCleanup(world.close)
        grid, (fingerprinted, unprinted) = registered_grid(world, ["r1", "r2"])
        cls.forged_registration, cls.forged_refs = registered_grid(world, ["f1", "f2"])
        moved_registration, (moved, refused) = registered_grid(world, ["m1", "m2"])

        def run(ref: str, registration: int) -> int:
            return entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV,
                             registration=registration)["trial_id"]
        world.fingerprint = ALL_TABLES
        cls.moved = run(moved, moved_registration)
        cls.refused = run(refused, moved_registration)
        world.fingerprint = FINGERPRINT
        cls.fingerprinted = run(fingerprinted, grid)
        world.fingerprint = None
        cls.unprinted = run(unprinted, grid)

    def setUp(self):
        self.world = self.__class__.world

    def reproduce(self, trial_id: int, name: str):
        return reproduce.reproduce(trial_id, self.world.output(name), ledger=self.world.profile, market=self.world.market)

    def test_the_recorded_fingerprint_is_the_sealed_fingerprint_stage(self):
        stored = sealed_runs.load_run(self.world.conn, self.fingerprinted)
        self.assertEqual((stored["run"]["fingerprints"], stored["capture"]["stages"]["fingerprint"]["exit_code"],
                          stored["evidence"]["unavailable"]), (FINGERPRINT, 0, []))
        self.assertEqual(stored["capture"]["statuses"]["fingerprint/fingerprint.json"], "hashed",
                         "the run row keeps the fingerprint; the capture its hash")
        unprinted = sealed_runs.load_run(self.world.conn, self.unprinted)
        self.assertEqual((unprinted["capture"]["stages"]["fingerprint"]["exit_code"],
                          unprinted["evidence"]["fingerprints"]),
                         (3, "missing"))
        self.assertEqual((unprinted["run"]["status"], [item["code"] for item in unprinted["run"]["failure_reasons"]]),
                         ("invalid", ["FINGERPRINT_FAILED"]), "a run without a fingerprint is stored invalid")

    def forged(self, ref: str, captured_receipt: str | None = None) -> int:
        """A passed run row stored without any capture, or (`captured_receipt`) with a capture listing that hash
        for the coverage receipt the container read."""
        data = strategies.read_candidate(self.world.conn, ref)["source"]
        trial_id = trials.open_trial(self.world.conn, "research", sha(data), RUNTIME,
                                     self.world.receipt(self.forged_registration), LINE_WINDOW,
                                     context(data, self.world.workdir()),
                                     register.Binder(self.forged_registration, sha(data)))["trial_id"]
        if captured_receipt is not None:
            capture(self.world.conn, trial_id, data)
            self.world.service.sql(self.world.profile, "UPDATE trial_file SET sha256 = %s WHERE trial_id = %s AND "
                                   "path = 'input-coverage.json'", (captured_receipt, trial_id))
            self.world.service.sql(self.world.profile, "CALL DOLT_COMMIT('-a', '-m', 'tamper: captured receipt', "
                                                       "'--skip-verification')")
        return self.world.seal_run(trial_id)

    def test_reading_a_run_names_a_missing_capture_and_checks_the_coverage_identity(self):
        stored = sealed_runs.load_run(self.world.conn, self.forged(self.forged_refs[0]))
        self.assertEqual(stored["evidence"]["capture"], "missing")
        self.assertEqual([item.split(":")[0] for item in stored["evidence"]["unavailable"]], ["CAPTURE_MISSING"])
        self.assertEqual(refused(sealed_runs.load_run, self.world.conn,
                                 self.forged(self.forged_refs[1], "0" * 64)).code, "EXECUTION_IDENTITY")

    def test_a_matching_fingerprint_hands_over_the_reproduced_reports(self):
        self.world.fingerprint = FINGERPRINT
        done = self.reproduce(self.fingerprinted, "same")
        self.assertEqual((done["trial_id"], done["fingerprints_match"]), (self.fingerprinted, True))
        self.assertTrue((self.world.output("same") / "reports" / "fills.csv").is_file())
        capture = execution.read_capture(self.world.conn, done["reproduction_trial_id"])
        self.assertEqual((capture["status"], capture["purpose"]), ("captured", "explore"))
        self.assertEqual(self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM run")[0][0], 4,
                         "a reproduction stores no run")

    def test_a_run_whose_fingerprint_counts_no_fills_reproduces_at_the_whole_reservation(self):
        """#6179: a reproduction reserves for the fills its run sealed. If this fails, one whose run counted none is
        admitted as a small first replay, whatever it made."""
        load = sealed_runs.load_run

        def uncounted(conn, trial_id):
            stored = load(conn, trial_id)
            stored["run"]["fingerprints"] = {"positions": {"rows": 1, "sha256": "2" * 64}}
            return stored
        self.world.fingerprint = FINGERPRINT
        with (patch.object(sealed_runs, "load_run", uncounted),
              patch.object(entry, "admitted", wraps=entry.admitted) as admitted):
            refused(self.reproduce, self.fingerprinted, "uncounted")  # its fingerprint is not the changed one
        self.assertEqual(admitted.call_args.args[2], container.STAGE_MEMORY_BYTES)

    def test_a_different_or_absent_fingerprint_refuses_and_keeps_the_directory(self):
        cases = [(self.fingerprinted, {"fills": {"rows": 3}}, "changed"),
                 (self.fingerprinted, None, "stage-failed")]
        for trial_id, computed, name in cases:
            self.world.fingerprint = computed
            with self.subTest(name=name):
                caught = refused(self.reproduce, trial_id, name)
            self.assertEqual((caught.code, caught.write_status),
                             ("REPRODUCTION_MISMATCH", "written"), "the reproduction's own trial was committed")
            self.assertTrue((self.world.output(name) / "reports").is_dir())
        self.assertEqual(refused(self.reproduce, 9999, "unknown").code, "UNKNOWN_RUN")

    def test_a_run_without_a_recorded_fingerprint_is_refused_before_any_trial(self):
        """#4239: the reproduction's explore trial would expose the source and lock out retry_of."""
        count = lambda: self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM trial")[0][0]
        before = count()
        self.world.fingerprint = FINGERPRINT
        caught = refused(self.reproduce, self.unprinted, "never-recorded")
        self.assertEqual((caught.code, caught.write_status, count()), ("TRIAL_NOT_FINGERPRINTED", "not_written", before))
        self.assertFalse(self.world.output("never-recorded").exists())


@unittest.skipUnless(BINARY, SKIP)
class OnDemandKlineTests(unittest.TestCase):
    """#6591: 5m klines a market holds are in the identity of the registrations and replays whose sources declare them."""

    def test_a_control_meets_a_candidate_that_declares_other_klines_once_reproduced_with_them(self):
        world = ReplayWorld("reproduce_klines")
        self.addCleanup(world.close)
        world.fingerprint = FINGERPRINT
        exported = world.market.export_catalogs

        def with_klines(market_day, symbols, *args, **kwargs):
            made = exported(market_day, symbols, *args, **kwargs)
            for symbol in symbols:
                (made["root"] / symbol / f"{symbol}-PERP.BINANCE-5-MINUTE-LAST-EXTERNAL").mkdir()
                (made["root"] / symbol / f"{symbol}-PERP.BINANCE-5-MINUTE-LAST-EXTERNAL" / "a.parquet").write_bytes(b"5m")
            return made

        def run(published, control=None):
            body = world.body([published["candidate"]], {published["candidate"]: reviews[published["candidate"]]}, control,
                              ["G3"] if control else None)
            registered = world.register(body)
            done = entry.run(world.profile, world.market, None, published["candidate"], None, RUNNER_ARGV,
                             registration=registered["registration_id"])
            self.assertEqual(done["status"], "passed")
            return done["trial_id"], registered["execution"]["export_sha256"]
        root, five = world.publish("k1", parent=None), world.publish("k3")
        plain = world.publish("k4", parent=five["candidate"])
        reviews = {item["candidate"]: world.prechecked(item["source"]) for item in (root, five, plain)}
        control, before = run(root)
        declared = {five["source_sha256"]: {"1-MINUTE": 1, "5-MINUTE": 20}}
        with (patch.object(world.market, "export_catalogs", with_klines), patch.object(register, "require_line_records"),
              registration_seams.use(declared_warmup=lambda identity, source, entry_class: declared.get(sha(source), {}))):
            self.assertEqual(reproduce.reproduce(control, world.output("plain"), ledger=world.profile,
                                                 market=world.market)["trial_id"], control)
            refusal = refused(run, five, control)
            self.assertEqual((refusal.code, refusal.missing), ("COMPARABILITY_MISMATCH", ("export_sha256",)))
            self.assertIn(f"`replay reproduce --trial-id {control} --image {RUNTIME['image_ref']} --klines 5m --output ",
                          str(refusal), "the whole command")
            reproduce.reproduce(control, world.output("five"), ledger=world.profile, market=world.market, klines=["5m"])
            child, both = run(five, control)
            self.assertNotEqual(both, before)
            self.assertEqual(run(plain, child)[1], both, "a control's own klines count beside a grid that declares none")
        with db.connect(world.profile, "reader") as conn:
            self.assertEqual(testing.trial_counts(conn, world.line["line"])["research_trials"], 3, "whatever their input identity")
            self.assertEqual(lines.line_trials(conn, world.line["line_id"])["count"], 3, "what REVIEW_DUE counts")


@unittest.skipUnless(BINARY, SKIP)
class InvalidRunRetryTests(unittest.TestCase):
    """#4239: reproducing an invalid run leaves its registration's stated repair, retry_of, admitted."""

    def test_retry_of_is_admitted_after_reproducing_an_invalid_run(self):
        world = ReplayWorld("reproduce_invalid_retry")
        self.addCleanup(world.close)
        published = world.publish("v1", parent=None)
        body = world.body([published["candidate"]], {published["candidate"]: world.prechecked(published["source"])})
        registration = world.register(body)["registration_id"]
        world.fingerprint = None
        trial_id = entry.run(world.profile, world.market, MARKET_DAY, published["candidate"], None, RUNNER_ARGV,
                             registration=registration)["trial_id"]
        world.fingerprint = FINGERPRINT
        self.assertEqual(refused(reproduce.reproduce, trial_id, world.output("invalid"), ledger=world.profile,
                                 market=world.market).code, "TRIAL_NOT_FINGERPRINTED")
        self.assertIn("registration_id", world.register({**body, "retry_of": registration}))

@unittest.skipUnless(BINARY, SKIP)
class HistoryReproduceTests(unittest.TestCase):
    """#4241: a line's history run is a sealed run like the others (its own world: it begins the line's closing)."""

    def test_a_history_run_reproduces(self):
        world = ReplayWorld("reproduce_history")
        self.addCleanup(world.close)
        published = world.publish("h1", parent=None)
        with db.connect(world.profile, "reader") as conn:
            revision = strategies.candidate_by_sha(conn, published["source_sha256"])
        parsed = registration_runner.runner_inputs(list(RUNNER_ARGV))
        exported = registration_inputs.market_inputs(world.market, MARKET_DAY, parsed["window"], parsed["selection"],
                                                     None, True, world.profile, tracks=parsed["tracks"], klines=tuple)
        world.fingerprint = FINGERPRINT
        try:
            sealed = entry.seal(world.profile, revision, RUNTIME["image_ref"], exported, list(RUNNER_ARGV), None,
                                history=world.line["line_id"])
        finally:
            registration_inputs.cleanup(exported)
        self.assertEqual(sealed["status"], "passed")
        try:
            done = reproduce.reproduce(sealed["trial_id"], world.output("history"), ledger=world.profile,
                                       market=world.market)
        except Refusal as caught:
            self.fail(f"the history run is not reproduced: {caught}")
        self.assertEqual((done["trial_id"], done["fingerprints_match"]), (sealed["trial_id"], True))


@unittest.skipUnless(BINARY, SKIP)
class AnotherImageTests(unittest.TestCase):
    """A product update: a run replayed on a new main build keeps its result tables, and then holds that identity."""

    @classmethod
    def setUpClass(cls):
        cls.world = world = ReplayWorld("reproduce-image")
        cls.addClassCleanup(world.close)
        registration_id, refs = registered_grid(world, ["a1", "a2", "a3", "a4", "a5"])
        world.fingerprint = ALL_TABLES
        cls.moved, cls.other, cls.unbuilt, cls.third, cls.explored = (
            entry.run(world.profile, world.market, MARKET_DAY, ref, None, RUNNER_ARGV,
                      registration=registration_id)["trial_id"] for ref in refs)

    def setUp(self):
        self.world = self.__class__.world
        self.resolved = []

    def resolve(self, ref):
        self.resolved.append(ref)
        return dict(NEW_IMAGE if ref == NEW_IMAGE["image_ref"] else RUNTIME)

    def replay(self, trial_id, name, image=NEW_IMAGE["image_ref"], main_build=lambda identity, inspection: "r"):
        with registration_seams.use(resolve_runtime=self.resolve, require_main_build=main_build):
            return reproduce.reproduce(trial_id, self.world.output(name), ledger=self.world.profile,
                                       market=self.world.market, image=image)

    def test_the_result_tables_decide_and_the_run_then_holds_the_new_identity(self):
        self.world.fingerprint = {**ALL_TABLES, "orders": {"rows": 2, "sha256": "a" * 64},
                                  "account": {"rows": 9, "sha256": "b" * 64},
                                  "fill_volumes": {"rows": 2, "sha256": "c" * 64}}
        done = self.replay(self.moved, "moved")
        self.assertEqual((done["image_ref"], done["tables_differing"]), (NEW_IMAGE["image_ref"], ["account", "orders"]))
        capture = execution.read_capture(self.world.conn, done["reproduction_trial_id"])
        self.assertEqual(capture["table_hashes"]["fills"], ALL_TABLES["fills"])
        record = register.control_trial(self.world.conn, self.moved)
        self.assertEqual([row["image_digest"] for row in record["reproductions"]], [NEW_IMAGE["image_digest"]])
        plan = {**comparability.comparable_identity(record), "image_digest": NEW_IMAGE["image_digest"]}
        comparability.check_comparable(record, plan)
        self.assertEqual(refused(comparability.check_comparable, {**record, "reproductions": []},
                                 plan).code, "COMPARABILITY_MISMATCH")
        runs.verify_reproduction(self.world.conn, Path(done["directory"]), sealed_runs.load_run(self.world.conn, self.moved),
                                 done["reproduction_trial_id"])
        self.assertIn(done["reproduction_trial_id"],
                      status.research_status(self.world.profile)["excluded_trials"]["reproductions"],
                      "moving a run to a new image is no new test")
        self.resolved.clear()
        self.replay(self.moved, "moved-again", image=None)
        self.assertEqual(self.resolved, [NEW_IMAGE["image_ref"]], "later replays use the newest image the run reached")

    def test_in_the_image_a_run_reproduces_by_default_on_its_own_image_and_an_unpaired_image_refuses(self):
        """In the service image the default is the run's own image, never the newer one an earlier release reached it
        on, and an image whose build paired no runtime runs nothing, even on the run's own image."""
        self.world.fingerprint = ALL_TABLES  # a grid holds five candidates: the one whose missing table refused
        self.replay(self.third, "home-moved")
        self.resolved.clear()
        with in_image(NEW_IMAGE["image_ref"]):
            self.replay(self.third, "home-in-image", image=None)
        self.assertEqual(self.resolved, [RUNTIME["image_ref"]], "the run's own image, not the one it reached")
        self.resolved.clear()
        with in_image(None):
            self.assertEqual(refused(self.replay, self.third, "home-unpaired", image=None).code, "RUNTIME_UNPAIRED")
        self.assertEqual(self.resolved, [], "refused before any runtime is resolved")

    def test_a_changed_result_table_refuses_and_adds_no_identity(self):
        for table in ("fills", "positions", "exposures", "returns_series"):
            self.world.fingerprint = {**ALL_TABLES, table: {"rows": 2, "sha256": "d" * 64}}
            with self.subTest(table=table):
                caught = refused(self.replay, self.other, f"changed-{table}")
            self.assertEqual((caught.code, caught.write_status), ("REPRODUCTION_MISMATCH", "written"))
            self.assertIn(table, caught.message)
        self.assertEqual(reproduction.reproductions(self.world.conn, self.other), [])

    def test_a_missing_result_table_is_no_match(self):
        self.world.fingerprint = {table: entry for table, entry in ALL_TABLES.items() if table != "exposures"}
        self.assertEqual(refused(self.replay, self.third, "missing-table").code, "REPRODUCTION_MISMATCH")

    def test_another_image_must_be_a_main_build(self):
        def not_main(identity, inspection):
            raise refuse("RUNTIME_NOT_MAIN", "not on main")
        before = self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM trial")[0][0]
        self.assertEqual(refused(self.replay, self.unbuilt, "unbuilt", main_build=not_main).code, "RUNTIME_NOT_MAIN")
        self.assertEqual(self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM trial")[0][0], before,
                         "nothing is written before the check")

    def test_a_precheck_reproduces_only_on_its_own_image(self):
        """U8 ("全按建议", 2026-11-11): the image, the configuration and the result each have their own code."""
        checked = entry.precheck(self.world.profile, self.world.market, MARKET_DAY, "rsi@1", RUNTIME["image_ref"],
                                 list(ARGV), self.world.output("precheck-own-image"))["trial_id"]
        before = self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM trial")[0][0]
        caught = refused(self.replay, checked, "precheck-other-image")
        self.assertEqual((caught.code, caught.write_status),
                         ("REPRODUCTION_IMAGE_DIFFERS", "not_written"))
        self.assertEqual(self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM trial")[0][0], before)

    def test_on_another_image_the_whole_configuration_must_be_equal(self):
        """B3 / C10 ("全部授权", 2026-11-10): a key only the new image's configuration holds is a difference."""
        real = registration_seams.current.inspect_runtime

        def extra(identity, runner_argv, inputs, *_):
            found = real(identity, runner_argv, inputs)
            return {**found, "effective_config": {**found["effective_config"], "new_setting": "on"}}
        before = self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM trial")[0][0]
        with registration_seams.use(inspect_runtime=extra):
            caught = refused(self.replay, self.unbuilt, "extra-setting")
        self.assertEqual(caught.code, "REPRODUCTION_CONFIG_DIFFERS")
        self.assertIn("effective configuration", caught.message)
        self.assertEqual(self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM trial")[0][0], before)

    def test_an_explore_without_table_hashes_never_matches_on_another_image(self):
        self.world.fingerprint = ALL_TABLES
        done = self.replay(self.explored, "explored")
        conn = self.world.conn
        self.assertTrue(reproduction.matches(conn, done["reproduction_trial_id"], self.explored))
        real = execution.read_capture
        with patch.object(execution, "read_capture", lambda c, t, *a: {**real(c, t, *a), "table_hashes": None}):
            self.assertFalse(reproduction.matches(conn, done["reproduction_trial_id"], self.explored))


@unittest.skipUnless(BINARY, SKIP)
class ExecutionEnvironmentReproduceTests(unittest.TestCase):
    """Disposable ledger and runtime stand-in; the actual parser resolves the environment."""

    def setUp(self):
        self.world = ReplayWorld("reproduce-environment")
        self.addCleanup(self.world.close)
        probe = registration_seams.use(inspect_runtime=self.inspect)
        probe.__enter__()
        self.addCleanup(probe.__exit__, None, None, None)

    @staticmethod
    def inspect(identity, runner_argv, inputs, *_):
        config = engine_config.parse_configuration([
            "--describe", "--market-root", str(inputs["root"]), "--market-day", MARKET_DAY,
            "--symbols", *inputs["symbols"], *(a for a in runner_argv if a not in registration_runner.ENTRY_FLAGS)])
        effective = engine_config.effective_configuration(config)
        return {"runtime_contract": identity["runtime_contract"], "effective_config": effective.values,
                "effective_config_sha256": effective.digest}

    def checked(self, name, initial=None, maintenance=None, balance=None, argv=()):
        argv = [*argv, *ARGV]
        if balance is not None:
            argv += ["--starting-balance", balance]
        if initial is not None:
            argv += ["--execution", "quotes", "--initial-margin", initial, "--maintenance-margin", maintenance]
        return entry.precheck(self.world.profile, self.world.market, MARKET_DAY, "rsi@1", RUNTIME["image_ref"],
                              argv, self.world.output(name))["trial_id"]

    def reproduce(self, trial_id, name):
        return reproduce.reproduce(trial_id, self.world.output(name), ledger=self.world.profile,
                                   market=self.world.market)

    def test_single_execution_and_on_demand_reproduction_restore_the_sealed_environment(self):
        for name, initial, maintenance, balance in (("bars", None, None, None), ("quotes", "0.05", "0.025", None),
                                                    ("other-rates", "0.02", "0.01", None),
                                                    ("small-balance", None, None, "100")):
            with self.subTest(environment=name):
                first = len(self.world.commands)
                trial_id = self.checked(name, initial, maintenance, balance=balance)
                original = execution.read_capture(self.world.conn, trial_id)
                self.assertEqual([row["module"] for row in self.world.commands[first:]],
                                 ["runner", "audit", "fingerprint"], "sealing runs the engine only once")
                with patch.object(entry, "admitted", wraps=entry.admitted) as admitted, self.world.probed() as probed:
                    done = self.reproduce(trial_id, name + "-rebuilt")
                rebuilt = execution.read_capture(self.world.conn, done["reproduction_trial_id"])
                expected = original["input_coverage"]["effective_config"]
                found = rebuilt["input_coverage"]["effective_config"]
                self.assertEqual(trials.config_key(found), trials.config_key(expected))
                self.assertEqual((found["account"]["execution"], found["account"]["initial_margin_rate"],
                                  found["account"]["maintenance_margin_rate"]),
                                 ("quotes" if initial else "bars", initial or "1", maintenance or "1"))
                self.assertEqual(found["account"]["starting_balance_usdt"], balance or "100000")
                self.assertTrue(done["fingerprints_match"])
                self.assertEqual(execution.read_capture(self.world.conn, trial_id), original)
                self.assertEqual(self.world.conn.rows("SELECT COUNT(*) FROM run"), [(0,)])
                self.assertEqual([row["module"] for row in self.world.commands[first:]],
                                 ["runner", "audit", "fingerprint"] * 2)
                # #6179: a bars replay reserves by its size, the reproduction for the fills its run sealed (fewer
                # than a first replay is reserved for); a quote replay, which nothing measured, the whole limit
                (first_run,), (again,) = ({row["held"].size for row in rows} for rows in (
                    self.world.commands[first:first + 3], self.world.commands[first + 3:]))
                if initial:
                    self.assertEqual((first_run, again), (container.STAGE_MEMORY_BYTES,) * 2)
                else:
                    self.assertLess(again, first_run)
                    self.assertLess(first_run, container.STAGE_MEMORY_BYTES)
                self.assertEqual(admitted.call_args.args[2], again,
                                 "what it holds among the host's replays")
                self.assertEqual(probed, [admitted.call_args.args[2]], "#6254: its identity probe ran holding it")
                self.assertEqual(self.world.said, [(room.label(self.world.profile), probed[0])], "#6265: and says it")

    def test_changed_environment_or_either_margin_rate_refuses_before_starting_a_trial(self):
        trial_id = self.checked("quotes", "0.05", "0.025")
        for field, value in (("execution", "bars"), ("initial_margin_rate", "0.10"),
                             ("maintenance_margin_rate", "0.04")):
            def changed_probe(identity, argv, inputs, *_):
                result = self.inspect(identity, argv, inputs)
                result["effective_config"]["account"][field] = value
                result["effective_config_sha256"] = engine_config.config_sha256(result["effective_config"])
                return result
            before, commands = self.world.seq(), len(self.world.commands)
            with self.subTest(field=field), registration_seams.use(inspect_runtime=changed_probe):
                caught = refused(self.reproduce, trial_id, "changed-" + field)
                self.assertEqual((caught.code, caught.write_status),
                                 ("REPRODUCTION_CONFIG_DIFFERS", "not_written"))
                self.assertEqual(self.world.seq(), before)
                self.assertEqual(len(self.world.commands), commands)

    def test_a_reproduction_exports_the_tracks_the_original_receipt_counts_and_passes_their_arguments_on(self):
        quotes = ["--execution", "quotes", "--initial-margin", "0.05", "--maintenance-margin", "0.025"]
        with patch.object(self.world.market, "export_catalogs", wraps=self.world.market.export_catalogs) as exported:
            for tracks, argv in (((), []), (tuple(TRACKS), ["--trade-ticks", *quotes, *FLAGS.values()])):
                with self.subTest(tracks=tracks):
                    name = f"tracks-{len(tracks)}"
                    trial_id = self.checked(name, argv=argv)
                    first = len(self.world.commands)
                    rebuilt = self.reproduce(trial_id, name + "-rebuilt")
                    self.assertEqual([call.kwargs["tracks"] for call in exported.call_args_list[-2:]], [tracks] * 2)
                    runner = next(row for row in self.world.commands[first:] if row["module"] == "runner")
                    self.assertEqual([flag for flag in FLAGS.values() if flag in runner["argv"]],
                                     list(FLAGS.values()) if tracks else [])
                    self.assertTrue(rebuilt["fingerprints_match"])

    def test_changed_input_with_the_same_result_is_a_reproduction_on_those_inputs(self):
        trial_id = self.checked("quotes", "0.05", "0.025")
        export = self.world.market.export_catalogs

        def changed_export(*args, **kwargs):
            result = export(*args, **kwargs)
            (result["root"] / "AAAUSDT" / "bars.parquet").write_bytes(b"changed input")
            return result

        conn = self.world.conn
        recorded = execution.read_capture(conn, trial_id)["start"]["input_identity"]
        self.assertEqual(reproduction.reproductions(conn, trial_id), [])
        with patch.object(self.world.market, "export_catalogs", side_effect=changed_export):
            rebuilt = self.reproduce(trial_id, "changed-input")
        self.assertTrue(rebuilt["fingerprints_match"])
        changed = execution.read_capture(conn, rebuilt["reproduction_trial_id"])["start"]["input_identity"]
        self.assertNotEqual(changed["export_content_sha256"], recorded["export_content_sha256"])
        self.assertEqual([row["export_sha256"] for row in reproduction.reproductions(conn, trial_id)],
                         [changed["export_content_sha256"]])
        self.world.fingerprint = {"fills": {"rows": 3}}
        caught = refused(self.reproduce, trial_id, "changed-reports")
        self.assertEqual((caught.code, caught.write_status),
                         ("REPRODUCTION_MISMATCH", "written"))
        self.assertNotIn("input changed", caught.message, "#6404: on the run's own input the difference is not its")
        self.assertIn("instances act on state they share", caught.message, "#6719")
        self.assertTrue((self.world.output("changed-reports") / "reports").is_dir())
        with patch.object(self.world.market, "export_catalogs", side_effect=changed_export):
            caught = refused(self.reproduce, trial_id, "changed-both")
            self.world.fingerprint = None
            failed = refused(self.reproduce, trial_id, "changed-failed").message
        self.assertIn("input changed", failed)
        self.assertNotIn("not the engine", failed, "nothing was compared, so the input explains nothing")
        self.assertNotIn("instances act on state", failed)
        self.assertEqual((caught.code, caught.write_status), ("REPRODUCTION_MISMATCH", "written"))
        for said in ("tables: fills", "input changed", "not the engine", changed["export_content_sha256"], recorded["export_content_sha256"]):
            self.assertIn(said, caught.message, "#6404")
        self.assertEqual([row["export_sha256"] for row in reproduction.reproductions(conn, trial_id)],
                         [changed["export_content_sha256"]], "a different result adds no inputs")
