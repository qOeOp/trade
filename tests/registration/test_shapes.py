"""Registration shapes decided without a ledger: the body schema, the comparison design, and
comparability of execution identities."""

from __future__ import annotations

import copy
import json
from datetime import datetime
from pathlib import Path
import unittest
from unittest.mock import patch

import jsonschema

from ledger import strategies, trials
from shared.errors import Refusal
from registration import comparability, duties, register
from tests.registration.world import DESIGN, config
from tests.helpers import refused

ROOT = Path(__file__).resolve().parents[2]


class TemplateTests(unittest.TestCase):
    def test_research_rounds_registration_templates_fill_into_bodies_the_schema_takes(self):
        validator = jsonschema.Draft202012Validator(register.plan_schema())
        for name in ("registration-root.json", "registration-derived.json"):
            body = json.loads((ROOT / ".agents/skills/research-round/templates" / name).read_text())
            self.assertEqual([error.message for error in validator.iter_errors(body)],
                             ["0 is less than the minimum of 1"] * len(body["prechecks"]), name)
            body["prechecks"] = {candidate: 1 for candidate in body["prechecks"]}
            self.assertEqual(list(validator.iter_errors(body)), [], name)


class DesignTests(unittest.TestCase):
    def test_a_declared_design_has_exactly_eight_fields_in_range(self):
        register.validate_design(DESIGN)
        register.validate_design({**DESIGN, "alpha": 0.4999, "minimum_effect": 0, "seed": 0})
        cases = [None, {**DESIGN, "extra": 1}, {k: v for k, v in DESIGN.items() if k != "seed"},
                 {**DESIGN, "method": "t-test"}, {**DESIGN, "block_days": 0}, {**DESIGN, "resamples": 998},
                 {**DESIGN, "inner_resamples": 98}, {**DESIGN, "seed": -1}, {**DESIGN, "seed": 1.0},
                 {**DESIGN, "block_days": True}, {**DESIGN, "alpha": 0}, {**DESIGN, "alpha": 0.5},
                 {**DESIGN, "alpha": float("nan")}, {**DESIGN, "alpha": "0.05"},
                 {**DESIGN, "minimum_effect": -0.01}, {**DESIGN, "minimum_effect": float("inf")},
                 {**DESIGN, "design_reason": "  "}, {**DESIGN, "design_reason": "x" * (register.TEXT_LIMIT + 1)}]
        for case in cases:
            with self.subTest(case=case):
                self.assertEqual(refused(register.validate_design, case).code, "REGISTRATION_INVALID")


class CatalogueTests(unittest.TestCase):
    def test_every_duty_has_a_slice_that_measures_it(self):
        linked = {duty for item in duties.measure_catalogue()["slices"] for duty in item["duties"]}
        self.assertEqual(linked, strategies.DUTIES)

    def test_the_changed_duties_are_the_header_lines_that_differ(self):
        """Only the module docstring's duty lines count, as written in any language; a removed line is a change."""
        parent = ('"""Root.\n\nE1 风险与数量：采用 | 权益的 2% | 实现者\nF3 Stop: adopted | 2 ATR | source\n'
                  'G3 Impact: default | no cap | implementer\n"""\n# F3 Stop: moved\nX = 1\n')
        cases = {
            "unchanged but the code": (parent.replace("X = 1", "X = 2"), []),
            "one line": (parent.replace("2 ATR", "3 ATR"), ["F3"]),
            "another language's line": (parent.replace("2%", "3%"), ["E1"]),
            "a removed and an added line": (parent.replace("G3 Impact", "H2 Margin"), ["G3", "H2"]),
            "no header": ("X = 1\n", ["E1", "F3", "G3"]),
        }
        for label, (child, changed) in cases.items():
            with self.subTest(label=label):
                self.assertEqual(duties.header_changes(parent.encode(), child.encode()), changed)


class StoredOrderTests(unittest.TestCase):
    def test_a_body_stored_with_its_writers_order_of_changed_duties_keeps_it(self):
        """Bodies stored before the changed duties were derived list them as written: binding or rebuilding one
        compares it with itself as stored (ceremony audit B1)."""
        from tests.registration.world import OUTCOMES
        parent = {"strategy_id": "s", "revision": 1,
                  "source": b'"""Root.\n\nF3 Stop: adopted | 2 ATR | source\nG3 Impact: default | no cap | implementer\n"""\nX = 1\n'}
        child = parent["source"].replace(b"2 ATR", b"3 ATR").replace(b"no cap", b"1% cap")
        for root, written, kept in ((False, ["G3", "F3"], ["G3", "F3"]), (False, ["G3"], ["F3", "G3"]),
                                    (False, None, ["F3", "G3"]), (True, None, [])):
            body = {"prediction": {"mechanism": [], "outcomes": dict(OUTCOMES)}, "conditions": "all",
                    "rationale": {"external": "", "local": "l", "conjecture": "c"}, "sources": []}
            if written is not None:
                body["changed_duties"] = list(written)
            body["prediction"]["mechanism"] = [{"slice": "capital_scaled", "measure": "unit_return", "direction": "up",
                                                "duty": "G3", "reason": "r"}]
            plan = {"body": body, "control_trial_id": None, "comparison": None, "retry_of": None, "grid": ["s@2"],
                    "prechecks": {"s@2": 1}}
            with self.subTest(root=root, written=written), \
                    patch.object(register, "_check_grid", return_value=([], None if root else parent, {"s@2": child})), \
                    patch.object(register, "_check_retry_of"):
                register._check_plan(None, plan)
                self.assertEqual(body["changed_duties"], kept)
        prior = {"execution": {"image_digest": "sha256:old"}, "body": {**body, "changed_duties": ["G3", "F3"]},
                 "comparison": None, "grid": [{"candidate": "s@2"}], "control_trial_id": None}
        rebuild = {**plan, "body": {**body, "changed_duties": ["F3", "G3"]}, "points": [{"candidate": "s@2"}]}
        self.assertTrue(register._runtime_transition(None, rebuild, {"image_digest": "sha256:new"}, prior, True),
                        "a new body rebuilds an old one stored in its writer's order")


class SchemaTests(unittest.TestCase):
    def body(self) -> dict:
        from tests.registration.world import OUTCOMES
        return {"prediction": {"mechanism": [], "outcomes": dict(OUTCOMES)},
                "control_trial_id": None, "rationale": {"external": "", "local": "", "conjecture": "a guess"},
                "sources": [], "comparison": dict(DESIGN), "grid": ["rsi@1"], "prechecks": {"rsi@1": 1},
                "conditions": "all"}

    def refusal(self, body) -> Refusal:
        caught = refused(register._check_shape, body)
        self.assertEqual(caught.code, "REGISTRATION_INVALID")
        return caught

    def test_a_missing_field_is_named_and_its_description_quoted(self):
        register._check_shape(self.body())
        register._check_shape({**self.body(), "retry_of": 1})
        body = self.body()
        del body["prediction"]
        refused = self.refusal(body)
        self.assertEqual(refused.missing, ("prediction",))
        self.assertIn(register.plan_schema()["properties"]["prediction"]["description"], refused.message)
        refused = self.refusal({**self.body(), "notes": "x"})
        self.assertEqual(refused.missing, ("notes",))

    def test_parent_change_changed_duties_and_window_are_never_written(self):
        """The grid candidates give the parent, the change and its changed duties, the line the window: a body naming
        them is refused."""
        for field, value in (("parent", "rsi@1"), ("change", None), ("changed_duties", ["G3"]),
                             ("window", {"trade_start": "2026-01-01"})):
            with self.subTest(field=field):
                self.assertEqual(self.refusal({**self.body(), field: value}).missing, (field,))

    def test_nested_shapes_are_refused_with_the_field_description(self):
        mutations = [
            lambda b: b["prediction"]["mechanism"].append({"slice": None, "measure": None, "direction": "sideways",
                                                           "duty": "G3", "reason": "r"}),
            lambda b: b["prediction"]["outcomes"].pop("invalid"),
            lambda b: b["prediction"]["outcomes"].update(loss=" "),
            lambda b: b.update(grid=[]),
            lambda b: b.update(grid=[f"rsi@{n}" for n in range(1, 7)]),
            lambda b: b.update(grid=["rsi"]),
            lambda b: b.update(grid=[{"candidate": "rsi@1", "params": {}}]),
            lambda b: b.update(control_trial_id=0),
            lambda b: b.update(rationale={"external": "", "local": "", "conjecture": ""}),
            lambda b: b.update(conditions=""),
            lambda b: b.update(prechecks={"rsi@1": "bad name"}),
            lambda b: b.update(prechecks={"rsi@1": 0}),
            lambda b: b.update(retry_of=0),
        ]
        for mutate in mutations:
            body = copy.deepcopy(self.body())
            mutate(body)
            with self.subTest(body=body):
                refused = self.refusal(body)
                field = refused.missing[0]
                self.assertIn(register.plan_schema()["properties"][field]["description"], refused.message)
        self.assertEqual(self.refusal(["not", "an", "object"]).code, "REGISTRATION_INVALID")
        self.assertEqual(self.refusal({**self.body(), "conditions": float("nan")}).code, "REGISTRATION_INVALID")


DIGEST = "sha256:" + "b" * 64


class ComparabilityTests(unittest.TestCase):
    def identity(self, **overrides) -> dict:
        return {"image_digest": DIGEST, "comparable_config_sha256": trials.comparable_config_sha256(config()),
                "export_sha256": "e" * 64, "input_start": datetime(2025, 12, 31),
                "trade_start": datetime(2026, 1, 1), "trade_end": datetime(2026, 2, 1), **overrides}

    def test_the_comparable_configuration_holds_what_a_replay_reads_beside_the_trial_columns(self):
        """Host locations, what the export content covers, and the window and instruments the trial row holds
        are set aside; anything else in the configuration makes it another one."""
        key = trials.comparable_config_sha256(config(root="/tmp/a"))
        self.assertEqual(key, trials.comparable_config_sha256(config(root="/var/b")))
        self.assertEqual(key, trials.comparable_config_sha256({**config(), "market_day": "n" * 32,
                                                               "universe_sha256": "f" * 64}))
        self.assertEqual(key, trials.comparable_config_sha256(config(
            symbols=["AAAUSDT"], start="2026-01-05T00:00:00Z", trade_start="2026-01-06T00:00:00Z",
            end="2026-01-08T00:00:00Z")))
        self.assertNotEqual(key, trials.comparable_config_sha256(config(account={"balance_usdt": "1"})))
        self.assertNotEqual(key, trials.comparable_config_sha256({**config(), "execution_bar_minutes": 5}))
        self.assertNotIn("market_root", trials.config_key(config()))

    def test_malformed_configurations_are_refused_not_compared(self):
        for value in (None, [], {k: v for k, v in config().items() if k != "account"}):
            with self.subTest(value=value):
                self.assertEqual(refused(trials.comparable_config_sha256, value).code, "IDENTITY_MALFORMED")

    def test_the_execution_environment_makes_runs_incomparable(self):
        """Same image, inputs and window: a bar-environment run and a quote-environment run differ in the effective
        configuration's account, so they are never compared as the same conditions."""
        from engine.config import execution_account

        def under(*environment) -> dict:
            return self.identity(comparable_config_sha256=trials.comparable_config_sha256(
                config(account=execution_account(*environment))))
        bars, quotes, other_rates = under("bars", None), under("quotes", ("0.05", "0.025")), \
            under("quotes", ("0.05", "0.02"))
        run = {"trial_id": 1, "status": "passed", "purpose": "research", **bars}
        comparability.check_comparable(run, bars)
        caught = refused(comparability.check_comparable, run, quotes)
        self.assertEqual((caught.code, caught.missing),
                         ("COMPARABILITY_MISMATCH", ("comparable_config_sha256",)))
        self.assertEqual(refused(comparability.check_comparable, {**run, **quotes}, other_rates).code,
                         "COMPARABILITY_MISMATCH")

    def test_check_comparable_names_every_conflict(self):
        execution = self.identity()
        run = {"trial_id": 1, "status": "passed", "purpose": "research", **execution}
        comparability.check_comparable(run, execution)
        for changed in ({"status": "invalid"}, {"status": None}, {"purpose": "explore"}, {"purpose": "precheck"},
                        {"purpose": "history"}):
            with self.subTest(changed=changed):
                self.assertEqual(refused(comparability.check_comparable, {**run, **changed}, execution).code,
                                 "RUN_NOT_PASSED")
        other = self.identity(image_digest="sha256:" + "c" * 64, comparable_config_sha256="0" * 64,
                              export_sha256="f" * 64, trade_start=datetime(2026, 1, 2))
        caught = refused(comparability.check_comparable, {**run, **other}, execution)
        self.assertEqual((caught.code, caught.missing),
                         ("COMPARABILITY_MISMATCH", ("image_digest", "comparable_config_sha256", "export_sha256",
                                                     "trade_start")))
        comparability.check_comparable({**run, **other, "reproductions": [self.identity()]}, execution)
        caught = refused(comparability.check_comparable,
                         {**run, "export_sha256": other["export_sha256"],
                          "reproductions": [{**execution, "image_digest": other["image_digest"]}]}, execution)
        self.assertEqual(caught.code, "COMPARABILITY_MISMATCH",
                         "one identity must hold all: the image of one and the inputs of another never ran")
        self.assertEqual(refused(comparability.check_comparable, {**run, "image_digest": None},
                              {**execution, "image_digest": None}).code, "COMPARABILITY_MISMATCH",
                         "a missing image digest is never equal")
