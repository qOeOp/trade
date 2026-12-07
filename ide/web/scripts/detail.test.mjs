// The research views of a version: its line in the lineage, its table, progress, recommendation and comparison.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement, Fragment } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader, namespace } from "./load.mjs";

// The tooltip's content rendered beside its trigger, so the markup shows what a hover would.
{
  const { VersionLine } = await loader({ stubs: {
    "icons/Icon": { Icon: ({ name }) => createElement("svg", { "data-icon": name }) },
    "ui/Tip": { Tip: ({ content, children }) => createElement(Fragment, null, children, createElement("output", null, content)) },
  } }).namespace("widgets/VersionLine.tsx");

  // A lineage node as ide/research_graph emits it (layout.py, the lineage widget's nodes).
  const node = (prediction, failed_predictions) => ({ id: "rsi@3", row: 0, x: 2, status: "below_targets", role: "superseded",
    change: null, prediction, failed_predictions, trials: [2], reading: { annual_return: 0.1, max_drawdown: 0.2 } });
  const targets = { max_drawdown: 0.15, annual_return: 0.2 };
  const line = (n) => renderToStaticMarkup(createElement(VersionLine, { node: n, targets }));

  test("each prediction mark says what it means", () => {
    assert.match(line(node("held", [])), /aria-label="Predictions held".*<output>Predictions held<\/output>/);
    assert.match(line(node("failed", ["max_drawdown"])), /aria-label="Predictions failed".*<output>Predictions failed<\/output>/);
    assert.doesNotMatch(line(node("none", [])), /Predictions|<output>/);
  });

  test("a partly held mark names the measures whose predictions failed", () => {
    const html = line(node("mixed", ["max_drawdown", "sharpe"]));
    assert.match(html, /aria-label="Predictions partly held\. Failed: Maximum drawdown, Sharpe"/);
    assert.match(html, /<output>Predictions partly held<br\/>Failed: Maximum drawdown, Sharpe<\/output>/);
  });
}

// The lineage's fold as useFolded gives it: the ids compactLineage leaves out, and whether anything is foldable.
{
  let folded = new Set(), foldable = true;
  const runs = [];
  const { VersionTable, VersionTableTools } = await loader({ stubs: {
    "widgets/useFolded": { useFolded: () => folded, useFoldable: () => foldable, fold: () => runs.push("fold"), unfold: () => runs.push("unfold") },
    "widgets/runs/VersionMenu": { VersionMenu: ({ children }) => children },
    "icons/marks": { RoleMark: () => null },
    "widgets/PredictionMark": { PredictionMark: () => null },
    "icons/Icon": { Icon: () => null },
    "state/selection": { useSelection: () => null, select: () => {} },
    "state/linking": { requestFocus: () => {}, hoverProps: () => ({}) },
  } }).namespace("widgets/VersionTable.tsx");

  // Rows as ide/research_graph emits the table widget.
  const row = (id, parent, status, role, first_trial) => ({ id, parent, status, role, prediction: "none", first_trial, runs: first_trial ? 1 : 0,
    annual_return: null, max_drawdown: null, sharpe: null, plan_win_rate: null });
  const widget = { type: "table", targets: { max_drawdown: 0.15, annual_return: 0.2 }, rows: [
    row("rsi@2", null, "below_targets", "superseded", 1), row("rsi@3", "rsi@2", "recommended", "recommended", 2),
    row("rsi@4", "rsi@2", "precheck_failed", "precheck_failed", null), row("rsi@5", "rsi@2", "unrun", "unrun", null),
  ] };

  test("the table leaves out the versions the lineage folds and says how many in its header", () => {
    folded = new Set(["rsi@4", "rsi@5"]);
    const table = renderToStaticMarkup(createElement(VersionTable, { widget }));
    assert.match(table, /rsi@2/);
    assert.match(table, /rsi@3/);
    assert.doesNotMatch(table, /rsi@4|rsi@5/);
    assert.match(renderToStaticMarkup(createElement(VersionTableTools)), /2 hidden.*Expand all/);
  });

  test("with the fold open the header folds again, and says nothing when there is nothing to fold", () => {
    folded = new Set();
    assert.match(renderToStaticMarkup(createElement(VersionTable, { widget })), /rsi@5/);
    assert.match(renderToStaticMarkup(createElement(VersionTableTools)), /Fold unpassed/);
    foldable = false;
    assert.equal(renderToStaticMarkup(createElement(VersionTableTools)), "");
  });
}

// The annual return is named "Annual return" wherever it shows, so "Return" in Details (the account's period return)
// is never the same word as the measure the minimum annual return target judges (#4127).
{
  test("the version table heads the annual return Annual return", async () => {
    const { VersionTable } = await loader({ stubs: {
      "widgets/useFolded": { useFolded: () => new Set(), useFoldable: () => false, fold: () => {}, unfold: () => {} },
      "widgets/runs/VersionMenu": { VersionMenu: ({ children }) => children },
      "icons/marks": { RoleMark: () => null },
      "widgets/PredictionMark": { PredictionMark: () => null },
      "icons/Icon": { Icon: () => null },
      "state/selection": { useSelection: () => null, select: () => {} },
      "state/linking": { requestFocus: () => {}, hoverProps: () => ({}) },
    } }).namespace("widgets/VersionTable.tsx");
    const widget = { type: "table", targets: { annual_return: 0.2, max_drawdown: 0.15 }, rows: [{ id: "rsi@2", parent: null, status: "below_targets",
      role: "superseded", prediction: "none", first_trial: 1, runs: 1, annual_return: 0.97, max_drawdown: 0.1, sharpe: 1, plan_win_rate: 0.5 }] };
    const html = renderToStaticMarkup(createElement(VersionTable, { widget }));
    assert.match(html, />Annual return</);
    assert.doesNotMatch(html, />Return</);
  });

  test("the recommendation's toolbar names its annual return Annual return", async () => {
    const { Recommendation } = await loader({ stubs: {
      "@number-flow/react": { default: ({ value }) => String(value) },
      "state/testing": { useTesting: () => ({ kind: "reading" }) },
      "ui/Tip": { Tip: ({ children }) => children },
    } }).namespace("widgets/Recommendation.tsx");
    const widget = { type: "summary", status: "recommended", targets: { annual_return: 0.2, max_drawdown: 0.15 },
      reading: { annual_return: 0.97, max_drawdown: 0.1, sharpe: 1 }, trial_counts: null, research_runs: 1,
      recommendations_unchanged: 1, recommendations: 1, runs_since_recommendation_changed: 0 };
    const html = renderToStaticMarkup(createElement(Recommendation, { widget }));
    assert.match(html, />Annual return </);
    assert.doesNotMatch(html, />Return </);
  });
}

// The progress chart's legend names a gain against the target only when the line has one (ledger/targets.py: a line
// reads its own targets, else the default, else none).
{
  const { Progress } = await loader({ stubs: {
    "widgets/useFolded": { useFolded: () => new Set() },
    "widgets/FoldedRuns": { FoldedRuns: () => null },
    "ui/hooks/useSize": { useSize: () => [null, { width: 0, height: 0 }] },
    "ui/hooks/useGlide": { useGlide: () => "" },
    "state/selection": { select: () => {} },
    "state/linking": { crosshair: { set() {} }, hovered: { set() {} }, hoverProps: () => ({}), requestFocus: () => {},
      useAxisView: () => ({ x0: 0, unit: 32 }), useCrosshair: () => null },
  } }).namespace("widgets/Progress.tsx");

  const point = (trial_id, annual_return) => ({ id: `rsi@${trial_id}`, trial_id, x: trial_id, annual_return, max_drawdown: null });
  const widget = (targets) => ({ type: "progress", targets, recommended: [], axis: { scope_start: null },
    points: [point(1, 0.05), point(2, 0.3), point(3, -0.1)] });

  test("with a target, gains are split into those meeting it and those below it", () => {
    const html = renderToStaticMarkup(createElement(Progress, { widget: widget({ annual_return: 0.2, max_drawdown: 0.15 }) }));
    assert.match(html, /Meets target/);
    assert.match(html, /Gain below target/);
    assert.match(html, /Loss/);
  });

  test("without a target, a gain is named a gain, never below a target that is not set", () => {
    const html = renderToStaticMarkup(createElement(Progress, { widget: widget(null) }));
    assert.doesNotMatch(html, /target/i);
    assert.match(html, />Gain</);
    assert.match(html, /Loss/);
  });
}

// The backtest's Profit and loss bridge (widgets/detail/StagePerformance.tsx) counts only closed cycles as trades.
{
  const empty = () => null, pass = ({ children }) => createElement("div", null, children);

  test("a cycle still open at the window's end lands in Other, not in its contract's winning trades", async () => {
    let drawn = null;
    const account = { starting: 1000, gross: 50, net: 45, open: 0, fees: 5, funding: 0, trades: [] };
    const cycles = [{ symbol: "BTCUSDT", pnl: 28, gross: 30, open: false }, { symbol: "ETHUSDT", pnl: 19, gross: 20, open: true }];
    const { StagePerformance } = await loader({ stubs: {
      "state/backtest": { useBacktest: () => ({ kind: "ready", b: { account, stats: {}, cycles, exposures: [], periods: null } }) },
      "state/runData": { useRunData: () => null },
      "state/shown": { useShown: () => ({ stage: "backtest", run: null, name: "v@1" }) },
      "state/stageReading": { useStageReading: () => false },
      "ui/Eased": { Eased: pass },
      "ui/Missing": { Skeleton: empty },
      "ui/Section": { CardGroup: pass, Section: pass },
      "widgets/analytics/Calendar": { Calendar: empty },
      "widgets/analytics/Bridge": { PnlBridge: ({ b }) => { drawn = b; return null; } },
      "widgets/analytics/MarketExposure": { MarketExposure: empty, PeriodsAndRegimes: empty },
      "widgets/analytics/Reliability": { CostsAndCapacity: empty, Reliability: empty },
      "widgets/analytics/Performance": { Performance: empty },
    } }).namespace("widgets/detail/StagePerformance.tsx");
    renderToStaticMarkup(createElement(StagePerformance));
    assert.deepEqual(drawn.trades.map((s) => [s.key, s.value]), [["win:BTCUSDT", 30], ["other", 20]]);
  });
}

// The Versus control readings (widgets/detail/versus.ts) of a comparison as /api/comparison answers it.
{
  const versus = await namespace("widgets/detail/versus.ts", { packages: [] });
  // `research comparison` of rsi@5 (trial 8) against trial 2, as the graph's comparison passes it on; the basket
  // alpha difference is null there (no market) and given here as a run with a market reads it.
  const comparison = {
    vs_trial: 2, mean_daily_log_difference: -0.0004745853717821578, detectable: 0.0743451103820243, intervals_cross_zero: false,
    annual_return_difference: -0.15923411421305678, annual_return_difference_interval: [-0.1940101899879404, -0.11015614310070354],
    max_drawdown_difference: 0.01450788292144889, max_drawdown_difference_interval: [0.01085268700771742, 0.018149535450252784],
    alpha_basket_difference: 0.000214, alpha_basket_difference_se: 0.0000871, summary: null,
  };

  test("a difference is shown with its interval, signed", () => {
    assert.deepEqual([...versus.withInterval(comparison.annual_return_difference, comparison.annual_return_difference_interval)],
      ["−15.92%", "−19.40% to −11.02%"]);
    assert.deepEqual([...versus.withInterval(comparison.max_drawdown_difference, comparison.max_drawdown_difference_interval)], ["+1.45%", "+1.09% to +1.81%"]);
    assert.deepEqual([...versus.withInterval(0.02, null)], ["+2.00%", null], "no interval, the difference alone");
    assert.deepEqual(versus.withInterval(null, [0, 1]), null);
  });

  test("the alpha difference reads per day with its standard error, and is missing without a market", () => {
    assert.equal(versus.perDay(comparison.alpha_basket_difference, comparison.alpha_basket_difference_se), "+0.021% ± 0.009% a day");
    assert.equal(versus.perDay(null, null), null);
  });

  test("the control trial names the version whose runs include it", () => {
    const versions = [{ id: "rsi@2", trials: [{ trial_id: 2, purpose: "research" }] }, { id: "rsi@5", trials: [{ trial_id: 8, purpose: "research" }] }];
    assert.equal(versus.controlVersion(versions, comparison.vs_trial), "rsi@2");
    assert.equal(versus.controlVersion(versions, 99), null, "a control outside the view is not selectable");
    assert.equal(versus.controlVersion(versions, null), null);
  });
}

// A version's comparison as the page keeps it (state/comparison.ts, CF-30): an answer is kept by version, build
// and commit; a failure is shown but not kept, so opening the version again asks again.
{
  async function page(replies) {
    const asked = [];
    const atom = (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; };
    const module = await namespace("state/comparison.ts", { sources: ["model/stage"], packages: [], stubs: {
      "model/chain": { ACTIVE: new Set(), chainStart: () => null, createdNs: () => 0, latestOf: (run) => run },
      react: { useEffect: (f) => f() }, "state/atom": { atom, useAtom: (a) => a.get() },
      "model/view": { useView: () => ({ scope: { drawn_commit: "c1", ledger_commit: "c2", build: "b" } }) },
      "lib/storage": { keep: async () => {}, readKept: async () => null },
      "lib/comparisonApi": { fetchComparison: async (...args) => { asked.push(args); return replies.shift(); } } } });
    return { ...module, asked };
  }
  const version = { registration: "4", trials: [{ purpose: "research", status: "passed", trial_id: 9 }] };
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

  test("CF-30: a failed comparison is asked again when the version is opened again", async () => {
    const p = await page([{ kind: "failed", message: "PRODUCT_UNAVAILABLE" }, { kind: "ready", comparison: { p: 0.1 } }]);
    p.useComparison(version);
    await settle();
    assert.equal(p.useComparison(version).kind, "failed", "the failure is shown");
    p.useComparison(version);  // opened again
    await settle();
    assert.deepEqual(p.useComparison(version), { kind: "ready", comparison: { p: 0.1 } });
    assert.deepEqual(p.asked.map((a) => a.join(" ")), ["4 9 c1", "4 9 c1"], "at the commit the graph was drawn at");
  });

  test("#3681: a retry still running leaves the version its run's comparison", async () => {
    const p = await page([{ kind: "ready", comparison: { p: 0.1 } }]);
    const retried = { ...version, trials: [...version.trials, { purpose: "research", status: null, trial_id: 10 }] };
    p.useComparison(retried);
    await settle();
    assert.deepEqual(p.useComparison(retried), { kind: "ready", comparison: { p: 0.1 } });
    assert.deepEqual(p.asked.map((a) => a.join(" ")), ["4 9 c1"]);
  });

  test("an answer is kept and not asked again", async () => {
    const p = await page([{ kind: "ready", comparison: null }]);
    p.useComparison(version);
    await settle();
    assert.deepEqual(p.useComparison(version), { kind: "ready", comparison: null });
    assert.equal(p.asked.length, 1);
  });
}
