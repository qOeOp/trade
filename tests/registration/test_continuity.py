"""Runtime transitions through normal registration and binding on disposable Dolt ledgers."""

from __future__ import annotations

import copy
import unittest
from unittest.mock import MagicMock, patch

from ledger import strategies, trials
from registration import precheck, register, reproduction, seams
from shared.errors import Refusal
from tests.ledger.dolt import BINARY, MARKET_DAY, RUNTIME, SKIP, product_bundle, sha, source
from tests.registration.test_register import OTHER_RUNTIME, refused
from tests.registration.world import RUNNER_ARGV, ACCOUNT, DESIGN, LINE_WINDOW, World, capture, config, inspect_stand_in, stored_body


class SourceGridTests(unittest.TestCase):
    def test_a_rebuild_matches_the_same_source_grid_in_any_order_with_its_duplicates(self):
        execution = dict.fromkeys(("comparable_config_sha256", "export_sha256", "market_day", "universe_rule",
                                   "lifecycle_bundle"), "same")
        plan = {"body": {}, "comparison": None, "control_trial_id": None}
        # load_registration returns the grid by strategy and revision, the plan keeps the caller's order.
        prior = {**plan, "execution": {**execution, "image_digest": "old"},
                 "grid": [{"candidate": ref} for ref in ("rsi@2", "rsi@2", "rsi@10")]}
        for refs, expected in ((("rsi@2", "rsi@2", "rsi@10"), True), (("rsi@10", "rsi@2", "rsi@2"), True),
                               (("rsi@2", "rsi@10"), False), (("rsi@2", "rsi@10", "rsi@10"), False),
                               (("rsi@2", "rsi@2", "rsi@3"), False)):
            with self.subTest(refs=refs):
                self.assertIs(register._runtime_transition(
                    MagicMock(), {**plan, "points": [{"candidate": ref} for ref in refs]},
                    {**execution, "image_digest": "new"}, prior), expected)


    def test_a_rebuild_keeps_whether_the_grid_has_a_control(self):
        execution = dict.fromkeys(("comparable_config_sha256", "export_sha256", "market_day", "universe_rule",
                                   "lifecycle_bundle"), "same")
        plan = {"body": {}, "comparison": None, "points": [{"candidate": "rsi@2"}]}
        for new, old in ((7, None), (None, 7)):
            with self.subTest(control=new, prior=old):
                prior = {**plan, "control_trial_id": old, "execution": {**execution, "image_digest": "old"},
                         "grid": [{"candidate": "rsi@2"}]}
                self.assertIs(register._runtime_transition(MagicMock(), {**plan, "control_trial_id": new},
                                                           {**execution, "image_digest": "new"}, prior), False)

@unittest.skipUnless(BINARY, SKIP)
class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.world = World("continuity")
        self.addCleanup(self.world.close)
        self.data = source("root")
        self.review = self.review_on(self.data, RUNTIME)
        self.body = self.world.body(["rsi@1"], {"rsi@1": self.review}, comparison=None)
        self.old = self.world.register(self.body)["registration_id"]
        self.old_trial = self.world.research_trial(self.old, self.data)
        capture(self.world.conn, self.old_trial, self.data, purpose="research", fingerprint={"fixture": "same"})
        self.old_run = self.world.seal_run(self.old_trial)
        self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": self.old_trial}])

    def review_on(self, data, runtime, effective_config=None) -> int:
        trial_id = self.world.open_precheck(data, effective_config=effective_config, runtime=runtime)
        capture(self.world.conn, trial_id, data)
        return precheck.record_review(self.world.profile, self.world.review_body(trial_id), "reviewer-b")["review_id"]

    def on_new_runtime(self):
        return seams.use(resolve_runtime=lambda ref: dict(OTHER_RUNTIME))

    def migrated_body(self):
        return {**self.body, "retry_of": self.old, "prechecks": {"rsi@1": self.review_on(self.data, OTHER_RUNTIME)}}

    def register(self, body) -> int:
        return self.world.register(body)["registration_id"]

    def reproduction(self, fingerprint, *, effective=None, runtime=RUNTIME):
        trial_id = trials.open_trial(self.world.conn, "explore", sha(self.data), runtime,
                                     self.world.receipt(self.old, effective), LINE_WINDOW,
                                     self.world.start(self.data))["trial_id"]
        capture(self.world.conn, trial_id, self.data, purpose="explore", fingerprint=fingerprint)
        return trial_id

    def test_a_failed_review_on_the_old_image_refuses_the_rebuild(self):
        failed = self.world.open_precheck(self.data, runtime=RUNTIME)
        capture(self.world.conn, failed, self.data)
        precheck.record_review(self.world.profile, self.world.review_body(
            failed, "failed", causal={"status": "failed", "note": "reads the next bar's close"}), "reviewer-b")
        body = self.migrated_body()
        with self.on_new_runtime():
            self.assertEqual(refused(self.world.register, body).code, "SOURCE_PRECHECK_FAILED")

    def test_valid_baseline_rebuild_binds_once_and_preserves_history(self):
        self.reproduction({"fixture": "same"})
        body = self.migrated_body()
        with self.on_new_runtime():
            new = self.register(body)
            trial_id = self.world.research_trial(new, self.data, runtime=OTHER_RUNTIME)
            capture(self.world.conn, trial_id, self.data, purpose="research")
            self.world.seal_run(trial_id)
            self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": trial_id}])
            self.assertEqual(refused(self.world.research_trial, new, self.data, runtime=OTHER_RUNTIME).code,
                             "GRID_ALREADY_ATTEMPTED")
            self.assertEqual(refused(self.world.register, {**body, "retry_of": new}).code, "RETRY_NOT_ALLOWED")
            cited = precheck.read_review(self.world.conn, body["prechecks"]["rsi@1"])["trial_id"]
            other = precheck.record_review(self.world.profile, self.world.review_body(cited), "reviewer-c")["review_id"]
            exc = refused(self.world.register, {**body, "prechecks": {"rsi@1": other}})
            self.assertEqual(exc.code, "SOURCE_ALREADY_EXPOSED")
            self.assertIn(f"consumed by registration {new}", exc.message, "#6446: a registered run is no mere repeat")
        self.assertEqual(refused(self.world.register, {**self.body, "retry_of": new}).code, "RETRY_NOT_ALLOWED",
                         "a rollback to the old image is no rebuild of the new run")
        third = {**OTHER_RUNTIME, "image_digest": "sha256:" + "d" * 64,
                 "image_ref": "ghcr.io/qoeop/trade-runtime@sha256:" + "d" * 64}
        third_review = self.review_on(self.data, third)
        with seams.use(resolve_runtime=lambda ref: dict(third)):
            self.register({**body, "retry_of": new, "prechecks": {"rsi@1": third_review}})
        self.assertEqual(self.world.plan(self.old)["body"], stored_body(self.body, []))
        self.assertEqual(self.world.conn.one("SELECT status FROM run WHERE trial_id = %s",
                                             (self.old_run,))["status"], "passed")

    def test_migration_requires_a_new_review_and_explicit_retry_link(self):
        body = self.migrated_body()
        with self.on_new_runtime():
            for name, changed, expected in (
                ("old review", {**body, "prechecks": self.body["prechecks"]}, "SOURCE_PRECHECK_REQUIRED"),
                ("unlinked", {k: v for k, v in body.items() if k != "retry_of"}, "SOURCE_ALREADY_EXPOSED"),
            ):
                with self.subTest(name=name):
                    self.assertEqual(refused(self.world.register, changed).code, expected)

    def test_a_rebuild_may_list_its_grid_in_another_order(self):
        first, second = (self.world.publish(text, parent=None) for text in ("first root", "second root"))
        refs = [first["candidate"], second["candidate"]]
        items = list(zip(refs, (first["source"], second["source"]), strict=True))
        body = self.world.body(refs, {ref: self.review_on(data, RUNTIME) for ref, data in items}, comparison=None)
        old = self.register(body)
        trial_id = self.world.research_trial(old, first["source"])
        self.world.seal_run(trial_id)
        self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": trial_id}])
        retry = {**body, "retry_of": old, "prechecks": {ref: self.review_on(data, OTHER_RUNTIME) for ref, data in items}}
        with self.on_new_runtime():
            self.assertEqual(refused(self.world.register, {**retry, "grid": refs[:1],
                                                          "prechecks": {refs[0]: retry["prechecks"][refs[0]]}}).code,
                             "RETRY_NOT_ALLOWED")
            self.register({**retry, "grid": refs[::-1]})

    def test_valid_retry_cannot_change_research_declarations_or_execution_inputs(self):
        body = self.migrated_body()
        other = self.world.publish("other root", parent=None)
        other_review = self.review_on(other["source"], OTHER_RUNTIME)
        with self.on_new_runtime():
            for field in ("prediction", "grid", "rationale", "comparison"):
                changed = copy.deepcopy(body)
                if field == "grid":
                    changed["grid"].append(other["candidate"])
                    changed["prechecks"][other["candidate"]] = other_review
                elif field == "prediction":
                    changed[field]["outcomes"]["loss"] += " and reconsider"
                elif field == "rationale":
                    changed[field]["local"] += " a different question"
                else:
                    changed[field] = dict(DESIGN)
                with self.subTest(field=field):  # a root (no control) declares no comparison design at all
                    self.assertEqual(refused(self.world.register, changed).code,
                                     "REGISTRATION_INVALID" if field == "comparison" else "RETRY_NOT_ALLOWED")

            def changed_account(identity, argv, inputs, *_):
                inspected = inspect_stand_in(identity, argv, inputs)
                inspected["effective_config"]["account"]["starting_balance_usdt"] = "200000"
                return inspected
            # Its precheck ran on the new account too, so the retry rule is what refuses it.
            account = {**ACCOUNT, "starting_balance_usdt": "200000"}
            ran = config(symbols=["AAAUSDT"], start="2026-01-05T00:00:00Z", trade_start="2026-01-06T00:00:00Z",
                         end="2026-01-08T00:00:00Z", account=account)
            reviewed = self.review_on(self.data, OTHER_RUNTIME, ran)
            with seams.use(inspect_runtime=changed_account):
                self.assertEqual(refused(self.world.register, {**body, "prechecks": {"rsi@1": reviewed}}).code,
                                 "RETRY_NOT_ALLOWED")
            export = self.world.market.export_catalogs

            def changed_export(*args, **kwargs):
                found = export(*args, **kwargs)
                bar_file = found["root"] / "AAAUSDT/bars.parquet"
                bar_file.write_bytes(bar_file.read_bytes() + b" changed data")
                return found
            with patch.object(self.world.market, "export_catalogs", changed_export):
                self.assertEqual(refused(self.world.register, body).code, "RETRY_NOT_ALLOWED")

    def test_a_rebuild_keeps_the_comparison_design(self):
        """A root declares no design, so its rebuild cannot test this clause of the runtime transition (#5183)."""
        execution = {column: "x" for column in register.EXECUTION_COLUMNS}
        prior = {"execution": {**execution, "image_digest": "old"}, "body": {}, "comparison": dict(DESIGN), "grid": [],
                 "control_trial_id": None}
        plan = {"body": {}, "comparison": dict(DESIGN), "points": [], "control_trial_id": None}
        rebuilt = {**execution, "image_digest": "new"}
        self.assertTrue(register._runtime_transition(None, plan, rebuilt, prior))
        self.assertFalse(register._runtime_transition(None, {**plan, "comparison": {**DESIGN, "minimum_effect": 0.5}}, rebuilt,
                                                      prior))

    def test_a_mismatching_explore_is_still_an_unregistered_exposure(self):
        self.reproduction({"fixture": "different"})
        body = self.migrated_body()
        seq = self.world.seq()
        with self.on_new_runtime():
            self.assertEqual(refused(self.world.register, body).code, "SOURCE_ALREADY_EXPOSED")
        self.assertEqual(self.world.seq(), seq)

    def test_an_uncited_old_precheck_remains_an_exposure(self):
        self.review_on(self.data, RUNTIME)
        body = self.migrated_body()
        with self.on_new_runtime():
            self.assertEqual(refused(self.world.register, body).code, "SOURCE_ALREADY_EXPOSED")

    def test_only_a_repeat_on_another_image_and_one_failed_on_activity_are_no_exposure(self):
        """Each case: the earlier trials (options, sealed, the review's items: None for no review, a list for some
        written after the cited precheck, a tuple for some of the first trial written now), the refusal and, if not 2,
        the days of the cited precheck on the new image.
        #6446: the same precheck on another image. #6448: one more after a review that failed on activity alone."""
        lifecycle = "lifecycle-" + MARKET_DAY
        product_bundle(self.world.conn, lifecycle, {"lifecycle.json": b"{}"}, kind="lifecycle")
        same, quiet = {"fingerprint": {"fills": {"rows": 3}}}, {"fingerprint": {name: {"rows": 0, "sha256": "0" * 64}
                                                                                for name in ("fills", "positions")}}
        old, new, other = {"runtime": RUNTIME}, {"runtime": OTHER_RUNTIME}, config(
            symbols=["AAAUSDT"], start="2026-01-05T00:00:00Z", trade_start="2026-01-06T00:00:00Z",
            end="2026-01-08T00:00:00Z", account={**ACCOUNT, "starting_balance_usdt": "200000"})
        never = {"activity": {"status": "unresolved", "note": "one order path never ran"}}
        outside = {"symbols": ["CCCUSDT"]}
        exposed, failed = "SOURCE_ALREADY_EXPOSED", "SOURCE_PRECHECK_FAILED"

        traded = {"fingerprint": {"fills": {"rows": 3}}}

        def at(image, days, items=never, **options):
            return {**image, "days": days, **options}, traded, items
        cases = {"on another image": ([(old, {})], None),
                 "after one that sealed no result": ([(old, quiet), (old, {})], None),
                 "exported in other bytes": ([({**old, "identity_overrides": {"export_content_sha256": "d" * 64}}, {})], None),
                 "with its verified reproduction": ([(old, same), ({**old, "purpose": "explore"}, same)], None),
                 "twice on the old image": ([(old, {}), (old, {})], "SOURCE_ALREADY_EXPOSED"),
                 "again on the new image": ([(new, {})], "SOURCE_ALREADY_EXPOSED"),
                 "on both images, then again on the new one": ([(old, {}), (new, {})], "SOURCE_ALREADY_EXPOSED"),
                 "in another window": ([({**old, "days": 3}, {})], "SOURCE_ALREADY_EXPOSED"),
                 "on another market day": ([({**old, "identity_overrides": {"market_day": "2026-03-02"}}, {})],
                                           "SOURCE_ALREADY_EXPOSED"),
                 "under another universe rule": ([({**old, "identity_overrides": {"universe_rule": "other-v1"}}, {})],
                                                 "SOURCE_ALREADY_EXPOSED"),
                 "with another lifecycle bundle": ([({**old, "identity_overrides": {"lifecycle_bundle": lifecycle}}, {})],
                                                   "SOURCE_ALREADY_EXPOSED"),
                 "on another contract": ([({**old, "identity_overrides": {"symbols": ["BBBUSDT"]}}, {})],
                                         "SOURCE_ALREADY_EXPOSED"),
                 "in another configuration": ([({**old, "effective_config": other}, {})], "SOURCE_ALREADY_EXPOSED"),
                 "once more": ([at(new, 3)], None, 7),
                 "once more on another contract": ([at(new, 3, identity_overrides={"symbols": ["BBBUSDT"]})], None),
                 "a third time": ([at(new, 3), at(new, 4)], exposed),
                 "a third time, one on a contract it does not register": ([at(new, 3, identity_overrides=outside), at(new, 4)],
                                                                          exposed),
                 "a third time, the second on such a contract": ([at(new, 3), at(new, 4, identity_overrides=outside)],
                                                                 exposed),
                 "once more after a reproduction came before the review": (
                     [at(new, 3, None), at(new, 3, (never,), purpose="explore")], None),
                 "a third time after passing on such a contract": ([at(new, 3, {}, identity_overrides=outside), at(new, 4)],
                                                                   exposed),
                 "a third time after passing": ([at(new, 3), at(new, 4, {})], exposed),
                 "once more for eight days": ([at(new, 3)], exposed, 8),
                 "once more after eight days": ([at(new, 8)], exposed),
                 "again after passing": ([at(new, 3, {})], exposed),
                 "again before the failed review": ([at(new, 3, [never])], exposed),
                 "again before a second reviewer failed it": ([at(new, 3, [{}, never])], exposed),
                 "once more on another market day": ([at(new, 3, identity_overrides={"market_day": "2026-03-02"})], exposed),
                 "after a causal failure": ([at(new, 3, {**never, "causal": {"status": "failed", "note": "next close"}})],
                                            failed),
                 "after activity off the signal": ([at(new, 3, {"activity": {"status": "failed", "note": "off"}})], failed),
                 "once more on the new image": ([at(old, 3)], None),
                 "once more, then both on the new image": ([at(old, 3), at(old, 2, {})], None),
                 "a third window on the new image": ([at(old, 3), at(old, 4, {})], exposed),
                 "a third time on the new image": ([at(old, 3), at(old, 2)], exposed),
                 "the failure repeated on the new image": ([at(old, 3), at(new, 3)], exposed),
                 "a failure after a pass": ([at(old, 2, {}), at(old, 3)], exposed)}

        def seal(data, options, sealed):
            trial_id = self.world.open_precheck(data, **options)
            capture(self.world.conn, trial_id, data, purpose=options.get("purpose", "precheck"), **sealed)
            return trial_id

        def review(trial_id, items):
            return precheck.record_review(self.world.profile, self.world.review_body(
                trial_id, "failed" if items else "passed", **items), "reviewer-b")["review_id"]
        for label, (earlier, code, *days) in cases.items():
            published = self.world.publish(label, parent=None)
            data, late, ran = published["source"], [], []
            for options, sealed, *items in earlier:
                ran.append(seal(data, options, sealed))
                for item in items:
                    late += [(ran[-1], again) for again in item] if isinstance(item, list) else []
                    for now in item if isinstance(item, tuple) else [item] if isinstance(item, dict) else []:
                        review(ran[0] if isinstance(item, tuple) else ran[-1], now)
            options, sealed, items = at(new, *(days or [2]), {})
            cited = review(seal(data, options, sealed), items)
            for trial_id, items in late:
                review(trial_id, items)
            ref, outcome = published["candidate"], None
            with self.subTest(label=label), self.on_new_runtime():
                try:
                    self.world.register(self.world.body([ref], {ref: cited}))
                except Refusal as exc:
                    outcome = exc.code
                self.assertEqual(outcome, code)
            if label == "once more, then both on the new image":
                with self.subTest(label="a later precheck on another contract"), self.on_new_runtime():
                    stored, bound = self.world.body([ref], {ref: cited}), []
                    try:
                        first = self.register(stored)
                        seal(data, *at(new, 5, identity_overrides=outside)[:2])
                        bound.append(self.world.research_trial(first, data, runtime=OTHER_RUNTIME))
                        self.world.seal_run(bound[0], "invalid")
                        self.world.judge("interpretation", subjects=[{"role": "about", "registration_id": first}])
                        again = self.register({**stored, "retry_of": first})
                        bound.append(self.world.research_trial(again, data, runtime=OTHER_RUNTIME))
                    except Refusal as exc:
                        bound.append(exc.code)
                    self.assertNotIn("SOURCE_ALREADY_EXPOSED", bound)
                    self.assertEqual(len(bound), 2)

    def test_a_copy_registered_before_the_code_rule_still_runs_and_is_retried(self):
        """#6448: its original's earlier trials do not count against a source once it is registered; they do against a
        new copy, and a copy tried after the registration counts against both the run and the retry."""
        data = self.data + b"# the same code\n"
        ref = strategies.publish_candidate(self.world.profile, data, "rsi", "Fixture", "a copy")["candidate"]
        body = self.world.body([ref], {ref: self.review_on(data, RUNTIME)}, comparison=None)
        self.assertEqual(refused(self.world.register, body).code, "SOURCE_ALREADY_EXPOSED")
        with patch.object(precheck, "tried_sources", lambda conn, since=None: set()):
            stored = self.register(body)
            second = data + b"# registered later\n"
            other = strategies.publish_candidate(self.world.profile, second, "rsi", "Fixture", "another")["candidate"]
            self.register(self.world.body([other], {other: self.review_on(second, RUNTIME)}, comparison=None))
        self.assertTrue(self.world.register(body)["replayed"])
        capture(self.world.conn, self.world.open_precheck(self.data, days=4), self.data, fingerprint={
            name: {"rows": 0, "sha256": "0" * 64} for name in ("fills", "positions")})  # it showed nothing
        self.world.seal_run(self.world.research_trial(stored, data), "invalid")
        self.world.judge("interpretation", subjects=[{"role": "about", "registration_id": stored}])
        retry = {**body, "retry_of": stored}
        again = self.register(retry)
        late = data + b"# seen after the registration\n"
        strategies.publish_candidate(self.world.profile, late, "rsi", "Fixture", "a late copy")
        capture(self.world.conn, self.world.open_precheck(late, days=3), late)
        self.assertEqual(refused(self.world.research_trial, again, data).code, "SOURCE_ALREADY_EXPOSED")
        self.assertEqual(refused(self.world.register, {
            **retry, "rationale": {**body["rationale"], "local": "said again"}}).code, "SOURCE_ALREADY_EXPOSED")

    def test_a_copy_is_judged_by_the_prechecks_of_its_original(self):
        """#6448: the original's one more precheck is the copy's; one that traded nothing exposes neither."""
        exposed, outside = "SOURCE_ALREADY_EXPOSED", {"symbols": ["CCCUSDT"]}
        for label, (earlier, code) in {"one failed": ([(3, 3, {})], None), "two failed": ([(3, 3, {}), (4, 3, {})], exposed),
                                       "one failed, one on another contract": ([(3, 3, {}), (4, 3, outside)], exposed),
                                       "one traded nothing, one failed": ([(3, 0, {}), (4, 3, {})], None)}.items():
            published = self.world.publish(label, parent=None)
            for days, fills, identity in earlier:
                trial_id = self.world.open_precheck(published["source"], identity, days=days)
                capture(self.world.conn, trial_id, published["source"], fingerprint={
                    name: {"rows": fills, "sha256": "0" * 64} for name in ("fills", "positions")})
                precheck.record_review(self.world.profile, self.world.review_body(trial_id, "failed", activity={
                    "status": "unresolved", "note": "one order path never ran"}), "reviewer-b")
            data = published["source"] + b"# the same code\n"
            ref = strategies.publish_candidate(self.world.profile, data, "rsi", "Fixture", "a copy")["candidate"]
            review = self.world.prechecked(data, fingerprint={"fills": {"rows": 3}})
            with self.subTest(label):
                try:
                    outcome = self.world.register(self.world.body([ref], {ref: review})) and None
                except Refusal as exc:
                    outcome = exc.code
                self.assertEqual(outcome, code)

    def test_a_run_whose_move_to_the_new_image_changed_its_result_is_rebuilt_there(self):
        """#6446: the trial the move wrote repeats the run it moved; a second one counts."""
        self.reproduction({"fixture": "different"}, runtime=OTHER_RUNTIME)
        body = self.migrated_body()
        with self.on_new_runtime():
            new = self.register(body)
            self.world.seal_run(self.world.research_trial(new, self.data, runtime=OTHER_RUNTIME), "invalid")
            self.world.judge("interpretation", subjects=[{"role": "about", "registration_id": new}])
            again = {**body, "retry_of": new}
            self.assertFalse(self.world.register(again)["replayed"], "the retry of the rebuild passes the move too")
            self.reproduction({"fixture": "third"}, runtime=OTHER_RUNTIME)
            self.assertEqual(refused(self.world.register, {**again, "prechecks": {"rsi@1": self.review_on(
                self.data, OTHER_RUNTIME)}}).code, "SOURCE_ALREADY_EXPOSED")

    def test_an_attempt_that_sealed_no_valid_result_excuses_no_full_window_repeat(self):
        """#6446: the repeat on the new image would show the researcher the result the attempt never gave."""
        for status in (None, "invalid"):
            published = self.world.publish(f"attempt {status}", parent=None)
            data, ref = published["source"], published["candidate"]
            body = self.world.body([ref], {ref: self.review_on(data, RUNTIME)})
            old = self.register(body)
            trial_id = self.world.research_trial(old, data)
            capture(self.world.conn, trial_id, data, purpose="research", outcome="completed" if status else "interrupted")
            if status:
                self.world.seal_run(trial_id, status)
                self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": trial_id}])
            body = {**body, "retry_of": old, "prechecks": {ref: self.review_on(data, OTHER_RUNTIME)}}
            explored = trials.open_trial(self.world.conn, "explore", sha(data), OTHER_RUNTIME, self.world.receipt(old),
                                         LINE_WINDOW, self.world.start(data))["trial_id"]
            with self.subTest(status=status), self.on_new_runtime():
                exc = refused(self.world.register, body)
                self.assertEqual(exc.code, "SOURCE_ALREADY_EXPOSED")
                self.assertIn(f"trial {explored} ", exc.message)

    def exposed(self):
        body = self.migrated_body()
        with self.on_new_runtime():
            exc = refused(self.world.register, body)
        self.assertEqual((exc.code, exc.missing), ("SOURCE_ALREADY_EXPOSED", ("rsi@1",)))

    def test_a_reproduction_with_another_configuration_is_an_exposure(self):
        self.reproduction({"fixture": "same"}, effective=config(account={**ACCOUNT, "starting_balance_usdt": "200000"}))
        self.exposed()

    def test_a_reproduction_without_a_completed_fingerprint_is_an_exposure(self):
        self.reproduction(None)
        self.exposed()
        original, later = (self.world.open_precheck(self.data, purpose=purpose) for purpose in ("precheck", "explore"))
        for trial_id, purpose in ((original, "precheck"), (later, "explore")):
            capture(self.world.conn, trial_id, self.data, purpose=purpose)
        self.assertFalse(reproduction.matches(self.world.conn, later, original), "two missing fingerprints are not equal")

    def test_a_reproduction_of_a_chain_run_does_not_count_on_the_same_image(self):
        """Condition (4), relaxation 2: a verified reproduction of a trial the retry chain consumed is
        not counted whether or not the retry changes the image."""
        self.world.qualification.unavailable.add(self.old_run)  # a same-image retry needs no economic evidence
        self.reproduction({"fixture": "same"})
        self.assertFalse(self.world.register({**self.body, "retry_of": self.old})["replayed"])

    def test_invalid_child_retries_against_the_new_control_only(self):
        child = self.world.publish("child")
        old_review = self.review_on(child["source"], RUNTIME)
        original = self.world.body([child["candidate"]], {child["candidate"]: old_review},
                                   control_trial_id=self.old_run, duties=["G3"])
        child_old = self.register(original)
        failed = self.world.research_trial(child_old, child["source"])
        self.world.seal_run(failed, "invalid")
        self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": failed}])
        baseline = self.migrated_body()
        child_review = self.review_on(child["source"], OTHER_RUNTIME)
        with self.on_new_runtime():
            new = self.register(baseline)
            rebuilt = self.world.research_trial(new, self.data, runtime=OTHER_RUNTIME)
            rebuilt_run = self.world.seal_run(rebuilt)
            self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": rebuilt}])
            retry = {**original, "retry_of": child_old, "prechecks": {child["candidate"]: child_review}}
            exports = self.world.market.exports
            exc = refused(self.world.register, retry)
            self.assertEqual((exc.code, exc.missing), ("COMPARABILITY_MISMATCH", ("image_digest",)))
            self.assertEqual(self.world.market.exports, exports, "known before the export (#6824)")
            self.assertIn("`--klines`", str(exc))
            late = ["2026-01-02T00:00:00Z" if item == "2026-01-01T00:00:00Z" else item for item in RUNNER_ARGV]
            self.assertEqual(refused(self.world.register, retry, runner_argv=late).code, "WINDOW_MISMATCH",
                             "a wrong window is told as such, not as the control's difference")
            self.assertIn("`replay reproduce --trial-id", " ".join(exc.next_actions), "#6451: what moves the control")
            child_new = self.register({**retry, "control_trial_id": rebuilt_run})
            self.world.research_trial(child_new, child["source"], runtime=OTHER_RUNTIME)
        self.assertEqual(self.world.conn.one("SELECT status FROM run WHERE trial_id = %s", (failed,))["status"],
                         "invalid")

    def test_successful_derived_rebuild_requires_the_equivalent_control_source(self):
        child = self.world.publish("valid child")
        review = self.review_on(child["source"], RUNTIME)
        original = self.world.body([child["candidate"]], {child["candidate"]: review},
                                   control_trial_id=self.old_run, duties=["G3"])
        child_old = self.register(original)
        old = self.world.research_trial(child_old, child["source"])
        self.world.seal_run(old)
        self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": old}])
        baseline = self.migrated_body()
        new_review = self.review_on(child["source"], OTHER_RUNTIME)
        other = self.world.publish("other root", parent=None)
        other_review = self.review_on(other["source"], OTHER_RUNTIME)
        with self.on_new_runtime():
            new = self.register(baseline)
            new_trial = self.world.research_trial(new, self.data, runtime=OTHER_RUNTIME)
            new_run = self.world.seal_run(new_trial)
            self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": new_trial}])
            unrelated_registration = self.register(self.world.body([other["candidate"]],
                                                                   {other["candidate"]: other_review}, comparison=None))
            unrelated = self.world.research_trial(unrelated_registration, other["source"], runtime=OTHER_RUNTIME)
            unrelated_run = self.world.seal_run(unrelated)
            self.world.judge("interpretation", subjects=[{"role": "about", "trial_id": unrelated}])
            retry = {**original, "retry_of": child_old, "prechecks": {child["candidate"]: new_review}}
            self.assertEqual(refused(self.world.register, {**retry, "control_trial_id": unrelated_run}).code,
                             "RETRY_NOT_ALLOWED")
            self.register({**retry, "control_trial_id": new_run})
