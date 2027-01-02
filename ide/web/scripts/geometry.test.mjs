import assert from "node:assert/strict";
import test from "node:test";
import { namespace } from "./load.mjs";

const { bounds, centredOn, elbowPath, home, MARK_CENTRE, NODE_HALF, panMs, positions: place, rescaled, ROW, unitFor } = await namespace(
  "widgets/lineage/geometry.ts", { sources: [], packages: [] });

const UNIT = 32, frame = (inset = UNIT / 2, head = 0) => ({ unit: UNIT, inset, head }), positions = (widget) => place(widget, UNIT);

const line = (start = 216) => ({
  axis: { max: start + 8 },
  rows: [{ id: "root@1", row: 0 }, { id: "child@1", row: 1 }],
  nodes: [{ id: "root@1", x: start, row: 0 }, { id: "child@1", x: start + 7, row: 1 }],
  trials: [{ x: start, candidate: "root@1" }, { x: start + 7, candidate: "child@1" }],
});

test("a line opens at its own content, however far along the axis it starts", () => {
  const widget = line(), mark = positions(widget).get("root@1");
  const viewport = centredOn(widget, [], mark, 1600, 800, frame());
  assert.equal(mark.x, 216 * UNIT);
  assert.equal(viewport.x, home(widget, [], frame()).x);
  assert.ok(mark.x + viewport.x >= 16 && mark.x + viewport.x <= 64,
    "the first mark sits near the left edge even in a wide canvas");
  assert.equal(viewport.y, 15);
  // The fold summary floats at the canvas's top edge (8px down, 22px tall): with its row kept, row 0 opens
  // below it, however narrow the canvas, and no pan brings row 0 back under it.
  for (const width of [307, 1600]) {
    const at = centredOn(widget, [], mark, width, 800, frame(UNIT / 2, ROW));
    assert.equal(at.y, home(widget, [], frame(UNIT / 2, ROW)).y);
    assert.ok(mark.y + at.y - NODE_HALF >= 8 + 22, "row 0 sits below the fold summary");
    assert.equal(bounds(widget, [], frame(UNIT / 2, ROW)).top + at.y, 0, "nothing above the kept row can be panned in");
  }
});

test("panning and return-to-start use the same content boundary", () => {
  for (const widget of [line(1), line(216)]) {
    const edge = bounds(widget, [], frame()), start = home(widget, [], frame());
    assert.equal(edge.left + start.x, 0);
    for (const width of [360, 1000, 2400]) {
      for (const mark of positions(widget).values()) {
        const viewport = centredOn(widget, [], mark, width, 600, frame());
        assert.ok(viewport.x + edge.left <= 0, "focus never exposes space before the line");
        assert.ok(viewport.x + Math.max(edge.right, edge.left + width) >= width,
          "focus never pans beyond the right content edge");
      }
    }
  }
});

test("old prechecks do not open empty canvas space; later reruns remain reachable", () => {
  const widget = line();
  widget.trials.push({ x: 210, candidate: "root@1" }, { x: 260, candidate: "child@1" });
  const edge = bounds(widget, [], frame());
  assert.equal(edge.left + home(widget, [], frame()).x, 0);
  assert.equal(edge.left, (216 - 0.5) * UNIT);
  assert.ok(edge.right > (260 + 0.5) * UNIT);
  assert.equal(widget.trials[2].x, 210, "the old precheck stays in the view");
});

test("the EMA budget line starts at its first drawn version, not its old precheck 212", () => {
  const widget = line(239);
  widget.trials.unshift({ x: 212, candidate: "root@1", purpose: "precheck" },
    { x: 236, candidate: "root@1", purpose: "precheck" });
  for (const width of [696, 1516, 2200]) {
    const at = centredOn(widget, [], positions(widget).get("root@1"), width, 800, frame());
    assert.equal(at.x, home(widget, [], frame()).x);
    assert.equal(239 * UNIT + at.x, 16);
    assert.equal(bounds(widget, [], frame()).left, 238.5 * UNIT);
  }
});

test("an unrun version drawn at its precheck still defines the visible left edge", () => {
  const widget = line(212);
  widget.nodes = [{ id: "root@1", x: 212, row: 0 }];
  widget.trials = [{ x: 212, candidate: "root@1", purpose: "precheck" }];
  assert.equal(bounds(widget, [], frame()).left, 211.5 * UNIT);
  assert.equal(212 * UNIT + home(widget, [], frame()).x, 16);
});

test("focus and Home reserve the shared value-axis gutter even in a narrow canvas", () => {
  const widget = line(239), inset = 96;
  for (const width of [160, 410, 696, 2200]) {
    const at = centredOn(widget, [], positions(widget).get("root@1"), width, 800, frame(inset));
    assert.equal(at.x, home(widget, [], frame(inset)).x);
    assert.equal(239 * UNIT + at.x, inset);
    assert.ok(239 * UNIT + at.x - 12 >= 80, "the first return bar clears the value-axis gutter");
  }
});

test("empty and unplaced graphs have finite bounds and home coordinates", () => {
  for (const nodes of [[], [{ id: "unrun@1", x: null, row: 0 }]]) {
    const widget = { axis: { max: 212 }, trials: [{ x: 212 }], nodes, rows: [] };
    assert.ok(Object.values(bounds(widget, [], frame())).every(Number.isFinite));
    assert.deepEqual(home(widget, [], frame()), { x: 16, y: 15 });
    assert.equal(positions(widget).size, 0);
  }
});

test("an edge to a child left of its parent goes round its node and enters its left edge like every edge", () => {
  // channel-breakout-15m-wait@3 is prechecked at trial 263, before its parent h20@3's run at 276.
  const parent = { x: 276 * UNIT, y: 10 * ROW }, child = { x: 263 * UNIT, y: 11 * ROW };
  const left = child.x - MARK_CENTRE, path = elbowPath(parent.x, parent.y + NODE_HALF, left, child.y);
  const runs = [...path.matchAll(/ (-?[\d.]+) H(-?[\d.]+)/g)].map((m) => ({ y: Number(m[1]), to: Number(m[2]) }));
  assert.equal(runs.length, 2, "one run along the gap, one into the child");
  assert.ok(runs[0].y < child.y - NODE_HALF && runs[0].to < left, "the first stays above the node and passes its left edge");
  assert.ok(path.endsWith(`${child.y} H${left}`), "the last ends at the child's left edge on its row, as every edge does");
  for (const r of [...path.matchAll(/Q(-?[\d.]+) (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)/g)].map((m) => Math.max(Math.abs(m[1] - m[3]), Math.abs(m[2] - m[4])))) {
    assert.ok(r >= 5, "every corner is rounded");
  }
  const right = elbowPath(parent.x, parent.y + NODE_HALF, 290 * UNIT - MARK_CENTRE, child.y);
  assert.ok(right.endsWith(`H${290 * UNIT - MARK_CENTRE}`), "a child to the right is still reached along its row");
});

test("a fold bar left of the first shown version is inside the content, so its toggle can be reached", () => {
  const widget = line(239);
  const fold = { id: "fold:a@1", x: 230.35, rangeLabel: "ma-trend@1 … @1" };
  const edge = bounds(widget, [fold], frame());
  assert.ok(edge.left <= fold.x * UNIT - MARK_CENTRE, "the bar's left edge is not cut off");
  assert.equal(edge.left + home(widget, [fold], frame()).x, 0);
  for (const width of [375, 1440]) {
    const at = centredOn(widget, [fold], positions(widget).get("child@1"), width, 800, frame());
    assert.ok(at.x <= -edge.left, "panning reaches the bar");
  }
  const far = { ...fold, x: 260.35 };
  assert.ok(bounds(widget, [far], frame()).right > far.x * UNIT + 160, "a bar right of every version keeps its label in reach");
});

test("a hidden canvas pans at once: its zoom transition over no extent would draw a NaN pan", () => {
  assert.deepEqual([panMs(0, 0, 350), panMs(1600, 0, 350), panMs(1600, 800, 350)], [0, 0, 350]);
});

test("the scale lets every name end inside the canvas while its trials have room, and never closes or opens further", () => {
  const nodes = Array.from({ length: 25 }, (_, i) => ({ id: `breakout-pullback@${i + 1}`, x: 40 + Math.round(i * 1.6), row: i }));
  const widget = { axis: { max: 78 }, rows: nodes, nodes, trials: [] };
  for (const [width, gutter] of [[940, 56], [1300, 56], [2400, 96]]) {
    const unit = unitFor(widget, [], gutter, width), { left, right } = bounds(widget, [], { unit, inset: gutter + unit / 2, head: 0 });
    assert.ok(Number.isInteger(unit) && unit >= 12 && unit <= 32);
    assert.ok(right - left <= width, `${right - left} px in ${width}`);
  }
  assert.equal(unitFor(widget, [], 56, 400), 12, "too narrow: it pans");
  assert.equal(unitFor(widget, [], 56, 4000), 32);
  assert.equal(unitFor({ ...widget, nodes: [] }, [], 56, 900), 32, "nothing drawn");
});

test("a new scale keeps the rows and the trial at the left, and shows nothing beyond the content", () => {
  const nodes = Array.from({ length: 30 }, (_, i) => ({ id: `a@${i + 1}`, x: 100 + i * 4, row: i }));
  const widget = { axis: { max: 220 }, rows: nodes, nodes, trials: [] }, wide = { unit: 32, inset: 96, head: 0 }, close = { unit: 24, inset: 92, head: 0 };
  const pan = { x: wide.inset - 130 * wide.unit, y: -200 };
  assert.deepEqual(rescaled(widget, [], pan, wide, 800, 400, close), { x: close.inset - 130 * close.unit, y: -200 });
  assert.deepEqual(rescaled(widget, [], home(widget, [], wide), wide, 800, 400, close), home(widget, [], close));
  assert.equal(unitFor(widget, [], 80, 0), 32, "hidden before it ever showed");
});
