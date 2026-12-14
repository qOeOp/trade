"""If these fail, research graphs no longer check their contract, place versions by research
progress, serve a current page, or report the differences between a ledger and a session graph."""

import copy
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from research_graph import contract, layout
from research_graph import render as render_web

ROOT = Path(__file__).resolve().parents[2]

GRAPH = {
    "format": "research-graph@4", "source": "ledger",
    "scope": {"start": "2026-01-01T10:00:00Z"},
    "line": {"name": "research-line-20260101-x", "start": "root@1", "window": ["2025-01-01", "2026-01-01"],
             "targets": {"max_drawdown": 0.15, "annual_return": 0.2}},
    "candidates": [
        {"id": "root@1", "parent": None, "created_at": "2026-01-01T09:00:00", "source": "class Root:\n    pass\n",
         "trials": [{"trial_id": 1, "purpose": "precheck"},
                    {"trial_id": 2, "purpose": "research", "annual_return": 0.1, "max_drawdown": 0.2, "eligible": False,
                     "ineligible_reason": "SOURCE_REVIEW_FAILED", "at": "2026-01-01T09:30:00"}]},
        {"id": "a@1", "parent": "root@1", "created_at": "2026-01-01T11:00:00", "source": "class A:\n    pass\n",
         "predictions": [{"measure": "m", "direction": "up", "outcome": "held"}],
         "trials": [{"trial_id": 3, "purpose": "precheck"},
                    {"trial_id": 4, "purpose": "research", "annual_return": 0.25, "max_drawdown": 0.1, "eligible": True,
                     "at": "2026-01-01T11:30:00"}], "status": "recommended"},
        {"id": "b@1", "parent": "a@1", "created_at": "2026-01-01T12:00:00",
         "predictions": [{"measure": "m", "direction": "up", "outcome": "held"},
                         {"measure": "n", "direction": "down", "outcome": "failed"}],
         "trials": [{"trial_id": 5, "purpose": "research", "annual_return": 0.18, "max_drawdown": 0.09, "eligible": True,
                     "at": "2026-01-01T12:30:00"}]},
    ],
    "events": [{"at": "2026-01-01T11:45:00Z", "kind": "recommendation", "ref": "judgment 7", "recommends": "a@1"},
               {"at": "2026-01-01T12:10:00Z", "kind": "line_change", "text": "line selected"}],
    "gaps": [],
}


class ContractTests(unittest.TestCase):
    def test_a_graph_breaking_the_contract_is_reported(self):
        self.assertEqual(contract.check_graph(GRAPH), [])
        broken = copy.deepcopy(GRAPH)
        broken["candidates"][1]["parent"] = "ROOT"
        broken["candidates"][2]["trials"][0]["purpose"] = "rerun"
        found = contract.check_graph(broken)
        self.assertTrue(any("purpose" in p for p in found), found)
        broken["candidates"][2]["trials"][0]["purpose"] = "research"
        self.assertEqual(contract.check_graph(broken), ["$.candidates[1].parent: unknown candidate ROOT"])

    def test_every_purpose_a_trial_has_is_one_the_graph_admits(self):
        from ledger.trials import PURPOSES
        for purpose in PURPOSES:
            graph = copy.deepcopy(GRAPH)
            graph["candidates"][2]["trials"][0]["purpose"] = purpose
            with self.subTest(purpose=purpose):
                self.assertEqual(contract.check_graph(graph), [])


class LayoutTests(unittest.TestCase):
    def test_versions_sit_at_their_first_research_run_in_lineage_rows(self):
        view = layout.build_view(GRAPH)
        widgets = {w["type"]: w for w in view["widgets"]}
        self.assertEqual(list(widgets), ["summary", "lineage", "progress", "scatter", "table", "notes", "candidate-detail", "sources"])
        tree = widgets["lineage"]
        nodes = {n["id"]: n for n in tree["nodes"]}
        self.assertEqual([n["trials"] for n in tree["nodes"]][-1], [5], "the palette finds a version by its trial")
        self.assertEqual([r["id"] for r in tree["rows"]], ["root@1", "a@1", "b@1"])
        self.assertEqual((nodes["root@1"]["x"], nodes["a@1"]["x"], nodes["b@1"]["x"]), (2.0, 4.0, 5.0),
                         "a version sits at its first research run, over its bar")
        self.assertEqual({i: n["status"] for i, n in nodes.items()},
                         {"root@1": "masked", "a@1": "recommended", "b@1": "below_targets"})
        self.assertEqual((nodes["a@1"]["prediction"], nodes["b@1"]["prediction"], nodes["root@1"]["prediction"]),
                         ("held", "mixed", "none"))
        self.assertEqual(nodes["b@1"]["failed_predictions"], ["n"], "a mixed mark names the prediction that failed")
        self.assertEqual({r["id"]: r["failed_predictions"] for r in widgets["table"]["rows"]},
                         {"root@1": [], "a@1": [], "b@1": ["n"]})
        segment, = tree["trail"]
        self.assertEqual(segment["candidate"], "a@1")
        self.assertEqual(segment["x0"], 4.5, "a timed event sits halfway through the gap after its last trial")
        self.assertEqual([(t["trial_id"], t["candidate"]) for t in tree["trials"]],
                         [(1, "root@1"), (2, "root@1"), (3, "a@1"), (4, "a@1"), (5, "b@1")])
        progress = widgets["progress"]
        self.assertEqual(progress["recommended"], ["a@1"])
        self.assertEqual(len(widgets["scatter"]["points"]), 3)
        self.assertEqual(widgets["candidate-detail"]["default"], "a@1")
        self.assertFalse(any("source" in c for c in widgets["candidate-detail"]["items"]), "the source travels once, in sources")
        self.assertEqual([(s["id"], s["parent"], s["source"]) for s in widgets["sources"]["items"]],
                         [("a@1", "root@1", "class A:\n    pass\n"), ("b@1", "a@1", None), ("root@1", None, "class Root:\n    pass\n")])
        self.assertEqual({r["id"]: (r["role"], r["runs"], r["annual_return"]) for r in widgets["table"]["rows"]},
                         {"root@1": (None, 1, 0.1), "a@1": ("recommended", 1, 0.25), "b@1": (None, 1, 0.18)})
        summary = widgets["summary"]
        self.assertEqual((summary["recommended"], summary["runs_since_recommendation_changed"], summary["masked_runs"]),
                         ("a@1", 1, 1), "one research run (trial 5) since a@1 became the recommendation")

    def test_a_version_meets_the_targets_only_within_the_drawdown_target(self):
        targets = GRAPH["line"]["targets"]
        marks = {drawdown: layout.status({"trials": [{"purpose": "research", "annual_return": 0.25, "max_drawdown": drawdown}]},
                                         targets) for drawdown in (0.1, 0.15, 0.25, None)}
        self.assertEqual(marks, {0.1: "meets_targets", 0.15: "meets_targets", 0.25: "below_targets", None: "undecided"},
                         "a run without its drawdown is not judged, as the closing history test judges none")

    def test_a_line_without_both_targets_judges_no_version(self):
        run = {"trials": [{"purpose": "research", "annual_return": 0.25, "max_drawdown": 0.1}]}
        self.assertEqual([layout.status(run, targets) for targets in
                          ({}, {"annual_return": 0.2}, {"max_drawdown": 0.15}, {"annual_return": 0.2, "max_drawdown": 0.15})],
                         ["undecided", "undecided", "undecided", "meets_targets"],
                         "the closing history test judges a segment on both targets or not at all")

    def test_a_recommendation_that_lost_its_evidence_is_shown_apart_from_its_eligibility(self):
        graph = copy.deepcopy(GRAPH)
        graph["candidates"][1]["trials"][1].update(eligible=False, ineligible_reason="SOURCE_REVIEW_FAILED")
        widgets = {w["type"]: w for w in layout.build_view(graph)["widgets"]}
        nodes = {n["id"]: n for n in widgets["lineage"]["nodes"]}
        self.assertEqual(nodes["a@1"]["status"], "masked", "CF-08: eligibility before the recommendation")
        summary = widgets["summary"]
        self.assertEqual((summary["recommended"], summary["status"]), ("a@1", "masked"),
                         "the latest recommendation still names it; its status says it is ineligible now")

    def test_an_open_or_killed_retry_leaves_a_version_its_last_run_readings(self):
        """#3681: a trial without a run has no reading and takes none away, as in the graph's own status (#3549)."""
        graph = copy.deepcopy(GRAPH)
        for c in graph["candidates"][1:]:
            for t in c["trials"]:
                t["status"] = None if t["purpose"] == "precheck" else "passed"
            c["trials"].append({"trial_id": c["trials"][-1]["trial_id"] + 10, "purpose": "research", "status": None,
                                "annual_return": None, "max_drawdown": None, "eligible": None})
        self.assertEqual(contract.check_graph(graph), [])
        before = {w["type"]: w for w in layout.build_view(GRAPH)["widgets"]}
        widgets = {w["type"]: w for w in layout.build_view(graph)["widgets"]}
        self.assertEqual([(n["status"], n["reading"]) for n in widgets["lineage"]["nodes"]],
                         [(n["status"], n["reading"]) for n in before["lineage"]["nodes"]])
        self.assertEqual(widgets["summary"]["reading"], before["summary"]["reading"])
        self.assertEqual([r["annual_return"] for r in widgets["table"]["rows"]], [0.1, 0.25, 0.18])

    def test_other_lines_trials_take_no_room_on_the_axis(self):
        graph = copy.deepcopy(GRAPH)
        numbers = iter([10, 20, 103, 140, 250])  # trials 1-5 renumbered as if other lines ran in between
        for c in graph["candidates"]:
            for t in c["trials"]:
                t["trial_id"] = next(numbers)
        widgets = {w["type"]: w for w in layout.build_view(graph)["widgets"]}
        tree = widgets["lineage"]
        self.assertEqual([n["x"] for n in tree["nodes"]], [2.0, 4.0, 5.0], "the line's 2nd, 4th and 5th trials")
        self.assertEqual([(t["trial_id"], t["x"]) for t in tree["trials"]], [(10, 1), (20, 2), (103, 3), (140, 4), (250, 5)])
        self.assertEqual([(p["trial_id"], p["x"]) for p in widgets["progress"]["points"]], [(20, 2), (140, 4), (250, 5)])
        self.assertEqual((tree["trail"][0]["x0"], tree["axis"]["max"]), (4.5, 6.0))
        self.assertEqual(widgets["summary"]["runs_since_recommendation_changed"], 1)

    def test_a_recommendation_that_names_no_version_retracts_the_one_before(self):
        graph = copy.deepcopy(GRAPH)
        graph["candidates"][1]["status"] = "superseded"
        graph["events"].append({"at": "2026-01-01T12:40:00Z", "kind": "recommendation", "ref": "judgment 9",
                                "recommends": None})
        self.assertEqual(contract.check_graph(graph), [])
        widgets = {w["type"]: w for w in layout.build_view(graph)["widgets"]}
        summary = widgets["summary"]
        self.assertEqual((summary["recommended"], summary["reading"], summary["status"], summary["recommendations"],
                          summary["recommendations_unchanged"], summary["runs_since_recommendation_changed"]),
                         (None, None, None, 2, 0, 0))
        self.assertEqual(widgets["lineage"]["trail"], [{"candidate": "a@1", "x0": 4.5, "judgments": [4.5]}],
                         "the version it was is still on the trail")
        self.assertEqual(widgets["candidate-detail"]["default"], "b@1", "#3865: without one, the latest research run's version")
        opened = copy.deepcopy(graph)
        opened["candidates"].append({"id": "c@1", "parent": "b@1", "created_at": "2026-01-01T13:00:00",
                                     "trials": [{"trial_id": 6, "purpose": "research", "status": None}]})
        self.assertEqual(next(w for w in layout.build_view(opened)["widgets"] if w["type"] == "candidate-detail")["default"],
                         "b@1", "a research trial still open or killed has no run")
        unrun = copy.deepcopy(graph)
        for c in unrun["candidates"]:
            c["trials"] = [t for t in c["trials"] if t["purpose"] != "research"]
        self.assertEqual(next(w for w in layout.build_view(unrun)["widgets"] if w["type"] == "candidate-detail")["default"],
                         "root@1", "with no research run, the first version")
        graph["events"].append({"at": "2026-01-01T12:50:00Z", "kind": "recommendation", "ref": "judgment 10",
                                "recommends": "a@1"})
        widgets = {w["type"]: w for w in layout.build_view(graph)["widgets"]}
        self.assertEqual([t["judgments"] for t in widgets["lineage"]["trail"]], [[4.5], [5.5]])
        summary = widgets["summary"]
        self.assertEqual((summary["recommended"], summary["recommendations"], summary["recommendations_unchanged"],
                          summary["runs_since_recommendation_changed"]), ("a@1", 3, 1, 0),
                         "named again, it holds from the judgment that named it again")

    def test_the_summary_keeps_the_line_own_runs_beside_the_trials_behind_them(self):
        graph = copy.deepcopy(GRAPH)
        graph["line"]["trial_counts"] = {"research_trials": 546, "all_purpose_trials": 1181}
        self.assertEqual(contract.check_graph(graph), [])
        summary = next(w for w in layout.build_view(graph)["widgets"] if w["type"] == "summary")
        self.assertEqual((summary["research_runs"], summary["trial_counts"]["research_trials"]), (3, 546))
        self.assertIsNone(next(w for w in layout.build_view(GRAPH)["widgets"] if w["type"] == "summary")["trial_counts"])

    def test_the_summary_names_the_latest_priority_the_axis_leaves_out(self):
        graph = copy.deepcopy(GRAPH)
        graph["events"][1:1] = [{"at": "2026-01-01T11:50:00Z", "kind": "priority", "ref": "judgment 8", "text": "first", "recommends": None},
                                {"at": "2026-01-01T12:05:00Z", "kind": "priority", "ref": "judgment 9", "text": "next: widen the stop", "recommends": None}]
        self.assertEqual(contract.check_graph(graph), [])
        summary = next(w for w in layout.build_view(graph)["widgets"] if w["type"] == "summary")
        self.assertEqual(summary["priority"], {"at": "2026-01-01T12:05:00Z", "ref": "judgment 9", "text": "next: widen the stop"})
        self.assertIsNone(next(w for w in layout.build_view(GRAPH)["widgets"] if w["type"] == "summary")["priority"])

    def test_decisions_made_for_the_user_sit_on_the_axis_and_count_as_priorities(self):
        graph = copy.deepcopy(GRAPH)
        graph["events"][1:1] = [
            {"at": "2026-01-01T09:40:00Z", "kind": "priority", "ref": "judgment 5", "text": "next: widen the stop", "recommends": None},
            {"at": "2026-01-01T11:50:00Z", "kind": "approach_change", "ref": "judgment 8",
             "text": "Change of approach. Chosen by the Agent: trend filter", "recommends": None},
            {"at": "2026-01-01T12:05:00Z", "kind": "line_decision", "ref": "judgment 10",
             "text": "Line decision. The user delegated the stop", "recommends": None}]
        self.assertEqual(contract.check_graph(graph), [])
        widgets = {w["type"]: w for w in layout.build_view(graph)["widgets"]}
        self.assertEqual([(d["kind"], d["ref"], d["x"]) for d in widgets["lineage"]["decisions"]],
                         [("approach_change", "judgment 8", 4.5), ("line_decision", "judgment 10", 4.5)])
        self.assertEqual(widgets["summary"]["priority"]["ref"], "judgment 10")
        self.assertEqual(next(w for w in layout.build_view(GRAPH)["widgets"] if w["type"] == "lineage")["decisions"], [])

    def test_a_fix_published_as_a_new_root_links_to_the_revision_it_fixes(self):
        graph = copy.deepcopy(GRAPH)
        graph["candidates"] += [
            {"id": "root@2", "parent": None, "created_at": "2026-01-01T13:00:00",
             "trials": [{"trial_id": 6, "purpose": "research", "annual_return": 0.1, "max_drawdown": 0.1, "eligible": True,
                         "at": "2026-01-01T13:30:00"}]},
            {"id": "a@2", "parent": "root@2", "created_at": "2026-01-01T14:00:00",
             "trials": [{"trial_id": 7, "purpose": "precheck"}]}]
        tree = next(w for w in layout.build_view(graph)["widgets"] if w["type"] == "lineage")
        self.assertEqual(tree["revisions"], [{"from": "root@1", "to": "root@2"}],
                         "a@2 has its parent drawn, so only the parentless fix links to its earlier revision")
        self.assertEqual(len(tree["edges"]), 3, "parent edges stay as they are")


class WebRenderTests(unittest.TestCase):
    def setUp(self):
        """A stand-in web/ whose page is already built from its current sources."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        web = Path(tmp.name) / "web"
        (web / "src").mkdir(parents=True)
        (web / "src/App.tsx").write_text("export {}")
        (web / "package-lock.json").write_text("{}")
        page = web / "dist/index.html"
        page.parent.mkdir()
        page.write_text("<html></html>")
        saved = render_web.WEB, render_web.PAGE
        self.addCleanup(lambda: (setattr(render_web, "WEB", saved[0]), setattr(render_web, "PAGE", saved[1])))
        render_web.WEB, render_web.PAGE = web, page
        (page.parent / render_web.BUILT_FROM).write_text(render_web.digest(render_web.sources()))
        self.web = web

    def test_a_page_built_from_its_current_sources_is_served(self):
        self.assertEqual(render_web.built_page(), "<html></html>")

    def test_a_page_older_than_its_sources_is_never_served(self):
        (self.web / "src/App.tsx").write_text("export const changed = 1")
        with mock.patch.object(render_web.shutil, "which", return_value=None), \
                self.assertRaisesRegex(RuntimeError, "stale"):
            render_web.built_page()
