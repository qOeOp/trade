"""Registration on a throwaway ledger: the lock and its refusals, binding a research trial to one grid
point in the trial's own transaction, and the line-record gates before the next registration."""

from __future__ import annotations

import contextlib
from datetime import date, timedelta
from pathlib import Path
import re
import threading
import unittest
from unittest.mock import patch

from ledger import db, evidence, judgments, lines, strategies, trials
from shared.errors import Refusal
from registration import duties, exposure, precheck, register, seams
from runtime import container
from tests.ledger.dolt import (BINARY, IDENTITY, MARKET_DAY, RUNTIME, SKIP, close_line, coverage, market,
                               prechecked, pinned, sha, source)
from tests.registration.world import (ACCOUNT, DAY, DESIGN, JAN, LINE_WINDOW, RUNNER_ARGV, RUNNER_WINDOW, SYMBOLS, World,
                                      capture,
                                       config, stored_body)
from tests.helpers import refused
from tests.runtime.test_pairing import in_image

OTHER_DIGEST = "sha256:" + "c" * 64
OTHER_RUNTIME = {**RUNTIME, "image_ref": "ghcr.io/qoeop/trade-runtime@" + OTHER_DIGEST, "image_digest": OTHER_DIGEST}


def runner_argv(trade_start: str = "2026-01-01", end: str = "2026-02-01") -> list[str]:
    return ["--start", "2025-12-31T00:00:00Z", "--trade-start", f"{trade_start}T00:00:00Z", "--end", f"{end}T00:00:00Z",
            "--universe", "pool"]


@unittest.skipUnless(BINARY, SKIP)
class RegisterTests(unittest.TestCase):
    """Registrations of roots and of children of rsi@1, whose one research run is invalid (so a child
    may register without a control); no other research trial completes here."""

    @classmethod
    def setUpClass(cls):
        cls.world = world = World("register")
        cls.addClassCleanup(world.close)
        cls.root_review = world.prechecked(source("root"))
        cls.child = world.publish("child")
        cls.child_review = world.prechecked(cls.child["source"])
        cls.registered = world.register(world.body(["rsi@1"], {"rsi@1": cls.root_review}, comparison=None))
        cls.root = cls.registered["registration_id"]
        world.seal_run(world.research_trial(cls.root, source("root")), "invalid")
        world.judge("interpretation", subjects=[{"role": "about", "registration_id": cls.root}])

    def setUp(self):
        self.world = self.__class__.world

    def derived(self, **overrides) -> dict:
        body = self.world.body([self.child["candidate"]], {self.child["candidate"]: self.child_review},
                               duties=["G3"], control_trial_id=overrides.pop("control_trial_id", None))
        body.update(overrides)
        return body

    @staticmethod
    def body_first():
        """A refusal of the body alone comes before the market export and the image probe (0.5.0 release run: they
        took over 30 s first)."""
        return patch("registration.register.registration_inputs.market_inputs",
                     side_effect=AssertionError("exported before the body was checked"))

    def code(self, body, **kwargs) -> str:
        seq = self.world.seq()
        exc = refused(self.world.register, body, **kwargs)
        self.assertEqual(self.world.seq(), seq, "a refused registration writes nothing")
        self.assertEqual(exc.write_status, "not_written")
        return exc.code

    def test_a_registration_locks_the_body_and_the_probed_execution_once(self):
        registered = self.registered
        plan = self.world.plan(self.root)
        execution = plan["execution"]
        self.assertEqual(execution, registered["execution"])
        self.assertEqual((execution["image_digest"], execution["market_day"], execution["universe_rule"],
                          execution["lifecycle_bundle"], execution["comparable_config_sha256"]),
                         (RUNTIME["image_digest"], MARKET_DAY, "usdt-perp-listed30d-v1", None,
                          trials.comparable_config_sha256(config())))
        self.assertEqual((plan["line_id"], registered["line"]), (self.world.line["line_id"], self.world.line["line"]))
        self.assertEqual(plan["grid"], [{"candidate": "rsi@1", "source_sha256": sha(source("root")),
                                         "source_review_id": self.root_review}])
        self.assertEqual((plan["parent"], plan["change"], plan["comparison"], plan["control_trial_id"]),
                         (None, None, None, None), "a root has no parent, change, control or comparison design")
        body = self.world.body(["rsi@1"], {"rsi@1": self.root_review}, comparison=None)
        self.assertEqual(plan["body"], stored_body(body, []))
        again = self.world.register(body)
        self.assertEqual((again["registration_id"], again["replayed"], again["ledger_commit"]),
                         (self.root, True, registered["ledger_commit"]))

    def test_a_registration_names_the_closing_segments_its_declared_warmup_leaves_short_and_refuses_nothing(self):
        """#5437: from dates alone, before any run, the segments of the line's closing history test a grid
        candidate's declared WARMUP cannot trade (trade_from None) or trades under 90 days of, on the market's first
        day (2025-11-01 here) and the runner window's one-day warm-up; a warning only, the registration stands."""
        body = self.world.body(["rsi@1"], {"rsi@1": self.root_review}, comparison=None)

        def warned(declared) -> list:
            self.world.warmup = declared
            try:
                registered = self.world.register(body)
            finally:
                self.world.warmup = {}
            self.assertEqual((registered["registration_id"], registered["replayed"]), (self.root, True))
            return registered["closing_warmup"]

        self.assertEqual(warned({}), [], "no declared history: nothing is cut, and the calendar alone names nothing")
        self.assertEqual(warned({"1-MINUTE": 60, "1-HOUR": 24}), [], "held within the run's own day of warm-up")
        self.assertEqual(warned({"1-DAY": 10}), [{"candidate": "rsi@1", "segments": [
            {"kind": "veto", "label": "2025-01", "start": "2025-11-01", "end": "2026-01-01",
             "trade_from": "2025-11-11T00:00:00", "days": 51}]}], "longer klines from the contract's start")
        self.assertEqual([(item["label"], item["trade_from"], item["days"]) for item in warned(
            {"1-MINUTE": 2880})[0]["segments"]], [("2025-01", "2025-11-03T00:00:00", 59),
            ("development", "2026-01-02T00:00:00", 30), ("holdout", "2026-02-02T00:00:00", 58)],
            "the minutes from each window's input, one day before its trading")
        self.assertEqual([(item["label"], item["trade_from"], item["days"]) for item in warned(
            {"1-DAY": 90, "FUNDING": 3})[0]["segments"]],
            [("2025-01", None, 0), ("development", "2026-01-30T00:00:00", 2)], "untradable, or two days left")
        self.assertEqual(lines.warmup_reach(date(2024, 1, 1), date(2025, 1, 1), date(2022, 1, 1), date(2025, 1, 1),
                                            date(2023, 6, 1), timedelta(days=1), {}), [],
                         "a veto year before the inputs' coverage has no window to replay, so it is not named")
        self.assertEqual(warned(Refusal("RUNTIME_PROBE_INVALID", "no WARMUP")),
                         [{"candidate": "rsi@1", "unread": "RUNTIME_PROBE_INVALID"}], "an unread WARMUP refuses nothing")

    def test_a_registration_whose_replay_the_runner_would_refuse_is_not_locked(self):
        """#6632: the runner's own plan of the export, asked inside the probe's room, refuses before the write. A stored
        registration is replayed without it, whatever the market holds now."""
        asked = []

        @contextlib.contextmanager
        def room(need):
            asked.append("room")
            try:
                yield "0" * 16, need
            finally:
                asked.append("released")

        def planned(identity, argv, inputs, sources, held):
            self.assertTrue(Path(inputs["root"]).is_dir(), "the export is still there")
            asked.append((argv, sources, held[0]))
            return [("METRICS_MISSING", "METRICS_MISSING: AAAUSDT 2026-01")]

        def rows():
            return self.world.conn.rows("SELECT COUNT(*) FROM research_registration")

        body, before, head = self.derived(rationale={"external": "", "local": "the runner refuses its replay", "conjecture": ""}), rows(), db.head_commit(self.world.conn)
        [candidate] = body["grid"]
        with seams.use(planned=planned):
            caught = refused(self.world.register, body, room=room)
            self.assertEqual((caught.code, caught.missing, caught.write_status), ("RUNNER_REFUSED", ("METRICS_MISSING",), "not_written"))
            self.assertIn(f"{candidate}: METRICS_MISSING: AAAUSDT 2026-01", caught.message)
            self.assertEqual((rows(), db.head_commit(self.world.conn)), (before, head))
            row = strategies.read_candidate(self.world.conn, candidate)
            self.assertEqual(asked, ["room", (list(RUNNER_ARGV), [(row["source"], row["entry_class"])], "0" * 16),
                                     "released"])
            again = self.world.register(self.world.body(["rsi@1"], {"rsi@1": self.root_review}, comparison=None), room=room)
            self.assertEqual((again["registration_id"], again["replayed"], asked[3:]), (self.root, True, ["room", "released"]))
            # the same body over a changed export is a new registration (#6447), so it is asked for
            export = self.world.market.export_catalogs

            def changed(*args, **kwargs):
                found = export(*args, **kwargs)
                (found["root"] / "AAAUSDT/bars.parquet").write_bytes(b"another month imported")
                return found
            with patch.object(self.world.market, "export_catalogs", changed):
                self.assertEqual(self.code(self.world.body(["rsi@1"], {"rsi@1": self.root_review}, comparison=None), room=room),
                                 "RUNNER_REFUSED")

    def test_without_a_runtime_a_registration_takes_the_image_its_cited_prechecks_ran_on(self):
        asked = []
        body = self.derived(rationale={"external": "", "local": "registered without a runtime", "conjecture": ""})
        @contextlib.contextmanager
        def room(need):
            held.append(need)
            yield "0" * 16, need
            held.append("released")
        held, probe, said = [], seams.current.inspect_runtime, []
        with seams.use(resolve_runtime=lambda ref: asked.append(ref) or dict(IDENTITY),
                       inspect_runtime=lambda *args: held.append("probe") or said.append(args[4]) or probe(*args)):
            registered = self.world.register(body, room=room)
            self.assertFalse(registered["replayed"], "a new registration, validated on the image it resolved")
            # #6254: its identity probe reads the export inside the room the command gives, of the probe's own limit
            self.assertEqual(held, [seams.probe_memory(RUNNER_ARGV, {"symbols": SYMBOLS}), "probe", "released"])
            self.assertLess(held[0], container.STAGE_MEMORY_BYTES)
            self.assertEqual(said, [("0" * 16, held[0])], "#6265: its container says the room it runs in")
            register.register(self.world.profile, body, "ghcr.io/qoeop/trade-runtime:given", self.world.market,
                              RUNNER_ARGV)
            self.assertEqual(said[1:], [None], "a registration given no room probes with no label")
        self.assertEqual(asked, [RUNTIME["image_ref"], "ghcr.io/qoeop/trade-runtime:given"], "a given runtime wins")
        self.assertEqual(self.world.plan(registered["registration_id"])["execution"]["image_ref"], RUNTIME["image_ref"])
        export = self.world.market.export_catalogs

        def changed(*args, **kwargs):
            found = export(*args, **kwargs)
            (found["root"] / "AAAUSDT/bars.parquet").write_bytes(b"a new exporter's bytes")
            return found
        with in_image():  # it pairs another runtime than the one the registration, not run yet, is on
            self.assertTrue(self.world.register(body)["replayed"], "the same registration again pins nothing new")
            with patch.object(self.world.market, "export_catalogs", changed), \
                    seams.use(planned=lambda *args: [("METRICS_MISSING", "METRICS_MISSING: x")]):
                self.assertEqual(self.code(body), "RUNTIME_NOT_PAIRED", "#6447: a changed export registers anew")
        other = self.world.publish("other-image")
        trial_id = self.world.open_precheck(other["source"], runtime=OTHER_RUNTIME)
        capture(self.world.conn, trial_id, other["source"])
        elsewhere = precheck.record_review(self.world.profile, self.world.review_body(trial_id), "reviewer-b")
        self.assertEqual(precheck.reviewed_image(self.world.conn, [self.root_review]), RUNTIME["image_ref"])
        self.assertIsNone(precheck.reviewed_image(self.world.conn, [self.root_review, elsewhere["review_id"]]),
                          "prechecks on two images name no default: the main tag, which the checks then judge")
        self.assertIsNone(precheck.reviewed_image(self.world.conn, []))

    def test_the_change_is_the_published_difference_and_the_body_does_not_write_it(self):
        """A body states no parent or change; the registration reads the grid candidates' difference byte for
        byte (none for a root), so a retyped copy that differs, say by a trailing newline, cannot arise."""
        noted = self.world.publish("noted", difference="cap volume at 5%\n")
        body = self.world.body([noted["candidate"]], {noted["candidate"]: self.world.prechecked(noted["source"])},
                               duties=["G3"])
        self.assertEqual(self.code({**body, "change": "cap volume at 5%\n"}), "REGISTRATION_INVALID",
                         "a body that writes change is refused, even with the same text")
        self.assertEqual(self.code({**body, "parent": "rsi@1"}), "REGISTRATION_INVALID")
        plan = self.world.plan(self.world.register(body)["registration_id"])
        self.assertEqual((plan["parent"], plan["change"]), ("rsi@1", "cap volume at 5%\n"))
        self.assertNotIn("change", plan["body"])

    def test_a_derived_registration_writes_its_source_originals_in_the_same_commit(self):
        original = self.world.tmp / "paper.txt"
        original.write_text("capacity limits momentum profits")
        body = self.derived(rationale={"external": "capacity binds (paper.txt)", "local": "parent fills late",
                                       "conjecture": ""})
        registered = self.world.register(body, source_files=[original])
        sources = self.world.plan(registered["registration_id"])["body"]["sources"]
        self.assertEqual(len(sources), 1)
        commits = {commit for (commit,) in self.world.service.sql(
            self.world.profile, "SELECT to_commit FROM dolt_diff_evidence_bundle WHERE to_bundle = %s UNION ALL "
            "SELECT to_commit FROM dolt_diff_research_registration WHERE to_registration_id = %s",
            (sources[0], registered["registration_id"]))}
        self.assertEqual(commits, {registered["ledger_commit"]})
        note = self.world.tmp / "note.txt"
        note.write_text("the cited text")
        [(name, _)] = register._source_bundles([note])
        with patch.object(evidence, "RESERVED", re.compile("(?!)")):  # one an earlier `evidence add` still took
            evidence.add_bundle(self.world.conn, name, [original])
        self.assertEqual(self.code(self.derived(), source_files=[note]), "BUNDLE_EXISTS", "never cited with another text under it")
        with self.body_first():
            self.assertEqual(self.code(self.derived(
                rationale={"external": "capacity binds", "local": "parent fills late", "conjecture": ""})),
                "SOURCES_REQUIRED")
            self.assertEqual(self.code(self.derived(sources=["source-missing"])), "SOURCES_REQUIRED")
            self.assertEqual(self.code(self.derived(), source_files=[self.world.tmp / "absent"]), "SOURCES_REQUIRED")
            transcript = self.world.tmp / "talk.json"
            transcript.write_text('{"segments": [{"start": 0, "end": 1, "text": "buy"}]}')
            self.assertEqual(self.code(self.derived(), source_files=[transcript]), "MEDIA_NOT_KEPT")

    def test_shapes_window_duties_and_predictions_are_checked_before_writing(self):
        body = self.derived()
        del body["rationale"]
        self.assertEqual(self.code(body), "REGISTRATION_INVALID")
        self.assertEqual(self.code(self.derived(control_trial_id=1, comparison=None)), "REGISTRATION_INVALID",
                         "a control needs the comparison design")
        self.assertEqual(self.code(self.derived(comparison={"method": "paired-circular-log-mean-v1"})),
                         "REGISTRATION_INVALID")
        corners = {"base": "rsi@1", "a": "rsi@1", "b": "rsi@1"}
        self.assertEqual(self.code(self.derived(prediction={**self.derived()["prediction"], "interaction": corners})),
                         "REGISTRATION_INVALID", "a prediction declares no two-by-two")
        with self.body_first():
            self.assertEqual(self.code(self.derived(), runner_argv=runner_argv(trade_start="2026-01-02")),
                             "WINDOW_MISMATCH", "the window is the line's development window")
        predictions = [
            [{"slice": "capital_scaled", "measure": "funding", "direction": "up", "duty": "G3", "reason": "r"}],
            [{"slice": "made_up", "measure": "unit_return", "direction": "up", "duty": "G3", "reason": "r"}],
            [{"slice": None, "measure": None, "direction": "down", "duty": "G3", "reason": " "}],
            [{"slice": None, "measure": "made_up", "direction": "down", "duty": "G3", "reason": "no slice"}],
            [{"slice": None, "measure": "win_rate", "direction": "down", "duty": "G3", "reason": "no slice"}],
            [{"slice": None, "measure": None, "direction": "down", "duty": "G3", "reason": "no slice measures it"}],
        ]
        expected = ["a measure of capital_scaled: down_month_notional, ", "null or a catalogue slice: ", None,
                    "null or a catalogue measure: account, added_net, ", "the catalogue slice that holds the measure",
                    "a slice that measures G3: capital_scaled"]
        for mechanism, start in zip(predictions, expected, strict=True):
            body = self.derived()
            body["prediction"]["mechanism"] = mechanism
            with self.subTest(mechanism=mechanism), self.body_first():
                exc = refused(self.world.register, body)
                self.assertEqual(exc.code, "PREDICTION_INVALID")
                self.assertTrue(exc.expected.startswith(start) if start else exc.expected is None, exc.expected)
        for mechanism in ([], [{"slice": "capital_scaled", "measure": "unit_return", "direction": "up", "duty": "Z9",
                                 "reason": "r"}]):
            body = self.derived()
            body["prediction"]["mechanism"] = mechanism
            with self.subTest(mechanism=mechanism), self.body_first():
                self.assertEqual(self.code(body), "PREDICTION_INVALID", "a derived one predicts, on known duties")
        root = self.world.body(["rsi@1"], {"rsi@1": self.root_review})
        root["prediction"]["mechanism"] = [{"slice": "made_up", "measure": "unit_return", "direction": "up",
                                            "duty": "B1", "reason": "r"}]
        self.assertEqual(self.code(root), "PREDICTION_INVALID")
        with self.body_first():
            self.assertEqual(self.code(self.derived(comparison=dict(DESIGN))), "REGISTRATION_INVALID",
                             "a comparison design needs a control")

    def test_a_prediction_on_counting_measures_alone_registers(self):
        """A prediction is written before the run on the catalogue; none is asked beyond counts (ceremony audit B3)."""
        body = self.derived()
        body["prediction"]["mechanism"] = [{"slice": "trade_structure", "measure": "cycles", "direction": "up",
                                            "duty": "G3", "reason": "r"}]
        self.assertFalse(self.world.register(body)["replayed"])

    def test_a_change_preserving_behavior_predicts_unchanged_alone(self):
        """A behavior-preserving change predicts its run unchanged, with no slice or measure; it cannot also
        predict a direction, and needs a control to be judged against (#5399)."""
        unchanged = {"slice": None, "measure": None, "direction": "unchanged", "duty": "G3", "reason": "no fill moves"}
        body = self.derived()
        body["prediction"]["mechanism"] = [unchanged]
        for item in (unchanged, {**unchanged, "duty": None}):  # an unchanged item may name no duty (#5668)
            body["prediction"]["mechanism"] = [item]
            duties.check_prediction(body, False)
            duties.check_slices(body)  # a slice measures G3, yet unchanged names none
        refused_shapes = [
            [{**unchanged, "duty": "none"}],
            [{"slice": "capital_scaled", "measure": "unit_return", "direction": "up", "duty": None, "reason": "r"}],
            [unchanged, {"slice": "capital_scaled", "measure": "unit_return", "direction": "up", "duty": "G3",
                         "reason": "r"}],
            [{**unchanged, "slice": "capital_scaled", "measure": "unit_return"}],
            [{**unchanged, "reason": " "}],
        ]
        for mechanism in refused_shapes:
            body["prediction"]["mechanism"] = mechanism
            with self.subTest(mechanism=mechanism):
                self.assertEqual(refused(duties.check_prediction, body, False).code, "PREDICTION_INVALID")
        body["prediction"]["mechanism"] = [unchanged]
        self.assertEqual(refused(duties.check_prediction, body, True).code,
                         "PREDICTION_INVALID", "a root has nothing to be unchanged from")
        with self.body_first():
            exc = refused(self.world.register, body)
        self.assertEqual((exc.code, exc.missing), ("PREDICTION_INVALID", ("control_trial_id",)),
                         "without a control nothing judges it")

    def test_the_changed_duties_are_derived_from_the_grid_headers(self):
        """Registration stores the duty lines the grid candidates' headers change; the body never names them and the
        predictions need not cover each (ceremony audit B1, B3)."""
        def grid(label: str, *changed: tuple[str, ...]) -> tuple[list[str], dict[str, int]]:
            published = [self.world.publish(f"{label} {index}", changed=item) for index, item in enumerate(changed)]
            return ([item["candidate"] for item in published],
                    {item["candidate"]: self.world.prechecked(item["source"]) for item in published})

        cases = {
            "one grid candidate changes another line": grid("uneven grid", ("G3",), ("F2", "G3")),
            "no duty line changes": grid("unchanged header", ()),
        }
        for label, (refs, reviews) in cases.items():
            with self.subTest(label=label), self.body_first():
                self.assertEqual(self.code(self.world.body(refs, reviews, duties=["G3"])), "DUTY_HEADER_MISMATCH")
        refs, reviews = grid("matching header", ("F3", "G3"), ("F3", "G3"))
        registered = self.world.register(self.world.body(refs, reviews, duties=["G3"]))
        self.assertEqual(self.world.plan(registered["registration_id"])["body"]["changed_duties"], ["F3", "G3"],
                         "F3 changed, unpredicted")
        again = self.world.register(self.world.body(refs, reviews, duties=["G3"]))
        self.assertEqual((again["registration_id"], again["replayed"]), (registered["registration_id"], True),
                         "the same declarations are the stored body, so it replays")

    def test_a_root_may_predict_mechanisms_on_any_duty(self):
        root = self.world.body(["rsi@1"], {"rsi@1": self.root_review}, retry_of=self.root)
        root["prediction"]["mechanism"] = [{"slice": "by_period", "measure": "months_won_share", "direction": "up",
                                            "duty": "B1", "reason": "the mispricing persists across months"}]
        self.assertFalse(self.world.register(root)["replayed"])

    def test_lineage_grid_and_references_are_checked_against_the_ledger(self):
        cases = {
            "root with control": self.world.body(["rsi@1"], {"rsi@1": self.root_review}, control_trial_id=1),
            "no control, no local diagnosis": self.derived(rationale={"external": "", "local": " ",
                                                                      "conjecture": "c"}),
            "unknown grid candidate": self.derived(grid=["rsi@99"]),
            "repeated grid source": self.derived(grid=[self.child["candidate"]] * 2),
            "retry_of not a registration_id": self.derived(retry_of="registration-1"),
        }
        for label, body in cases.items():
            with self.subTest(label=label), self.body_first():  # the lineage too, before the export (#4962)
                self.assertEqual(self.code(body), "REGISTRATION_INVALID")
        self.assertEqual(self.code(self.derived(retry_of=999_999)), "REGISTRATION_UNKNOWN")
        other = self.world.publish("another change", difference="cap volume at 6%")
        self.assertEqual(self.code(self.derived(grid=[self.child["candidate"], other["candidate"]])),
                         "LINEAGE_MISMATCH", "one registration tests one change")
        grandchild = self.world.publish("the same change again", parent=self.child["candidate"])
        self.assertEqual(self.code(self.derived(grid=[self.child["candidate"], grandchild["candidate"]])),
                         "LINEAGE_MISMATCH", "one registration has one parent, whatever the difference says")
        with self.body_first():
            self.assertEqual(self.code(self.derived(control_trial_id=999)), "RUN_NOT_PASSED")
            self.assertEqual(self.code(self.derived(prechecks={self.child["candidate"]: 999_999})),
                             "SOURCE_PRECHECK_REQUIRED", "a cited review the ledger lacks is refused before the export")

    def test_a_grid_checks_every_source_against_one_read_of_the_failed_code(self):
        """#4282: the failed reviews' sources are read and parsed once per registration, not once per grid source."""
        failed = self.world.publish("failed code")
        review = self.world.prechecked(failed["source"])
        trial_id = precheck.read_review(self.world.conn, review)["trial_id"]
        precheck.record_review(self.world.profile, self.world.review_body(
            trial_id, "failed", causal={"status": "failed", "note": "reads the next close"}), "reviewer-f")
        grid = [self.world.publish(tag) for tag in ("grid one", "grid two", "grid three")]
        body = self.derived(grid=[item["candidate"] for item in grid],
                            prechecks={item["candidate"]: self.world.prechecked(item["source"]) for item in grid})
        read, scans = db.LedgerConnection.dicts, []

        def dicts(conn, statement, params=None):
            if "SELECT source_sha256, source FROM candidate" in statement:
                scans.append(statement)
            return read(conn, statement, params)

        class Checked(Exception):
            pass
        with patch.object(db.LedgerConnection, "dicts", dicts), \
                patch.object(exposure, "check", side_effect=Checked):
            with self.assertRaises(Checked):
                self.world.register(body)
        self.assertEqual(len(scans), 1)

    def test_every_grid_source_needs_a_passing_review_and_no_prior_exposure(self):
        with self.body_first():
            self.assertEqual(self.code(self.derived(prechecks={})), "SOURCE_PRECHECK_REQUIRED")
        failing = self.world.publish("fails its precheck")
        crashed = self.world.open_precheck(failing["source"])
        capture(self.world.conn, crashed, failing["source"], native_exit=1)
        review = precheck.record_review(self.world.profile, self.world.review_body(crashed, "failed", api={
            "status": "failed", "note": "the native run exited 1"}), "reviewer-b")["review_id"]
        self.assertEqual(self.code(self.derived(grid=[failing["candidate"]], prechecks={failing["candidate"]: review})),
                         "SOURCE_PRECHECK_FAILED")
        explored = self.world.publish("explored first")
        review = self.world.prechecked(explored["source"])
        trials.open_trial(self.world.conn, "explore", sha(explored["source"]), RUNTIME,
                          coverage(effective_config=config(symbols=["AAAUSDT"]), symbols=["AAAUSDT"]), LINE_WINDOW,
                          self.world.start(explored["source"]))
        body = self.derived(grid=[explored["candidate"]], prechecks={explored["candidate"]: review})
        self.assertEqual(self.code(body), "SOURCE_ALREADY_EXPOSED")
        unpublished = source("explored as a file")
        for data in (explored["source"], unpublished, b"def broken(:\n", b"x = " + b"+".join([b"1"] * 5000)):
            trials.open_trial(self.world.conn, "explore", sha(data), RUNTIME,
                              coverage(effective_config=config(symbols=["AAAUSDT"]), symbols=["AAAUSDT"]), LINE_WINDOW,
                              self.world.start(data))
        for label, data, code in (("a comment more", explored["source"] + b"# the same code\n", "SOURCE_ALREADY_EXPOSED"),
                                  ("a comment more than the file", unpublished + b"# the same code\n", "SOURCE_ALREADY_EXPOSED"),
                                  ("another constant", explored["source"] + b"LIMIT = 5\n", None)):
            ref = strategies.publish_candidate(self.world.profile, data, "rsi", "Fixture", label)["candidate"]
            body = self.world.body([ref], {ref: self.world.prechecked(data)})
            with self.subTest(copy=label):
                if code is None:
                    self.world.register(body)
                else:
                    exc = refused(self.world.register, body)
                    self.assertEqual(exc.code, code)
                    self.assertIn("only in comments or layout", exc.message)
        root = self.world.publish("explored root", parent=None)
        review = self.world.prechecked(root["source"])
        trials.open_trial(self.world.conn, "explore", sha(root["source"]), RUNTIME,
                          coverage(effective_config=config(symbols=["AAAUSDT"]), symbols=["AAAUSDT"]), LINE_WINDOW,
                          self.world.start(root["source"]))
        repair = self.world.body([root["candidate"]], {root["candidate"]: review}, retry_of=self.root)
        self.assertEqual(self.code(repair), "SOURCE_ALREADY_EXPOSED", "a repair of rsi@1 does not excuse its exploration")

    def test_a_source_run_on_other_contracts_only_is_not_exposed_on_these(self):
        """Exposure is per contract: a run on CCCUSDT says nothing about AAAUSDT and BBBUSDT."""
        for symbol, exposed in (("CCCUSDT", False), ("BBBUSDT", True)):
            with self.subTest(symbol=symbol):
                elsewhere = self.world.publish(f"explored on {symbol}")
                review = self.world.prechecked(elsewhere["source"])
                trials.open_trial(self.world.conn, "explore", sha(elsewhere["source"]), RUNTIME,
                                  coverage(effective_config=config(symbols=[symbol]), symbols=[symbol]), LINE_WINDOW,
                                  self.world.start(elsewhere["source"]))
                body = self.derived(grid=[elsewhere["candidate"]], prechecks={elsewhere["candidate"]: review})
                if exposed:
                    self.assertEqual(self.code(body), "SOURCE_ALREADY_EXPOSED")
                else:
                    self.world.register(body)

    def test_a_cited_precheck_ran_on_a_contract_of_the_registration(self):
        """One on none of them is no evidence, and exposure.check does not read it (#6604)."""
        elsewhere = self.world.publish("prechecked on CCCUSDT")
        trial_id = self.world.open_precheck(elsewhere["source"], {"symbols": ["CCCUSDT"]})
        capture(self.world.conn, trial_id, elsewhere["source"])
        review = precheck.record_review(self.world.profile, self.world.review_body(trial_id), "reviewer-b")["review_id"]
        body = self.derived(grid=[elsewhere["candidate"]], prechecks={elsewhere["candidate"]: review})
        exc = refused(self.world.register, body)
        self.assertEqual((exc.code, exc.missing), ("SOURCE_PRECHECK_REQUIRED", ("symbols",)))
        identity = precheck.trial_identity
        with patch.object(precheck, "trial_identity", lambda *args: {**identity(*args), "symbols": []}):
            stored = self.world.register(body)["registration_id"]  # as one of an earlier version is
        self.world.research_trial(stored, elsewhere["source"])  # and its run still binds

    def test_only_the_cited_precheck_of_at_most_seven_days_leaves_the_source_unexposed(self):
        """Condition (3): the cited precheck of at most PRECHECK_MAX_DAYS that matches the identity."""
        long = self.world.publish("prechecked for eight days")
        review = self.world.prechecked(long["source"], days=precheck.PRECHECK_MAX_DAYS + 1)
        body = self.derived(grid=[long["candidate"]], prechecks={long["candidate"]: review})
        self.assertEqual(self.code(body), "SOURCE_ALREADY_EXPOSED")
        self.assertEqual(refused(self.world.register, body).missing, (long["candidate"],))
        week = self.world.publish("prechecked for seven days")
        review = self.world.prechecked(week["source"], days=precheck.PRECHECK_MAX_DAYS)
        self.world.register(self.derived(grid=[week["candidate"]], prechecks={week["candidate"]: review}))
        twice = self.world.publish("prechecked twice")
        self.world.prechecked(twice["source"])
        review = self.world.prechecked(twice["source"])
        self.assertEqual(self.code(self.derived(grid=[twice["candidate"]], prechecks={twice["candidate"]: review})),
                         "SOURCE_ALREADY_EXPOSED")

    def test_a_precheck_that_failed_before_market_data_does_not_expose_the_source(self):
        """Condition (2), relaxation 1: every stage before market data, the execution binding included."""
        for stage, exposed in (("execution_binding", False), ("load", False), ("inputs", False), ("replay", True)):
            with self.subTest(stage=stage):
                retried = self.world.publish(f"failed in {stage}, then prechecked again")
                failed = self.world.open_precheck(retried["source"], days=30)
                capture(self.world.conn, failed, retried["source"], native_exit=1, audit_exit=None,
                        runtime_errors=b'{"stage": "%s"}\n' % stage.encode())
                review = self.world.prechecked(retried["source"])
                body = self.derived(grid=[retried["candidate"]], prechecks={retried["candidate"]: review})
                if exposed:
                    self.assertEqual(self.code(body), "SOURCE_ALREADY_EXPOSED")
                else:
                    self.world.register(body)

    def test_a_short_precheck_that_sealed_no_fill_does_not_expose_the_source(self):
        """Condition (2): a short precheck that sealed no fill and no position, on any image."""
        for fills, exposed in ((0, False), (1, True)):
            with self.subTest(fills=fills):
                retried = self.world.publish(f"sealed {fills} fills, then prechecked again")
                quiet = self.world.open_precheck(retried["source"], runtime=OTHER_RUNTIME, days=7)
                capture(self.world.conn, quiet, retried["source"], fingerprint={
                    "fills": {"rows": fills, "sha256": "1" * 64}, "positions": {"rows": fills, "sha256": "2" * 64}})
                review = self.world.prechecked(retried["source"])
                body = self.derived(grid=[retried["candidate"]], prechecks={retried["candidate"]: review})
                if exposed:
                    self.assertEqual(self.code(body), "SOURCE_ALREADY_EXPOSED")
                else:
                    self.world.register(body)

    def test_registration_needs_a_research_line(self):
        body = self.world.body(["rsi@1"], {"rsi@1": self.root_review})
        with patch("ledger.lines.lines", return_value=[]):
            self.assertEqual(self.code(body), "RESEARCH_LINE_REQUIRED")


def second_line(world: World, slug: str, end: date = date(2026, 2, 1)) -> str:
    """Another open line from rsi@1 on the world's market day, from 2026-01-01 to `end`."""
    with pinned(date(2026, 1, 1), end):
        return lines.select_line(world.conn, MARKET_DAY, "rsi@1", slug=slug, market=market(),
                                 precheck=prechecked(source("root")))["line"]


@unittest.skipUnless(BINARY, SKIP)
class OpenLinesTests(unittest.TestCase):
    """Several open lines: a registration names its line, binding follows the line it was written on, and
    a closed line takes and binds no more registrations."""

    def test_registrations_and_bindings_follow_their_own_open_line(self):
        world = World("open-lines")
        self.addCleanup(world.close)
        mine = world.line["line"]
        first = world.publish("first root", parent=None)
        body = world.body([first["candidate"]], {first["candidate"]: world.prechecked(first["source"])})
        opened = world.register(body)["registration_id"]  # the only open line
        other = second_line(world, "rsi-wider", date(2026, 3, 1))
        second = world.publish("second root", parent=None)
        later = world.body([second["candidate"]], {second["candidate"]: world.prechecked(second["source"])})
        self.assertEqual(refused(world.register, later).code, "LINE_AMBIGUOUS")
        self.assertEqual(refused(world.register, later, line=other).code, "WINDOW_MISMATCH")
        pending = world.register(later, line=mine)["registration_id"]
        trial_id = world.research_trial(opened, first["source"])  # another line opened meanwhile
        self.assertEqual(lines.line_trials(world.conn, mine)["trials"], [trial_id])
        self.assertEqual(lines.line_trials(world.conn, other)["trials"], [])
        close_line(world.profile, mine, b"rsi root summary")
        seq = world.seq()
        self.assertEqual(refused(world.research_trial, pending, second["source"]).code, "LINE_ENDED")
        self.assertEqual(refused(world.register, later, line=mine).code, "LINE_ENDED")
        self.assertEqual(world.seq(), seq, "a closed line binds and registers nothing")


@unittest.skipUnless(BINARY, SKIP)
class SameKeyLinesTests(unittest.TestCase):
    """Two open lines on one market day and window (finding 20261105-01): a registration names its line,
    and its trials count and bind there alone."""

    def setUp(self):
        self.world = World("same-key-lines")
        self.addCleanup(self.world.close)
        self.mine = self.world.line["line"]

    def registered(self, tag: str, **kwargs) -> tuple[int, bytes]:
        published = self.world.publish(tag, parent=None)
        review = self.world.prechecked(published["source"])
        registered = self.world.register(self.world.body([published["candidate"]], {published["candidate"]: review}),
                                         **kwargs)
        return registered["registration_id"], published["source"]

    def test_registrations_written_in_turn_stay_on_their_own_lines(self):
        other = second_line(self.world, "rsi-other")
        written = [self.registered(tag, line=line) for tag, line in (("a1", self.mine), ("b1", other),
                                                                      ("a2", self.mine), ("b2", other))]
        self.assertEqual([self.world.plan(registration)["line_id"] for registration, _ in written],
                         [lines.read_line(self.world.conn, line)["line_id"] for line in (self.mine, other) * 2])
        bound = [self.world.research_trial(*written[index]) for index in (1, 0, 2, 3)]
        self.assertEqual(lines.line_trials(self.world.conn, self.mine)["trials"], [bound[1], bound[2]])
        self.assertEqual(lines.line_trials(self.world.conn, other)["trials"], [bound[0], bound[3]])

    def test_a_closed_line_binds_no_more_while_its_twin_goes_on(self):
        other = second_line(self.world, "rsi-other")
        first = self.registered("a1", line=self.mine)
        second = self.registered("b1", line=other)
        close_line(self.world.profile, self.mine, b"same key summary")
        successor = second_line(self.world, "rsi-successor")
        seq = self.world.seq()
        self.assertEqual(refused(self.world.research_trial, *first).code, "LINE_ENDED")
        self.assertEqual(self.world.seq(), seq)
        trial_id = self.world.research_trial(*second)
        self.assertEqual(lines.line_trials(self.world.conn, other)["trials"], [trial_id])
        self.assertEqual(lines.line_trials(self.world.conn, successor)["trials"], [])

    def test_the_same_body_on_its_own_line_is_a_replay_and_on_another_a_new_registration(self):
        """On another line the same body is that line's registration; whichever replays first exposes the
        source to the other."""
        other = second_line(self.world, "rsi-other")
        published = self.world.publish("a1", parent=None)
        body = self.world.body([published["candidate"]],
                               {published["candidate"]: self.world.prechecked(published["source"])})
        first = self.world.register(body, line=self.mine)
        self.assertTrue(self.world.register(body, line=self.mine)["replayed"])
        twin = self.world.register(body, line=other)
        self.assertEqual((twin["replayed"], twin["line"]), (False, other))
        self.assertNotEqual(twin["registration_id"], first["registration_id"])
        self.world.research_trial(first["registration_id"], published["source"])
        exc = refused(self.world.research_trial, twin["registration_id"], published["source"])
        self.assertEqual((exc.code, exc.missing), ("SOURCE_ALREADY_EXPOSED", (published["candidate"],)))

    def test_a_retry_written_on_another_line_excuses_no_interpretation_here(self):
        review = self.world.prechecked(source("root"))
        body = self.world.body(["rsi@1"], {"rsi@1": review})
        first = self.world.register(body)["registration_id"]
        self.world.seal_run(self.world.research_trial(first, source("root")), "invalid")
        other = second_line(self.world, "rsi-other")
        self.world.register({**body, "retry_of": first}, line=other)
        next_root = self.world.publish("next", parent=None)
        later = self.world.body([next_root["candidate"]],
                                {next_root["candidate"]: self.world.prechecked(next_root["source"])})
        self.assertEqual(refused(self.world.register, later, line=self.mine).code, "INTERPRETATION_REQUIRED")
        self.world.register({**body, "retry_of": first}, line=self.mine)
        self.world.register(later, line=self.mine)


@unittest.skipUnless(BINARY, SKIP)
class BindTests(unittest.TestCase):
    """Research trials bound to root registrations, each grid point on its own root candidate."""

    @classmethod
    def setUpClass(cls):
        cls.world = World("bind")
        cls.addClassCleanup(cls.world.close)
        cls.count = 0

    def setUp(self):
        self.world = self.__class__.world

    def registration(self) -> tuple[int, bytes]:
        """A fresh root candidate, prechecked, reviewed and registered alone."""
        self.__class__.count += 1
        point = self.world.publish(f"bind root {self.count}", parent=None)
        review = self.world.prechecked(point["source"])
        registered = self.world.register(self.world.body([point["candidate"]], {point["candidate"]: review}))
        return registered["registration_id"], point["source"]

    def trial_count(self) -> int:
        return self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM trial")[0][0]

    def refused_trial(self, registration, data, **kwargs) -> Refusal:
        seq, count = self.world.seq(), self.trial_count()
        exc = refused(self.world.research_trial, registration, data, **kwargs)
        self.assertEqual((self.world.seq(), self.trial_count()), (seq, count), "a refused binding leaves no trial")
        return exc

    def test_a_bound_trial_consumes_its_grid_point_once_even_when_it_fails(self):
        registration, data = self.registration()
        trial_id = self.world.research_trial(registration, data)
        rows = self.world.service.sql(self.world.profile, "SELECT purpose, line_id, research_registration_id, "
                                      "source_sha256 FROM trial WHERE trial_id = %s", (trial_id,))
        self.assertEqual(rows, [("research", self.world.line["line_id"], registration, sha(data))])
        registered_at, trial_at = self.world.service.sql(
            self.world.profile, "SELECT g.created_at, t.created_at FROM research_registration g, trial t "
                                "WHERE g.registration_id = %s AND t.trial_id = %s", (registration, trial_id))[0]
        self.assertLess(registered_at, trial_at)
        self.assertEqual(self.refused_trial(registration, data).code, "GRID_ALREADY_ATTEMPTED")
        self.world.seal_run(trial_id, "invalid")
        self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": trial_id}])
        self.assertEqual(self.refused_trial(registration, data).code, "GRID_ALREADY_ATTEMPTED")

    def test_two_concurrent_bindings_of_one_grid_point_commit_once(self):
        registration, data = self.registration()
        receipt = self.world.receipt(registration)
        starts = {label: self.world.start(data) for label in ("race-a", "race-b")}
        barrier, outcomes = threading.Barrier(2, timeout=60), {}

        def race(label: str) -> None:
            conn = db.connect(self.world.profile, "writer")
            try:
                def binder(c, row):
                    bound = register.bind(c, registration, sha(data), row)
                    barrier.wait()
                    return bound
                trials.open_trial(conn, "research", sha(data), RUNTIME, receipt, LINE_WINDOW, starts[label], binder)
                outcomes[label] = "written"
            except Refusal as exc:
                outcomes[label] = exc.code
            finally:
                conn.close()

        threads = [threading.Thread(target=race, args=(label,)) for label in starts]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        # The loser's rerun meets the winner's binding on the new head.
        self.assertEqual(sorted(outcomes.values()), ["GRID_ALREADY_ATTEMPTED", "written"])
        self.assertEqual(self.world.service.sql(self.world.profile, "SELECT COUNT(*) FROM trial WHERE "
                                                                    "research_registration_id = %s", (registration,)),
                         [(1,)])

    def test_the_executed_source_and_execution_must_be_the_registered_ones(self):
        registration, data = self.registration()
        outsider = self.world.publish("not in the grid", parent=None)["source"]
        self.assertEqual(self.refused_trial(registration, outsider).code, "SOURCE_MISMATCH")
        cases = [({"symbols": ["AAAUSDT"], "export_content_sha256": "d" * 64}, None, ("input_identity",)),
                 ({}, config(account={**ACCOUNT, "fees": "other"}), ("effective_configuration",)),
                 ({"market_day": "n" * 32}, None, ("market_day",))]
        for identity, effective, conflict in cases:
            with self.subTest(conflict=conflict):
                exc = self.refused_trial(registration, data,
                                         receipt=self.world.receipt(registration, effective, **identity))
                self.assertEqual((exc.code, exc.missing), ("EXECUTION_MISMATCH", conflict))
                self.assertEqual("a new registration" in exc.message, conflict == ("input_identity",), "#6591")
                self.assertNotIn("`replay reproduce", exc.message, "this registration has no control")
        exc = self.refused_trial(registration, data, runtime=OTHER_RUNTIME)
        self.assertEqual((exc.code, exc.missing), ("EXECUTION_MISMATCH", ("runtime_image",)))
        contract = "replay-contract@v7"
        exc = self.refused_trial(registration, data, runtime={**RUNTIME, "runtime_contract": contract,
                                                              "inspection": {**RUNTIME["inspection"],
                                                                             "runtime_contract": contract}})
        self.assertEqual(exc.code, "RUNTIME_CONTRACT_MISMATCH")
        self.world.research_trial(registration, data)

    def test_the_trial_row_is_checked_not_a_caller_supplied_execution(self):
        registration, data = self.registration()
        shifted = {"start": LINE_WINDOW["start"], "trade_start": JAN + 10 * DAY, "end": LINE_WINDOW["end"]}
        exc = self.refused_trial(registration, data, window=shifted)
        self.assertEqual((exc.code, exc.missing), ("WINDOW_MISMATCH", ("window",)))
        seq = self.world.seq()
        exc = refused(trials.open_trial, self.world.conn, "history", sha(data), RUNTIME,
                      self.world.receipt(registration), LINE_WINDOW, self.world.start(data),
                      register.Binder(registration, sha(data)))
        self.assertEqual((exc.code, exc.missing, self.world.seq()), ("BINDING_NOT_ALLOWED", ("purpose",), seq),
                         "a research registration binds a research trial only")
        self.world.research_trial(registration, data)

    def test_an_unknown_registration_cannot_bind(self):
        registration, data = self.registration()
        for ghost, code in ((999_999, "REGISTRATION_UNKNOWN"), ("1", "REGISTRATION_INVALID")):
            with self.subTest(ghost=ghost):
                exc = self.refused_trial(registration, data, binder=register.Binder(ghost, sha(data)))
                self.assertEqual(exc.code, code)
        repair = " ".join(refused(register.load_registration, self.world.conn, 999_999).next_actions)
        self.assertIn("`research_registration`", repair, "an unknown ID is found by listing, not by registering")


@unittest.skipUnless(BINARY, SKIP)
class ConcurrentRegistrationTests(unittest.TestCase):
    def test_two_concurrent_registrations_both_commit(self):
        world, prepared = World("concurrent"), []
        self.addCleanup(world.close)
        for label in ("race-a", "race-b"):
            point = world.publish(f"race root {label}", parent=None)
            prepared.append((label, world.body([point["candidate"]],
                                               {point["candidate"]: world.prechecked(point["source"])})))
        barrier, waited, outcomes = threading.Barrier(2, timeout=60), set(), {}
        real = register.require_line_records

        def collide(*args, **kwargs):
            if args[0].in_write and threading.get_ident() not in waited:  # not the read before the export
                waited.add(threading.get_ident())
                barrier.wait()
            return real(*args, **kwargs)

        def race(label: str, body: dict) -> None:
            try:
                outcomes[label] = world.register(body)["replayed"]
            except Refusal as exc:
                outcomes[label] = exc.code

        with patch.object(register, "require_line_records", collide):
            threads = [threading.Thread(target=race, args=item) for item in prepared]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(outcomes, {label: False for label, _ in prepared})


@unittest.skipUnless(BINARY, SKIP)
class LineRecordTests(unittest.TestCase):
    """The gates before the next registration, and the control run of a derived registration."""

    def setUp(self):
        self.world = World("records")
        self.addCleanup(self.world.close)
        world = self.world
        self.root_review = world.prechecked(source("root"))
        self.root = world.register(world.body(["rsi@1"], {"rsi@1": self.root_review}))["registration_id"]
        self.root_trial = world.research_trial(self.root, source("root"))
        self.child = world.publish("child")
        self.child_review = world.prechecked(self.child["source"])

    def derived(self, control_trial_id=None, **overrides) -> dict:
        return self.world.body([self.child["candidate"]], {self.child["candidate"]: self.child_review},
                               duties=["G3"], control_trial_id=control_trial_id, **overrides)

    def code(self, body, **kwargs) -> str:
        return refused(self.world.register, body, **kwargs).code

    def test_interpretations_and_the_review_breaker_gate_the_next_registration(self):
        world = self.world

        def supersede(kind, old):
            return judgments.add_judgment(world.profile, kind, world.line["line"], db.head_commit(world.conn),
                                          f"revised {kind}", supersedes=old)["judgment_id"]

        batch = [world.publish(f"batch {index}", parent=None) for index in range(register.REVIEW_EVERY - 1)]
        batched = world.register(world.body([item["candidate"] for item in batch],
                                            {item["candidate"]: world.prechecked(item["source"]) for item in batch}))
        for item in batch[:-1]:  # with the root trial, one research trial short of the breaker (none completed)
            world.research_trial(batched["registration_id"], item["source"])
        unfinished = world.publish("unfinished", parent=None)  # the root trial has no run: not completed yet
        world.register(world.body([unfinished["candidate"]], {
            unfinished["candidate"]: world.prechecked(unfinished["source"])}))
        trial_id = world.seal_run(self.root_trial)
        another = world.publish("second child")
        review = world.prechecked(another["source"])
        body = world.body([another["candidate"]], {another["candidate"]: review}, duties=["G3"],
                          control_trial_id=trial_id)
        with RegisterTests.body_first():
            exc = refused(world.register, body)
        self.assertEqual((exc.code, exc.missing), ("INTERPRETATION_REQUIRED", (f"trial {self.root_trial}",)))
        self.assertTrue(world.register(world.body(["rsi@1"], {"rsi@1": self.root_review}))["replayed"],
                        "the registration whose run waits for its interpretation, given again, is a replay")
        real = register.require_line_records

        def in_write_only(conn, *args):
            return real(conn, *args) if conn.in_write else None

        with patch.object(register, "require_line_records", in_write_only):  # it finished during the export
            self.assertEqual(self.code(body), "INTERPRETATION_REQUIRED")
        first = world.judge("interpretation", subjects=[{"role": "about", "registration_id": self.root}])
        supersede("interpretation", first)  # a superseded interpretation still covers its trial
        world.research_trial(batched["registration_id"], batch[-1]["source"])  # the REVIEW_EVERY-th research trial
        with RegisterTests.body_first():
            exc = refused(world.register, body)
        self.assertEqual((exc.code, exc.missing), ("REVIEW_DUE", ("recommendation",)))
        world.judge("recommendation", subjects=[])  # none can be recommended yet (#6453)
        self.assertFalse(world.register(body)["replayed"], "a recommendation with no candidate subject clears it")

    def test_the_control_must_be_a_comparable_passed_run_with_economic_evidence(self):
        world = self.world
        trial_id = world.seal_run(self.root_trial)
        world.judge("interpretation", subjects=[{"role": "about", "trial_id": self.root_trial}])
        exc = refused(world.register, self.derived(control_trial_id=trial_id),
                      runner_argv=[*RUNNER_WINDOW, "--symbols", "AAAUSDT"])
        self.assertEqual((exc.code, exc.missing), ("COMPARABILITY_MISMATCH", ("export_sha256",)))
        world.qualification.unavailable.add(trial_id)
        self.assertEqual(self.code(self.derived(control_trial_id=trial_id)), "ECONOMIC_EVIDENCE_UNAVAILABLE")
        world.qualification.unavailable.clear()
        registered = world.register(self.derived(control_trial_id=trial_id))
        self.assertFalse(registered["replayed"])
        stored = world.plan(registered["registration_id"])
        self.assertEqual((stored["control_trial_id"], stored["comparison"]), (trial_id, DESIGN),
                         "the declared design reads back from storage")
        self.assertIsNone(world.plan(self.root)["comparison"], "a registration with no control declares no design")
        world.qualification.unavailable.add(trial_id)
        with RegisterTests.body_first():  # another design is another registration (#6988), checked before the export
            self.assertEqual(self.code(self.derived(control_trial_id=trial_id, comparison={**DESIGN, "minimum_effect": 0.02})),
                             "ECONOMIC_EVIDENCE_UNAVAILABLE")
        self.assertTrue(world.register(self.derived(control_trial_id=trial_id))["replayed"],
                        "the stored one, design included, is replayed whatever changed since")
        world.qualification.unavailable.clear()
        exc = refused(world.research_trial, registered["registration_id"], self.child["source"], receipt=world.receipt(
            registered["registration_id"], None, export_content_sha256="d" * 64))
        self.assertEqual((exc.code, exc.missing), ("EXECUTION_MISMATCH", ("input_identity",)))
        self.assertIn("a new registration of the grid points not run yet", exc.message)
        kept = world.publish("recovery retrofit", changed=())  # behavior-preserving: no duty line (#5668)
        body = world.body([kept["candidate"]], {kept["candidate"]: world.prechecked(kept["source"])},
                          control_trial_id=trial_id)
        body["prediction"]["mechanism"] = [{"slice": None, "measure": None, "direction": "unchanged", "duty": None,
                                            "reason": "a recovery protocol only, no fill moves"}]
        self.assertEqual(world.plan(world.register(body)["registration_id"])["body"]["changed_duties"], [])

    def test_a_control_that_failed_or_is_no_run_is_refused(self):
        world = self.world
        trial_id = world.seal_run(self.root_trial, "invalid")
        world.judge("interpretation", subjects=[{"role": "about", "trial_id": self.root_trial}])
        self.assertEqual(self.code(self.derived(control_trial_id=trial_id)), "RUN_NOT_PASSED")
        precheck_trial = world.open_precheck(source("root"))
        self.assertEqual(self.code(self.derived(control_trial_id=precheck_trial)), "RUN_NOT_PASSED")

    def test_without_a_control_the_parents_runs_show_its_fault_or_zero_activity(self):
        world = self.world
        world.judge("interpretation", subjects=[{"role": "about", "trial_id": self.root_trial}])
        restart = self.derived(rationale={"external": "", "local": "the parent's runtime contract no longer runs",
                                          "conjecture": "the same idea holds on the new contract"})
        exc = refused(world.register, restart)
        self.assertEqual((exc.code, exc.missing), ("REGISTRATION_INVALID", ("control_trial_id",)),
                         "a parent without a completed research run shows no fault")
        world.seal_run(self.root_trial, fills=3)
        exc = refused(world.register, restart)
        self.assertEqual((exc.code, exc.missing), ("REGISTRATION_INVALID", ("control_trial_id",)),
                         "another reason, such as a contract that no longer runs, does not excuse the control")
        self.assertIn("`replay reproduce --trial-id", exc.message, "#6451: what moves a control to a new image")
        root = world.publish("restart", parent=None)
        registered = world.register(world.body([root["candidate"]], {
            root["candidate"]: world.prechecked(root["source"])}, comparison=None, rationale=restart["rationale"]))
        self.assertFalse(registered["replayed"], "a root registers without parent or control as before")

    def test_a_parent_run_with_zero_activity_admits_a_child_without_a_control(self):
        self.world.seal_run(self.root_trial, fills=0)
        self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": self.root_trial}])
        registered = self.world.register(self.derived(comparison=None))
        self.assertIsNone(self.world.plan(registered["registration_id"])["comparison"])
        self.assertFalse(registered["replayed"])


@unittest.skipUnless(BINARY, SKIP)
class RetryTests(unittest.TestCase):
    """research retries along the retry_of chain of root registrations of rsi@1."""

    def setUp(self):
        self.world = World("retry")
        self.addCleanup(self.world.close)
        self.body = self.world.body(["rsi@1"], {"rsi@1": self.world.prechecked(source("root"))})

    def attempt(self, retry_of: int | None, outcome: str | None) -> tuple[int, int]:
        """Register, bind and finish one attempt (a run status, an original capture outcome or nothing):
        (registration_id, trial_id)."""
        registration = self.world.register({**self.body, "retry_of": retry_of} if retry_of else self.body)[
            "registration_id"]
        trial_id = self.world.research_trial(registration, source("root"))
        if outcome in ("passed", "invalid"):
            self.world.seal_run(trial_id, outcome)
            self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": trial_id}])
        elif outcome is not None:
            capture(self.world.conn, trial_id, source("root"), purpose="research", outcome=outcome)
        return registration, trial_id

    def code(self, retry_of: int) -> str:
        return refused(self.world.register, {**self.body, "retry_of": retry_of}).code

    def test_only_the_retry_chain_leaves_its_consumed_trials_unexposed(self):
        """Condition (1): the trials of the retry chain do not count; without the link they do."""
        first, _ = self.attempt(None, "invalid")
        self.assertTrue(self.world.register(self.body)["replayed"], "the same registration again is a replay")
        exc = refused(self.world.register, {**self.body, "rationale": {"external": "", "local": "once more", "conjecture": ""}})
        self.assertEqual((exc.code, exc.missing), ("SOURCE_ALREADY_EXPOSED", ("rsi@1",)))
        retry = self.world.register({**self.body, "retry_of": first})["registration_id"]
        self.world.research_trial(retry, source("root"))

    def test_a_retry_follows_the_chain_of_invalid_and_interrupted_attempts(self):
        first, _ = self.attempt(None, "invalid")
        second, _ = self.attempt(first, "interrupted")
        third, _ = self.attempt(second, "host_failure")
        self.assertFalse(self.world.register({**self.body, "retry_of": third})["replayed"])

    def test_an_invalid_run_that_a_registration_retries_needs_no_interpretation(self):
        first = self.world.register(self.body)["registration_id"]
        failed = self.world.research_trial(first, source("root"))
        self.world.seal_run(failed, "invalid")
        other = self.world.publish("other", parent=None)
        exc = refused(self.world.register, self.world.body([other["candidate"]], {
            other["candidate"]: self.world.prechecked(other["source"])}))
        self.assertEqual((exc.code, exc.missing), ("INTERPRETATION_REQUIRED", (f"trial {failed}",)))
        retry = self.world.register({**self.body, "retry_of": first})["registration_id"]
        line = self.world.line["line_id"]
        self.assertIsNone(register.require_line_records(self.world.conn, line), "the stored retry exempts it")
        passed = self.world.research_trial(retry, source("root"))
        self.world.seal_run(passed, "passed")
        exc = refused(register.require_line_records, self.world.conn, line)
        self.assertEqual((exc.code, exc.missing), ("INTERPRETATION_REQUIRED", (f"trial {passed}",)),
                         "a valid run still needs its interpretation")

    def test_retry_of_names_a_registration_of_the_same_source_or_change(self):
        """#3662: retry_of excuses an invalid run's interpretation only for a retry of that source or a repair of
        the same change (a new source with the same parent and difference; for a root, the same strategy_id)."""
        first = self.world.register(self.body)["registration_id"]
        self.world.seal_run(self.world.research_trial(first, source("root")), "invalid")

        def body(published: dict, **overrides) -> dict:
            return self.world.body([published["candidate"]],
                                   {published["candidate"]: self.world.prechecked(published["source"])}, **overrides)

        data = source("unrelated root")
        unrelated = {**strategies.publish_candidate(self.world.profile, data, "other", "Fixture", "unrelated"),
                     "source": data}
        unrelated = body(unrelated)
        self.assertEqual(refused(self.world.register, unrelated).code, "INTERPRETATION_REQUIRED")
        self.assertEqual(refused(self.world.register, {**unrelated, "retry_of": first}).code, "RETRY_NOT_ALLOWED")
        self.assertFalse(self.world.register(body(self.world.publish("repaired root", parent=None),
                                                  retry_of=first))["replayed"])

        child = self.world.register(body(self.world.publish("child"), duties=["G3"]))["registration_id"]
        self.world.seal_run(self.world.research_trial(child, source("child", "G3")), "invalid")
        other = body(self.world.publish("another change", difference="cap volume at 6%"), duties=["G3"])
        self.assertEqual(refused(self.world.register, other).code, "INTERPRETATION_REQUIRED")
        caught = refused(self.world.register, {**other, "retry_of": child})
        self.assertEqual(caught.code, "RETRY_NOT_ALLOWED")
        self.assertIn("this one has parent rsi@1 with 'cap volume at 6%'", caught.message)
        self.assertTrue(refused(self.world.register, {**other, "retry_of": first}).message.endswith("to repair"), "a root's")
        self.assertFalse(self.world.register(body(self.world.publish("repaired child"), duties=["G3"],
                                                  retry_of=child))["replayed"])

    def test_only_a_retry_on_the_same_line_exempts_an_invalid_run(self):
        first = self.world.register(self.body)["registration_id"]
        failed = self.world.research_trial(first, source("root"))
        self.world.seal_run(failed, "invalid")
        other = second_line(self.world, "rsi-wider", date(2026, 3, 1))
        self.world.register({**self.body, "retry_of": first}, line=other, runner_argv=runner_argv(end="2026-03-01"))
        exc = refused(register.require_line_records, self.world.conn, self.world.line["line_id"])
        self.assertEqual((exc.code, exc.missing), ("INTERPRETATION_REQUIRED", (f"trial {failed}",)),
                         "another line's retry does not repair this line's run")

    def test_an_attempt_without_a_capture_is_not_retried_and_one_captured_without_a_run_is(self):
        first, _ = self.attempt(None, "invalid")
        second, unfinished = self.attempt(first, None)
        with RegisterTests.body_first():
            exc = refused(self.world.register, {**self.body, "retry_of": second})
        self.assertEqual((exc.code, exc.message), (
            "RETRY_NOT_ALLOWED",
            f"trial {unfinished} of registration {second} has neither an execution capture nor a run"))
        # CF-04 ("授权", 2026-11-11): a completed replay whose seal failed may be retried; its capture stays
        capture(self.world.conn, unfinished, source("root"), purpose="research", outcome="completed")
        self.assertFalse(self.world.register({**self.body, "retry_of": second})["replayed"])
        self.world.seal_run(unfinished, "passed")
        self.assertTrue(self.world.register({**self.body, "retry_of": second})["replayed"],
                        "the written registration given again is a replay, though its retry would now be refused")

    def test_a_passed_run_admits_a_retry_only_without_economic_evidence(self):
        first, trial_id = self.attempt(None, "passed")
        with RegisterTests.body_first():
            self.assertEqual(self.code(first), "RETRY_NOT_ALLOWED")
        tuned = self.world.publish("tuned root", parent=None)
        self.assertEqual(refused(self.world.register, self.world.body([tuned["candidate"]], {
            tuned["candidate"]: self.world.prechecked(tuned["source"])}, retry_of=first)).code, "RETRY_NOT_ALLOWED",
                         "another source of the same strategy repairs nothing: that run passed")
        self.world.qualification.unavailable.add(trial_id)
        self.world.register({**self.body, "retry_of": first})
        self.world.qualification.unavailable.clear()
