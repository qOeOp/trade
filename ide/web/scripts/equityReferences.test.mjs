// The equity chart's reference lines (widgets/charts/equityReferences.ts): a backtest's read once a month, the
// straight line between two readings elsewhere; a paper run's kept as it is.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const { monthly } = await loader().namespace("widgets/charts/equityReferences.ts");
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
