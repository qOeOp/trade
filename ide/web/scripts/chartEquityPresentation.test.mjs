// Real chart switch composition and shared equity reader, with controlled observations.
// These fixtures do not connect to services or invoke any run commands.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader, namespace } from "./load.mjs";

const run = { paper_id: 777, readings: { final_equity_usdt: "9876.54" } };
let shown, stream, ret = 0.42;
const empty = () => null;
const fixtures = {
  "ui/CoinMenu": { CoinChip: empty, CoinMenu: empty, coinGroups: () => [] },
  "ui/Tabs": { Tabs: ({ label, items }) => createElement("div", { "aria-label": label },
    items.map(({ id, label, disabled }) => createElement("span", { key: id, "data-choice": id, "data-disabled": !!disabled }, label))) },
  "widgets/runs/RunStages": { RunStages: ({ backtest, paper }) => createElement("div", {
    "data-stage-selector": shown.stage, "data-backtest": backtest, "data-paper": paper,
  }) },
  "state/stage": { paperTab: { set() { throw new Error("Presentation cannot change the chart selection"); } } },
  "state/shown": { useShown: () => shown },
  "state/paperStream": { useStream: () => stream },
  "lib/paperApi": { amount: Number, fixed: (value, digits) => Number(value).toFixed(digits) },
  "model/chain": { chainEquity: (_chain, equity) => equity, chainReturn: () => ret },
  "lib/format": { signedPct: (value) => `${value * 100}%` },
  "theme/roles": { pnlClass: () => "" },
};
// Only the reading the switch shows is real; every other import is a fixture.
const { ChartSwitches } = await namespace("widgets/charts/ChartSwitches.tsx", { stubs: fixtures, sources: ["widgets/charts/EquityReading"] });
const render = (stage, { paper = true, streamId = 777, testing = stage === "backtest" } = {}) => {
  shown = { stage, run: paper ? run : null, chain: paper ? [run] : [] };
  stream = { paperId: streamId, readings: { final_equity_usdt: "8765.43" } };
  return renderToStaticMarkup(createElement(ChartSwitches, {
    testing, backtest: true, paper, view: "equity", symbols: ["BTCUSDT"], sides: new Map(), traded: new Set(), loose: null,
  }));
};
const noPaperReading = (html) => assert.doesNotMatch(html, /9876|8765|42%|USDT|Return/);

test("Paper equity reads beside the chart's Equity tab", () => {
  const html = render("paper");
  assert.match(html, /data-stage-selector="paper" data-backtest="true" data-paper="true"/);
  assert.match(html, /data-choice="equity"/);
  assert.match(html, /8765<\/span><span[^>]*>\.43/);
  assert.match(html, /42%/);
  assert.equal((html.match(/USDT/g) ?? []).length, 1);
});

test("Backtest and Live cannot borrow retained Paper equity even without the caller's testing flag", () => {
  for (const stage of ["backtest", "live"]) {
    for (const testing of [false, true]) {
      const html = render(stage, { testing });
      noPaperReading(html);
      assert.match(html, new RegExp(`data-stage-selector="${stage}"`));
      assert.match(html, /data-choice="equity" data-disabled="false">Equity<\/span>/);
    }
  }
});

test("the selected Paper run ignores another run's retained stream", () => {
  const html = render("paper", { streamId: 888 });
  assert.match(html, /9876<\/span><span[^>]*>\.54/);
  assert.doesNotMatch(html, /8765/);
  assert.match(html, /42%/);
});

test("a Paper stage without a selected run never turns a retained stream into an account reading", () => {
  const html = render("paper", { paper: false });
  noPaperReading(html);
  assert.match(html, /data-choice="equity" data-disabled="false">Equity<\/span>/);
});

test("Paper Equity stays selectable with its reading while the run's equity has not moved", () => {
  ret = 0;
  try {
    const html = render("paper");
    assert.match(html, /data-choice="equity" data-disabled="false">Equity/);
    assert.match(html, /8765<\/span><span[^>]*>\.43/);
    assert.match(html, /Return/);
  } finally {
    ret = 0.42;
  }
});

test("a flat equity line draws no behind-pace fill and its axis takes in the pace; one that moved keeps both rules", async () => {
  const { unmoved } = await loader().namespace("widgets/charts/equityLayers.ts");
  const point = (time, value, pace) => ({ time, value, peak: value, low: value, pace });
  assert.equal(unmoved([point(0, 10_000, 10_000), point(60, 10_000, 10_000.2)]), true);
  assert.equal(unmoved([point(0, 10_000, 10_000), point(60, 10_003.5, 10_000.2)]), false);
  assert.equal(unmoved([]), false);
});

test("a return that reads as 0.00% is neither gain nor loss (#3952)", async () => {
  const { EquityReading } = await namespace("widgets/charts/EquityReading.tsx", { stubs: {
    "state/shown": fixtures["state/shown"], "state/paperStream": fixtures["state/paperStream"], "model/chain": fixtures["model/chain"] } });
  // The real format and colour, as the page reads them.
  const tone = (ret) => renderToStaticMarkup(createElement(EquityReading, { equity: { whole: "100", cents: "00", ret } })).match(/<span class="([^"]*)">([^<]*%)<\/span>/).slice(1);
  assert.deepEqual(tone(-0.0000001), ["text-fg-muted", "0.00%"]);
  assert.deepEqual(tone(0.0000001), ["text-fg-muted", "0.00%"]);
  assert.deepEqual(tone(-0.0001), ["text-pnl-down", "−0.01%"]);
  assert.deepEqual(tone(0.0001), ["text-pnl-up", "+0.01%"]);
});
