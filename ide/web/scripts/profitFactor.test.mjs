// A run whose trades won and never lost has a profit factor without a finite value, not a missing one (model/account.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const { tradeStats } = await loader().namespace("model/account.ts");
const trade = (pnl) => ({ pnl, long: true, opened: 0, closed: 60_000, how: "other" });
const stats = (...pnl) => tradeStats({ start: null, end: 0, trades: pnl.map(trade) }, []).profitFactor;

test("profit factor: wins over losses, unbounded with no loss, missing with neither", () => {
  assert.equal(stats(30, -10), 3);
  assert.equal(stats(30, 5), Infinity);
  assert.equal(stats(), null);
  assert.equal(stats(-5), 0);
});
