// A contract chart's price levels pinned at the pane's edge stack inside the pane (widgets/paper/levels.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const { Levels } = await loader({ packages: [] }).namespace("widgets/paper/levels.ts");
const FOOT = 300;
const level = (price) => ({ id: `l${price}`, price, color: "", parts: [], pinned: "", axis: `${price}`, tag: "", tagText: "", line: true });
/** The levels' tags (px) on a 300 px pane where price p sits at 1000 − 10p: 70 and above is inside it. */
function tags(prices, last = null) {
  const levels = new Levels();
  levels.attached({ chart: { paneSize: () => ({ height: FOOT }) }, series: { priceToCoordinate: (p) => 1000 - 10 * p }, requestUpdate: () => {} });
  levels.set(prices.map(level), { island: "", font: "12px mono" }, last === null ? null : level(last));
  return levels.tags();
}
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
