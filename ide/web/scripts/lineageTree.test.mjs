import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const { namespace } = loader();
const { compactLineage } = await namespace("model/lineageTree.ts");

// Nodes as ide/research_graph/layout.py emits them.
const node = (id, row, x, role, status, reading = { annual_return: null, max_drawdown: null }) =>
  ({ id, row, x, status, role, change: null, prediction: "none", trials: [], reading });
const lineage = (nodes, edges, trail = []) => ({
  type: "lineage", axis: { max: 8, scope_start: null }, targets: { max_drawdown: 0.15, annual_return: 0.2 },
  rows: nodes.map((n) => ({ id: n.id, row: n.row })), nodes, edges, revisions: [], trials: [], decisions: [], trail,
});

const chain = () => lineage(
  [
    node("s@1", 0, 1, "superseded", "below_targets", { annual_return: 0.1, max_drawdown: 0.05 }),
    node("s@2", 1, 2, "precheck_failed", "precheck_failed"),
    node("s@3", 2, 3, "recommended", "recommended", { annual_return: 0.25, max_drawdown: 0.08 }),
    node("s@4", 3, null, "unrun", "unrun"),
  ],
  [{ from: "s@1", to: "s@2" }, { from: "s@2", to: "s@3" }, { from: "s@3", to: "s@4" }],
  [{ candidate: "s@3", x0: 3, judgments: [3] }],
);

test("folds unpassed versions into bars, links across them and keeps every version on its trial", () => {
  const { widget, foldBars, hiddenCount } = compactLineage(chain(), "core");
  assert.equal(hiddenCount, 2);
  assert.deepEqual(widget.nodes.map((n) => [n.id, n.row, n.x]), [["s@1", 0, 1], ["s@3", 2, 3]]);
  assert.deepEqual(foldBars.map((f) => [f.id, f.parentId, f.row, f.expanded]), [["fold:s@2", "s@1", 1, false], ["fold:s@4", "s@3", 3, false]]);
  assert.deepEqual(widget.edges, [{ from: "s@1", to: "s@3" }]);
});

test("a selected folded version opens its fold; all mode returns the lineage unchanged", () => {
  const raw = chain();
  assert.deepEqual(compactLineage(raw, "core", "s@2").widget.nodes.map((n) => n.id), ["s@1", "s@2", "s@3"]);
  const all = compactLineage(raw, "all");
  assert.equal(all.widget, raw);
  assert.equal(all.counts.all - all.counts.core, 2);
});

test("independent roots stay roots: no edge the lineage does not have", () => {
  const raw = lineage(
    [
      node("a@1", 0, 1, "superseded", "meets_targets", { annual_return: 0.3, max_drawdown: 0.1 }),
      node("a@2", 1, 2, "precheck_failed", "precheck_failed"),
      node("b@1", 2, 3, "superseded", "meets_targets", { annual_return: 0.22, max_drawdown: 0.12 }),
      node("c@1", 3, 4, "unrun", "unrun"),
      node("c@2", 4, 5, "superseded", "meets_targets", { annual_return: 0.21, max_drawdown: 0.1 }),
    ],
    [{ from: "a@1", to: "a@2" }, { from: "c@1", to: "c@2" }],
  );
  const { widget, foldBars } = compactLineage(raw, "core");
  assert.deepEqual(widget.nodes.map((n) => n.id), ["a@1", "b@1", "c@2"]);
  assert.deepEqual(widget.edges, [], "b@1 and c@2 have no kept ancestor");
  assert.deepEqual(foldBars.map((f) => [f.id, f.parentId]), [["fold:a@2", "a@1"], ["fold:c@1", null]]);
  const open = compactLineage(raw, "core", null, new Set(["fold:c@1"]));
  assert.deepEqual(open.widget.edges, [{ from: "c@1", to: "c@2" }]);
});

test("a bar of versions before the first shown one sits at their own first trial, not at trial 1", () => {
  const raw = lineage(
    [
      node("a@1", 0, 212, "precheck_failed", "precheck_failed"),
      node("a@2", 1, null, "unrun", "unrun"),
      node("b@1", 2, 239, "recommended", "recommended", { annual_return: 0.25, max_drawdown: 0.08 }),
    ],
    [{ from: "a@1", to: "a@2" }],
  );
  assert.deepEqual(compactLineage(raw, "core").foldBars.map((f) => [f.id, f.parentId, f.x]), [["fold:a@1", null, 212]]);
  const unrun = lineage([node("u@1", 0, null, "unrun", "unrun"), node("u@2", 1, null, "unrun", "unrun"),
    node("b@1", 2, 239, "recommended", "recommended", { annual_return: 0.25, max_drawdown: 0.08 })], []);
  assert.deepEqual(compactLineage(unrun, "core").foldBars.map((f) => f.x), [239], "never run: on the line's own span");
});

test("a bar under a shown parent takes a child's slot: its versions' first trial, at least one trial right of the parent", () => {
  const raw = lineage(
    [
      node("p@1", 0, 10, "superseded", "meets_targets", { annual_return: 0.3, max_drawdown: 0.1 }),
      node("q@1", 1, 9, "precheck_failed", "precheck_failed"),
      node("q@2", 2, null, "unrun", "unrun"),
      node("p@2", 3, 12, "recommended", "recommended", { annual_return: 0.25, max_drawdown: 0.08 }),
      node("r@1", 4, 20, "precheck_failed", "precheck_failed"),
      node("r@2", 5, 21, "precheck_failed", "precheck_failed"),
    ],
    [{ from: "p@1", to: "q@1" }, { from: "q@1", to: "q@2" }, { from: "p@1", to: "p@2" }, { from: "p@2", to: "r@1" }, { from: "r@1", to: "r@2" }],
  );
  assert.deepEqual(compactLineage(raw, "core").foldBars.map((f) => [f.id, f.parentId, f.x]), [["fold:q@1", "p@1", 11], ["fold:r@1", "p@2", 20]]);
});

// #5405: cs-ctrend-ranker's start, three roots without evidence before the fourth ran.
const restarts = () => lineage(
  [
    node("x@1", 0, 1, "masked", "masked"),
    node("x@2", 1, 2, "masked", "masked"),
    node("x@3", 2, 3, "precheck_failed", "precheck_failed"),
    node("x@4", 3, 4, "superseded", "below_targets", { annual_return: -0.18, max_drawdown: 0.55 }),
    node("y@1", 4, 5, "masked", "masked"),
    node("z@1", 5, 6, "unrun", "unrun"),
    node("z@2", 6, 7, "superseded", "below_targets", { annual_return: 0.1, max_drawdown: 0.2 }),
  ],
  [{ from: "x@4", to: "y@1" }],
);

test("failed attempts a later revision supersedes take no row in either mode; the rest fold as before", () => {
  const raw = restarts();
  for (const mode of ["core", "all"]) {
    const { widget, retired } = compactLineage(raw, mode);
    assert.deepEqual(retired, [{ id: "x@1", by: "x@4" }, { id: "x@2", by: "x@4" }, { id: "x@3", by: "x@4" }],
      "y@1 has no later revision and z@1 may still run: neither is retired");
    assert.ok(!widget.nodes.some((n) => n.id.startsWith("x@") && n.id !== "x@4"), mode);
    assert.ok(!widget.rows.some((r) => ["x@1", "x@2", "x@3"].includes(r.id)), mode);
  }
  const all = compactLineage(raw, "all");
  assert.deepEqual(all.widget.rows.map((r) => [r.id, r.row]), [["x@4", 0], ["y@1", 1], ["z@1", 2], ["z@2", 3]]);
  assert.deepEqual(all.counts, { core: 2, all: 4 }, "the fold counts only versions with a row");
  assert.deepEqual(compactLineage(raw, "core").foldBars.map((f) => f.nodes.map((n) => n.id)), [["y@1", "z@1"]]);
});

test("a failed attempt keeps its row when it is selected, has a child or is on the recommendation trail", () => {
  const raw = restarts();
  assert.ok(compactLineage(raw, "all", "x@2").widget.nodes.some((n) => n.id === "x@2"));
  assert.ok(!compactLineage(raw, "all", "x@2").retired.some((r) => r.id === "x@2"));
  const parented = { ...raw, edges: [...raw.edges, { from: "x@1", to: "x@2" }] };
  assert.deepEqual(compactLineage(parented, "all").retired.map((r) => r.id), ["x@2", "x@3"]);
  const trailed = { ...raw, trail: [{ candidate: "x@3", x0: 3, judgments: [3] }] };
  assert.deepEqual(compactLineage(trailed, "all").retired.map((r) => r.id), ["x@1", "x@2"]);
});

test("a fold holding the version that retires failed attempts counts them, so the folded tree still shows them", () => {
  const raw = lineage(
    [
      node("a@1", 0, 1, "superseded", "meets_targets", { annual_return: 0.3, max_drawdown: 0.1 }),
      node("w@1", 1, 2, "masked", "masked"),
      node("w@2", 2, 3, "superseded", "below_targets", { annual_return: 0.05, max_drawdown: 0.2 }),
      node("v@1", 3, 4, "superseded", "below_targets", { annual_return: 0.04, max_drawdown: 0.2 }),
      node("a@2", 4, 5, "recommended", "recommended", { annual_return: 0.25, max_drawdown: 0.08 }),
    ],
    [{ from: "a@1", to: "a@2" }],
    [{ candidate: "a@2", x0: 5, judgments: [5] }],
  );
  const { retired, foldBars } = compactLineage(raw, "core");
  assert.deepEqual(retired, [{ id: "w@1", by: "w@2" }]);
  assert.deepEqual(foldBars.map((f) => [f.nodes.map((n) => n.id), f.attempts, f.summary]),
    [[["w@2", "v@1"], 1, "2 below target · +1 failed"]]);
});
