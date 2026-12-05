// The annual return is named "Annual return" wherever it shows, so "Return" in Details (the account's period return)
// is never the same word as the measure the minimum annual return target judges (#4127).
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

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
