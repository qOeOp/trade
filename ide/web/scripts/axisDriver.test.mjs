// The lineage canvas opens on the selected version and stays on it until the reader moves it (widgets/lineage/AxisDriver.tsx).
import assert from "node:assert/strict";
import test from "node:test";
import { hooks } from "./harness.mjs";
import { namespace } from "./load.mjs";

const box = (v) => ({ get: () => v, set: (next) => { v = next; } });
const nodes = Array.from({ length: 12 }, (_, i) => ({ id: `a@${i + 1}`, x: i + 1, row: i }));
const widget = { nodes, rows: nodes.map(({ id, row }) => ({ id, row })), trials: nodes.map(({ id, x }) => ({ x, candidate: id })), axis: { max: 12 }, trail: [{ candidate: "a@12" }] };
const positions = new Map(nodes.map((n) => [n.id, { x: n.x * 32, y: n.row * 30 }])), frame = { unit: 32, inset: 16, head: 0 }, folds = [];

async function canvas() {
  const runner = hooks({ effects: "deps" }), set = new Set(), selection = box("a@12");
  let view = { x: 0, y: 0, zoom: 1 }, size = { width: 900, height: 200 }, handled = { done: null, asked: null }, folding = "core";
  const flow = { viewportInitialized: true, getViewport: () => view, setViewport: (to) => { view = to; } };
  const store = { getState: () => ({ ...size, domNode: { getBoundingClientRect: () => size } }) };
  const { AxisDriver } = await namespace("widgets/lineage/AxisDriver.tsx", { stubs: {
    react: runner.react, "@xyflow/react": { useReactFlow: () => flow, useStoreApi: () => store, useViewport: () => view },
    "state/linking": { axisView: box(null), useExpandedBranches: () => set, useFocusRequest: () => null, useLineageMode: () => folding },
    "state/selection": { selection }, "state/shell": { shell: box({}), showToolWindow() {} } } });
  const draw = (over = {}) => { runner.render(AxisDriver, { widget, folds, positions, frame, size, handled, ...over }); return view.y; };
  return { draw, selection, resize: (height) => { size = { width: 900, height }; }, pan: (y) => { view = { ...view, y }; handled.on = undefined; },
    midway: () => { view = { ...view, y: view.y / 2 }; },
    inSight: () => { const y = positions.get(selection.get()).y + view.y; return y >= 0 && y <= size.height; }, fold: () => { folding = "all"; } };
}

test("a canvas laid out tall first and then made low still shows the selected version", async () => {
  const c = await canvas();
  c.resize(518); c.draw();
  assert.ok(c.inSight());
  c.resize(200); c.draw();
  assert.ok(c.inSight(), "placed again at its new height");
});

test("a canvas the reader moved keeps its rows at a new size, until the fold changes", async () => {
  const c = await canvas();
  c.draw(); c.pan(-20);
  c.resize(180); assert.equal(c.draw(), -20);
  assert.equal(c.draw({ frame: { ...frame, unit: 20 } }), -20, "and at a new scale");
  c.fold(); c.draw(); c.midway();
  c.resize(150); c.draw();
  assert.ok(c.inSight(), "a size that comes while the pan is under way");
});

test("another selected version does not move the canvas at the next size", async () => {
  const c = await canvas(), was = c.draw();
  c.selection.set("a@9");
  c.resize(190); assert.equal(c.draw(), was);
});
