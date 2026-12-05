// The backtest's Profit and loss bridge counts only closed cycles as trades (model/bridge.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const { bridge, cycleGross } = await loader().namespace("model/bridge.ts");
const account = { gross: 50, net: 45, open: 0, fees: 5, funding: 0 };

test("a cycle still open at the window's end lands in Other, not in its contract's winning trades", () => {
  const b = bridge(account, cycleGross([
    { symbol: "BTCUSDT", pnl: 28, gross: 30, open: false },
    { symbol: "ETHUSDT", pnl: 19, gross: 20, open: true },
  ]));
  assert.deepEqual(b.trades.map((s) => [s.key, s.value]), [["win:BTCUSDT", 30], ["other", 20]]);
});
