// The research views of a version: its line in the lineage, its table, progress, recommendation and comparison.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement, Fragment } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader, namespace } from "./load.mjs";

// The tooltip's content rendered beside its trigger, so the markup shows what a hover would.
// The development gate as state/testing's useGates gives it once the line's testing reading is read: by trial.
let gates = new Map();
const testing = { useGates: () => (trials) => { const t = [...trials].reverse().find((x) => gates.has(x)); return t === undefined ? undefined : gates.get(t); } };
{
  const { VersionLine } = await loader({ stubs: {
    "icons/Icon": { Icon: ({ name }) => createElement("svg", { "data-icon": name }) },
    "ui/Tip": { Tip: ({ content, children }) => createElement(Fragment, null, children, createElement("output", null, content)) },
    "state/testing": testing,
  } }).namespace("widgets/VersionLine.tsx");

  // A lineage node as ide/research_graph emits it (layout.py, the lineage widget's nodes).
  const node = (prediction, failed_predictions) => ({ id: "rsi@3", row: 0, x: 2, status: "ran", role: "superseded",
    change: null, prediction, failed_predictions, trials: [2], reading: { annual_return: 0.1, max_drawdown: 0.2 } });
  const line = (n) => renderToStaticMarkup(createElement(VersionLine, { node: n }));

  test("a version's badge shows the development gate only once the testing reading gives one; its readings judge nothing", () => {
    gates = new Map();
    assert.doesNotMatch(line(node("none", [])), /data-gate=/, "not read: no verdict");
    gates = new Map([[2, true]]);
    assert.match(line(node("none", [])), /data-gate="pass"[^>]*border-meets/);
    gates = new Map([[2, false]]);
    assert.match(line(node("none", [])), /data-gate="fail"[^>]*border-misses/);
    gates = new Map([[2, null]]);
    assert.match(line(node("none", [])), /data-gate="undecided"[^>]*border-line-strong/);
    assert.doesNotMatch(line(node("none", [])), /text-meets|text-misses/, "the readings keep the plain colour");
    gates = new Map();
  });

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

const tip = { Tip: ({ children }) => children, InsideFocusable: { Provider: ({ children }) => children } };

// The lineage's fold as useFolded gives it: the ids compactLineage leaves out, and whether anything is foldable.
{
  let folded = new Set(), foldable = true;
  const runs = [];
  const { VersionTable, VersionTableTools } = await loader({ stubs: {
    "widgets/useFolded": { useFolded: () => folded, useFoldable: () => foldable, fold: () => runs.push("fold"), unfold: () => runs.push("unfold") },
    "widgets/runs/VersionMenu": { VersionMenu: ({ children }) => children },
    "icons/marks": { RoleMark: () => null }, "ui/Tip": tip,
    "widgets/PredictionMark": { PredictionMark: () => null },
    "icons/Icon": { Icon: () => null },
    "state/selection": { useSelection: () => null, select: () => {} },
    "state/linking": { requestFocus: () => {}, hoverProps: () => ({}) },
    "state/testing": testing,
    "model/view": { useWidget: () => ({ nodes: [{ id: "rsi@2", trials: [1] }, { id: "rsi@3", trials: [2] }] }) },
  } }).namespace("widgets/VersionTable.tsx");

  // Rows as ide/research_graph emits the table widget.
  const row = (id, parent, status, role, first_trial) => ({ id, parent, status, role, prediction: "none", first_trial, runs: first_trial ? 1 : 0,
    annual_return: null, max_drawdown: null, sharpe: null, plan_win_rate: null });
  const widget = { type: "table", rows: [
    row("rsi@2", null, "ran", "superseded", 1), row("rsi@3", "rsi@2", "recommended", "recommended", 2),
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
    assert.match(renderToStaticMarkup(createElement(VersionTableTools)), /Fold unrecommended/);
    foldable = false;
    assert.equal(renderToStaticMarkup(createElement(VersionTableTools)), "");
  });

  test("the table's Dev gate column reads the testing reading: passes, fails, undecided, or nothing before it is read", () => {
    folded = new Set();
    const cell = () => [...renderToStaticMarkup(createElement(VersionTable, { widget })).matchAll(/>(Passes|Fails|Undecided)</g)].map((m) => m[1]);
    gates = new Map();
    assert.deepEqual(cell(), []);
    gates = new Map([[1, false], [2, true]]);
    assert.deepEqual(cell().sort(), ["Fails", "Passes"]);
    gates = new Map([[1, null]]);
    assert.deepEqual(cell(), ["Undecided"]);
    gates = new Map();
  });
}

// The annual return is named "Annual return" wherever it shows, so "Return" in Details (the account's period return)
// is never the same word as the annual return reading (#4127).
{
  test("the version table heads the annual return Annual return", async () => {
    const { VersionTable } = await loader({ stubs: {
      "widgets/useFolded": { useFolded: () => new Set(), useFoldable: () => false, fold: () => {}, unfold: () => {} },
      "widgets/runs/VersionMenu": { VersionMenu: ({ children }) => children },
      "icons/marks": { RoleMark: () => null },
      "ui/Tip": tip,
      "widgets/PredictionMark": { PredictionMark: () => null },
      "icons/Icon": { Icon: () => null },
      "state/selection": { useSelection: () => null, select: () => {} },
      "state/linking": { requestFocus: () => {}, hoverProps: () => ({}) },
      "state/testing": testing,
      "model/view": { useWidget: () => null },
    } }).namespace("widgets/VersionTable.tsx");
    const widget = { type: "table", rows: [{ id: "rsi@2", parent: null, status: "ran",
      role: "superseded", prediction: "none", first_trial: 1, runs: 1, annual_return: 0.97, max_drawdown: 0.1, sharpe: 1, plan_win_rate: 0.5 }] };
    const html = renderToStaticMarkup(createElement(VersionTable, { widget }));
    assert.match(html, />Annual return</);
    assert.doesNotMatch(html, />Return</);
  });

  test("the recommendation's toolbar names its annual return Annual return", async () => {
    const { Recommendation } = await loader({ stubs: {
      "@number-flow/react": { default: ({ value }) => String(value) },
      "state/testing": { useTesting: () => ({ read: { kind: "reading" }, newer: false }) },
      "ui/Tip": { Tip: ({ children }) => children },
    } }).namespace("widgets/Recommendation.tsx");
    const widget = { type: "summary", status: "recommended",
      reading: { annual_return: 0.97, max_drawdown: 0.1, sharpe: 1 }, trial_counts: null, research_runs: 1,
      recommendations_unchanged: 1, recommendations: 1, runs_since_recommendation_changed: 0 };
    const html = renderToStaticMarkup(createElement(Recommendation, { widget }));
    assert.match(html, />Annual return </);
    assert.doesNotMatch(html, />Return </);
  });
}

// The progress chart colours a bar by its run's development gate once the testing reading gives one; the return
// judges nothing.
{
  const { Progress } = await loader({ stubs: {
    "widgets/useFolded": { useFolded: () => new Set() },
    "widgets/FoldedRuns": { FoldedRuns: () => null },
    "ui/hooks/useSize": { useSize: () => [null, { width: 0, height: 0 }] },
    "ui/hooks/useGlide": { useGlide: () => "" },
    "state/selection": { select: () => {} },
    "state/testing": testing,
    "state/linking": { crosshair: { set() {} }, hovered: { set() {} }, hoverProps: () => ({}), requestFocus: () => {},
      useAxisView: () => ({ x0: 0, unit: 32 }), useCrosshair: () => null },
  } }).namespace("widgets/Progress.tsx");

  const point = (trial_id, annual_return) => ({ id: `rsi@${trial_id}`, trial_id, x: trial_id, annual_return, max_drawdown: null });
  const widget = { type: "progress", recommended: [], axis: { scope_start: null }, points: [point(1, 0.05), point(2, 0.3), point(3, -0.1)] };

  test("with the gate read, bars are split into those passing and failing it; a return alone says nothing", () => {
    gates = new Map([[1, false], [2, true], [3, null]]);
    const html = renderToStaticMarkup(createElement(Progress, { widget }));
    assert.match(html, /Passes dev gate/);
    assert.match(html, /Fails dev gate/);
    assert.match(html, /No verdict/);
    gates = new Map();
  });

  test("before the testing reading, no legend and no verdict", () => {
    const html = renderToStaticMarkup(createElement(Progress, { widget }));
    assert.doesNotMatch(html, /dev gate|target/i);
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
      "state/backtest": { useBacktest: () => ({ kind: "ready", body: { account, stats: {}, cycles, exposures: [], periods: null } }) },
      "state/runData": { useRunData: () => null },
      "state/shown": { useShown: () => ({ stage: "backtest", run: null, name: "v@1" }) },
      "state/stageReading": { useStageReading: () => false },
      "ui/Eased": { Eased: pass },
      "ui/Missing": { Skeleton: empty },
      "ui/Section": { CardGroup: pass, Section: pass },
      "widgets/analytics/Calendar": { Calendar: empty, WEEK: [] },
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
  async function page(replies, stored = {}) {
    const asked = [], kept = [];
    const atom = (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; };
    const module = await namespace("state/comparison.ts", { sources: ["model/stage", "model/contracts", "model/liveLaunchText", "lib/liveRefusals", "state/reads", "lib/paperApi", "lib/place"], packages: [], stubs: {
      "model/chain": { ACTIVE: new Set(), chainStart: () => null, createdNs: () => 0, latestOf: (run) => run },
      react: { useEffect: (f) => f() }, "state/atom": { atom, useAtom: (a) => a.get() },
      "model/view": { useView: () => ({ scope: { drawn_commit: "c1", ledger_commit: "c2", build: "b" } }) },
      "lib/storage": { keep: async (kind, key, value, most) => { kept.push([kind, key, value, most]); }, readKept: async (kind, key) => stored[`${kind} ${key}`] ?? null },
      "lib/transport": { serviceApi() {}, getJson: async (url) => { asked.push(url); return replies.shift(); } } } });
    return { ...module, asked, kept };
  }
  const version = { registration: "4", trials: [{ purpose: "research", status: "passed", trial_id: 9 }] };
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0)), ADDRESS = "/api/comparison?registration=4&trial_id=9&at=c1";

  test("CF-30: a failed comparison is asked again when the version is opened again", async () => {
    const p = await page([{ kind: "refused", code: "PRODUCT_UNAVAILABLE", message: "PRODUCT_UNAVAILABLE", next: [] }, { kind: "ready", body: { comparison: { p: 0.1 } } }]);
    p.useComparison(version);
    await settle();
    assert.equal(p.useComparison(version).message, "PRODUCT_UNAVAILABLE", "the failure is shown");
    assert.deepEqual(p.kept, [], "and not kept");
    p.useComparison(version);  // opened again
    await settle();
    assert.deepEqual(p.useComparison(version), { kind: "ready", body: { comparison: { p: 0.1 } } });
    assert.deepEqual(p.asked, [ADDRESS, ADDRESS], "at the commit the graph was drawn at");
  });

  test("#3681: a retry still running leaves the version its run's comparison", async () => {
    const p = await page([{ kind: "ready", body: { comparison: { p: 0.1 } } }]);
    const retried = { ...version, trials: [...version.trials, { purpose: "research", status: null, trial_id: 10 }] };
    p.useComparison(retried);
    await settle();
    assert.deepEqual(p.useComparison(retried), { kind: "ready", body: { comparison: { p: 0.1 } } });
    assert.deepEqual(p.asked, [ADDRESS]);
  });

  test("an answer is kept and not asked again", async () => {
    const p = await page([{ kind: "ready", body: {} }]), none = { kind: "ready", body: { comparison: null } };
    p.useComparison(version);
    await settle();
    assert.deepEqual(p.useComparison(version), none);
    assert.equal(p.asked.length, 1);
    assert.deepEqual(p.kept, [["comparison", "b 4 9 c1", none.body, 512]]);
    const reopened = await page([], { "comparison b 4 9 c1": { comparison: { p: 0.1 } } });
    reopened.useComparison(version);
    await settle();
    assert.deepEqual([reopened.useComparison(version), reopened.asked, reopened.kept], [{ kind: "ready", body: { comparison: { p: 0.1 } } }, [], []], "read from the browser");
    assert.deepEqual(reopened.useComparison({ ...version, trials: [] }), none, "a version with no passed run has nothing to ask for");
  });
}

{
  const { Board } = await loader({ stubs: {
    "ui/Tip": { Tip: ({ content, children }) => createElement(Fragment, null, children, createElement("output", null, content)) },
  } }).namespace("widgets/detail/ReadingsBoard.tsx");
  const board = (over = {}, stats = {}, phone = false) => renderToStaticMarkup(createElement(Board, { phone, f: { basis: "b", mdd: 0.03, annual: null, sharpe: 1, winRate: 1, ...over,
    stats: { pf: 1, avgWin: 12.4, avgLoss: -8.21, perTrade: 1, hold: 6e4, inMarket: 1, streak: 1, stale: false, ...stats } } }));

  test("a reading too long for its line shows a short form in both forms of the card, whole in the tooltip and to a screen reader", () => {
    const days = board({ short: 5.4 }), whole = "Annual return is shown from 30 days; this run has 5";
    assert.equal(days.match(/>5 \/ 30</g).length, 2, "the number alone, so the ledger's column ends on it");
    for (const where of [`<span class="sr-only">${whole}</span>`, `<output>${whole}</output>`]) assert.equal(days.split(where).length, 3, where);
    assert.doesNotMatch(days, /Too short/);
    assert.equal(board({ short: 5.4 }, {}, true).match(/>Too short</g).length, 2, "a phone opens no tooltip: the reason itself");
    const large = board({ annual: 12345.6789 }, { avgWin: 1234567.89, avgLoss: -12345.67 });
    assert.equal(large.split("+1.23M</span>").length, 3, "the amount, in both");
    assert.equal(large.split("+1.23M%</span>").length, 2, "the annual return, where it has half the card");
    assert.equal(large.split("<output>+1,234,567.89</output>").length, 3);
    assert.equal(large.split("−12,345.67<").length, 3, "one that fits stays whole");
  });
}
{
  const { ReplayTable } = await loader({ stubs: {
    "ui/Tip": { Tip: ({ content, children }) => createElement(Fragment, null, children, createElement("output", null, content)), InsideFocusable: { Provider: ({ children }) => children } },
    "state/shell": { useOnRunsPage: () => false }, "state/shown": { useShown: () => ({ stage: "backtest", trial: null }) }, "state/navigate": { showTrial: () => {} },
    "state/linking": { hoverProps: () => ({}) }, "icons/Icon": { Icon: () => null },
  } }).namespace("widgets/detail/ReplayTable.tsx");

  test("a header is cut at its column's edge, and the replays' short one keeps its full name for a screen reader and in the tooltip", () => {
    const html = renderToStaticMarkup(createElement(ReplayTable, { trials: [{ trial_id: 1, purpose: "research", annual_return: 0.1, max_drawdown: 0.1, sharpe: 1, eligible: true }] }));
    assert.match(html, />Annual<\/span><span class="sr-only">Annual return<\/span><\/span><output>Annual return<\/output>/);
    const cells = html.match(/<th[ >][\s\S]*?<\/th>/g);
    assert.deepEqual(cells.filter((c) => !c.includes('<span class="truncate">')).length, 1, "the short one, an element, is not clipped");
  });
}
