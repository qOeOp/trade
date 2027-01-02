import assert from "node:assert/strict";
import { test } from "node:test";
import { namespace } from "./load.mjs";

globalThis.CSS ??= { escape: (s) => s };
const selected = [], focused = [];
const { walk } = await namespace("widgets/lineage/walk.ts", { stubs: { "state/selection": { select: (id, how) => selected.push([id, how.reveal]) } } });
// Rows as drawn, in no order; one version has no run, so the canvas does not hold it.
const nodes = [{ id: "c@1", row: 4, x: 9 }, { id: "a@1", row: 0, x: 1 }, { id: "unrun@1", row: 1, x: null }, { id: "b@1", row: 2, x: 3 }];
const at = (id) => ({ closest: () => id && { dataset: { id } } });
const press = (key, from, more = {}) => {
  selected.length = focused.length = 0;
  let stopped = false;
  const canvas = { contains: (x) => !x.menu, querySelector: (q) => ({ focus: () => focused.push(q.match(/data-id="(.*)"/)[1]) }) };
  walk({ key, target: at(null), currentTarget: canvas, preventDefault: () => { stopped = true; }, ...more }, nodes, from);
  return [selected[0]?.[0] ?? null, focused[0] ?? null, stopped];
};

test("↑ and ↓ select the drawn version on the next row, show it and give it the focus; at the ends they stay", () => {
  assert.deepEqual(press("ArrowDown", "a@1"), ["b@1", "b@1", true]);
  assert.equal(selected[0][1], true, "it comes into view");
  assert.deepEqual(press("ArrowUp", "c@1"), ["b@1", "b@1", true]);
  assert.deepEqual(press("ArrowUp", "a@1"), [null, null, true]);
  assert.deepEqual(press("ArrowDown", "c@1"), [null, null, true]);
  assert.equal(press("ArrowDown", "c@1", { target: at("a@1") })[0], "b@1", "from the focused version");
  assert.equal(press("ArrowDown", "b@1", { target: at("fold:a@1") })[0], "c@1", "a fold bar is no version");
  for (const none of [null, "unrun@1"]) assert.deepEqual([press("ArrowDown", none)[0], press("ArrowUp", none)[0]], ["a@1", "c@1"]);
});

test("another key, one with a modifier and one pressed in a version's menu are not the canvas's", () => {
  for (const [key, more] of [["Enter"], ["ArrowDown", { altKey: true }], ["ArrowDown", { metaKey: true }], ["ArrowDown", { target: { menu: true } }]]) {
    assert.deepEqual(press(key, "a@1", more), [null, null, false]);
  }
});
