// A signed figure whose text reads as zero is neither gain nor loss, wherever it is drawn (#3945, #3952, #3954):
// its colour comes from the figure as its text rounds it.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { Tooltip } from "radix-ui";
import { renderToStaticMarkup } from "react-dom/server";
import { namespace, toned } from "./load.mjs";

const html = (el) => renderToStaticMarkup(createElement(Tooltip.Provider, null, el));
const { pnlClass } = await namespace("theme/roles.ts");

test("pnlClass rounds to the digits given, and leaves a figure unrounded below zero digits as signed does", () => {
  assert.equal(pnlClass(-0.001, 2), "text-fg-muted");
  assert.equal(pnlClass(-0.006, 2), "text-pnl-down");
  assert.equal(pnlClass(0.00004, 4), "text-fg-muted");
  assert.equal(pnlClass(-0.001, -1), "text-pnl-down", "no rounding, no RangeError");
});

test("the phone's change capsule: an amount or ratio that reads as zero is untinted", async () => {
  const { Change } = await namespace("ui/PhoneParts.tsx", { stubs: { "icons/Icon": { Icon: () => null } } });
  const capsule = (props) => html(createElement(Change, props));
  for (const props of [{ amount: -0.001 }, { ratio: -0.0000001 }, { amount: 0.001, ratio: 0.00000004 }]) {
    const out = capsule(props);
    assert.match(out, /text-fg-muted/, JSON.stringify(props)); assert.doesNotMatch(out, /background/, JSON.stringify(props));
  }
  assert.match(capsule({ amount: -0.01 }), /text-pnl-down/);
  assert.match(capsule({ amount: -0.25, ratio: -0.000025 }), /text-pnl-down/, "the amount, printed first, decides: −0.25 · 0.00% is a loss");
});

test("the profit and loss card's return reads 0.00% with no arrow or colour", async () => {
  const { PnlBridge } = await namespace("widgets/analytics/Bridge.tsx");
  const card = (ret, net) => html(createElement(PnlBridge, { a: { starting: 10000, equity: 10000 + net, net, ret, gross: 0, fees: 0, funding: 0, open: 0, drawdown: null, maxDrawdown: null, path: [] },
    b: { trades: [], gross: 0, costs: [], net, dp: 2 } }));
  const zero = card(-0.0000001, -0.001);
  assert.match(zero, new RegExp(toned("0\\.00%", "font-semibold", "text-fg-muted")));
  assert.match(zero, new RegExp(toned("0\\.00", "font-semibold", "text-fg-muted")), "the Net row too");
  assert.match(card(-0.0001, -1), new RegExp(toned("↓0\\.01%", "font-semibold", "text-pnl-down")));
});

test("the market's signed figures: a funding rate that reads 0.0000% and a change that reads 0.0% are neutral", async () => {
  const { Signed } = await namespace("widgets/market/CoinDetails.tsx", { stubs: {
    "state/market": { marketCoin: () => null, useCoinDetail: () => null }, "widgets/market/CoinLine": { CoinLine: () => null },
    "widgets/market/MarketRuns": { MarketRuns: () => null }, "widgets/market/Liquidations": { Liquidations: () => null },
    "ui/DataTable": { columns: () => ({ accessor: () => ({}) }), DataTable: () => null }, "ui/KeyValues": { KeyValues: () => null },
    "ui/Missing": { Missing: () => null }, "ui/Section": { CardGroup: () => null, Section: () => null }, "ui/TextButton": { TextButton: () => null } } });
  const { funding, change } = await namespace("lib/format.ts");
  const tone = (el) => html(el).match(/class="([^"]*)"/)[1];
  const x = -0.0000001;
  assert.equal(tone(createElement(Signed, { x: x * 100, digits: 4 }, funding(x))), "text-fg-muted");
  assert.equal(tone(createElement(Signed, { x: -0.04, digits: 1 }, change(-0.04, 1))), "text-fg-muted");
  assert.equal(tone(createElement(Signed, { x: -0.004 }, change(-0.004))), "text-fg-muted");
  assert.equal(tone(createElement(Signed, { x: -0.006 }, change(-0.006))), "text-pnl-down");
});
