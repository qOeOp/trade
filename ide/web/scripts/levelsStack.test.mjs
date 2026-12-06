// A contract chart's price levels stack inside the pane, clear of a live last price's countdown, and a last price off the scale is
// pinned with an arrow to it (widgets/paper/levels.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const { Levels } = await loader({ packages: [] }).namespace("widgets/paper/levels.ts");
const FOOT = 300;
const level = (price, edge) => ({ id: `l${price}`, price, color: "", parts: [], pinned: "", axis: `${price}`, tag: "", tagText: "", line: true,
  ...(edge ? { edge: { tag: "e", tagText: "e" } } : {}) });
/** The levels on a 300 px pane where price p sits at 1000 − 10p: 70 and above is inside it. */
function make(prices, last = null, countdown = null) {
  const levels = new Levels();
  levels.attached({ chart: { paneSize: () => ({ height: FOOT }) }, series: { priceToCoordinate: (p) => 1000 - 10 * p }, requestUpdate: () => {} });
  levels.set(prices.map((p) => level(p)), { island: "", font: "12px mono" }, last === null ? null : level(last, true));
  levels.countdown(countdown);
  return levels;
}
/** The levels' tags (px). */
const tags = (prices, last = null, countdown = null) => make(prices, last, countdown).tags();
const inside = (ys) => ys.every((y) => y >= 0 && y <= FOOT);
const apart = (ys) => ys.slice(1).every((y, i) => y - ys[i] >= 20);

test("several levels pinned at the foot climb back from it, with or without a last price", () => {
  for (const last of [null, 80]) {
    const ys = tags([5, 6, 7], last);
    assert.ok(inside(ys), `${ys} (last ${last})`);
    assert.ok(apart(ys), `${ys} (last ${last})`);
    if (last !== null) assert.ok(ys.includes(200), "the last price's tag stays on its price");
  }
});

test("several levels pinned at the top come back down past the last price's tag only as far as needed", () => {
  const ys = tags([120, 130, 140], 80);
  assert.ok(inside(ys), `${ys}`);
  assert.ok(apart(ys), `${ys}`);
  assert.ok(ys.includes(200));
});

test("levels inside the pane keep their place", () => {
  assert.deepEqual(tags([90, 75, 72]), [100, 250, 280]);
});

test("a live last price's countdown keeps the next tag below clear of it", () => {
  // The last price's tag at 200, its countdown a tag's height (17) under it, the level at 215 pushed past both.
  assert.deepEqual(tags([78.5], 80, "0:42"), [200, 217, 237]);
  assert.deepEqual(tags([78.5], 80), [200, 220], "with no countdown, only a pitch apart");
});

test("a last price off the scale is pinned at that edge with an arrow to it", () => {
  const text = (last) => make([], last).priceAxisViews().map((v) => v.text());
  assert.deepEqual(text(150), ["↑ 150"]);
  assert.deepEqual(text(50), ["↓ 50"]);
  assert.deepEqual(text(80), ["80"]);
  const pinned = make([], 150, "0:42");
  assert.deepEqual([pinned.tags(), pinned.priceAxisViews().map((v) => v.text())], [[8.5], ["↑ 150"]], "no countdown under a pinned last price");
});
