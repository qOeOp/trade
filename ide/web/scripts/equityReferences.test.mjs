// The equity chart's reference lines (widgets/charts/equityReferences.ts): a backtest's read once a month, the
// straight line between two readings elsewhere; a paper run's kept as it is.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const { namespace } = loader();
const { monthly } = await namespace("widgets/charts/equityReferences.ts");
const { EquityFills } = await namespace("widgets/charts/equityFills.ts");
const day = (iso) => ({ time: Date.parse(iso) / 1000, day: true });
const DAYS = ["2024-01-29", "2024-01-30", "2024-01-31", "2024-02-01", "2024-02-28", "2024-02-29", "2024-03-01"].map(day);

test("a backtest's reference is read at its first and last value and each month's last day", () => {
  const { values, read } = monthly(DAYS, [100, 500, 120, 900, 0, 150, 130]);
  assert.deepEqual(read, [true, false, true, false, false, true, true]);
  assert.deepEqual(values.map(Math.round), [100, 110, 120, 130, 140, 150, 130], "straight between the readings");
});

test("a missing value ends the line, and it starts anew after it", () => {
  const { values, read } = monthly(DAYS, [null, 100, 120, 130, null, 150, null]);
  assert.deepEqual(values, [null, 100, 120, 130, null, 150, null]);
  assert.deepEqual(read, [false, true, true, true, false, true, false]);
});

test("a paper run's reference keeps every value and has no readings to mark", () => {
  const minutes = [0, 60, 120].map((time) => ({ time })), given = [100, 90, 110];
  assert.deepEqual(monthly(minutes, given), { values: given, read: [false, false, false] });
});

/** The reference lines drawn over `view` (logical) with the value axis fitted to equity's `range`: each stroke's points
 *  (its y a value, a pixel a point and a value) and dash. */
function drawn(points, readings, view, range) {
  const strokes = [];
  let dash = [];
  globalThis.Path2D = class { at = []; moveTo(x, y) { this.at.push([x, y]); } lineTo(x, y) { this.at.push([x, y]); } arc() { this.round = true; } };
  const c = { canvas: { width: 1000 }, save() {}, restore() {}, beginPath() {}, rect() {}, clip() {}, fill() {},
    setLineDash(d) { dash = d; }, stroke(p) { if (!p.round && p.at.length) strokes.push({ at: p.at, dashed: dash.length > 0 }); } };
  const fills = new EquityFills(() => ({ top: 0, bottom: 1 })), look = { line: "#111111", fill: "#ffffff" };
  const time = { getVisibleLogicalRange: () => view, logicalToCoordinate: (i) => (i - view.from) * 10 };
  fills.attached({ chart: { timeScale: () => time }, series: { applyOptions() {}, priceToCoordinate: (v) => v }, requestUpdate() {} });
  fills.set(points, readings, {}, look, look);
  fills.reach(range, view);
  fills.references.paneViews()[0].renderer().draw({ useBitmapCoordinateSpace: (f) => f({ context: c, bitmapSize: { width: 1000, height: 1 }, horizontalPixelRatio: 1, verticalPixelRatio: 1 }) });
  return strokes;
}
const from = Date.parse("2024-01-01") / 1000, days = Array.from({ length: 90 }, (_, i) => ({ time: from + i * 86_400, day: true, value: i === 35 ? 12_000 : 10_000 }));
const flat = new Map(days.map((p) => [p.time, { hold: 11_500, basket: 11_200 }]));

test("within the range the value axis fits, a reference is drawn at its own value, at a view's edge too", () => {
  const [basket, hold] = drawn(days, flat, { from: 35.4, to: 70 }, { minValue: 10_000, maxValue: 12_000 });
  assert.ok(hold.at.every(([, y]) => y === 11_500) && basket.at.every(([, y]) => y === 11_200));
  const past = drawn(days, flat, { from: 35.4, to: 70 }, { minValue: 10_000, maxValue: 10_100 })[1];
  assert.ok(past.at.every(([, y]) => y > 10_100 && y < 10_200), "past it, in the coarser band above");
});

test("the basket is dashed while none of its rings is in view", () => {
  const range = { minValue: 10_000, maxValue: 12_000 };
  const month = drawn(days, flat, { from: 35, to: 50 }, range), more = drawn(days, flat, { from: 20, to: 70 }, range);
  assert.deepEqual([month, more].map((s) => s.map((l) => l.dashed)), [[true, false], [false, false]]);
});

test("the reference lines are drawn over the equity line's shadow and the drawdowns' hatching, and under the line", async () => {
  const attached = [], given = (o) => new Proxy(o, { get: (_, k) => o[k] ?? (() => none) }), none = given({});
  const series = given({ attachPrimitive: (p) => attached.push(p) }), chart = given({ addSeries: () => series });
  const theme = { ...await namespace("widgets/charts/chartTheme.ts"), chartOptions: () => ({}) };
  const stubs = { "widgets/charts/chartTheme": theme, "lightweight-charts": { ...await import("lightweight-charts"), createChart: () => chart } };
  const { equityApi } = await loader({ stubs }).namespace("widgets/charts/equityApi.ts");
  const references = {}, { layers, notes } = equityApi({}, { references, attach() {}, foot: () => 0 }, () => ({ points: [], shown: -1, starting: 0 }));
  const order = [notes, layers.shadow, references, layers];
  assert.deepEqual(attached.filter((p) => order.includes(p)).map((p) => order.indexOf(p)), [0, 1, 2, 3]);
});
