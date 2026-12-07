// The figures the user judges a strategy by: target verdicts (model/semantics.ts), the Profit and loss
// bridge (model/bridge.ts) and a paper run's drawdown now (model/account.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const load = loader();
const { verdict } = await load.namespace("model/semantics.ts");
const { bridge } = await load.namespace("model/bridge.ts");
const { drawdownNow } = await load.namespace("model/account.ts");

test("a reading meets a minimum annual return at or above it and a maximum drawdown at or below it", () => {
  const targets = { annual_return: 0.2, max_drawdown: 0.2 };
  assert.deepEqual(verdict({ annual_return: 0.25, max_drawdown: 0.15 }, targets), { ret: true, dd: true });
  assert.deepEqual(verdict({ annual_return: 0.1, max_drawdown: 0.3 }, targets), { ret: false, dd: false });
  assert.deepEqual(verdict({ annual_return: 0.2, max_drawdown: 0.2 }, targets), { ret: true, dd: true });
  assert.deepEqual(verdict({ annual_return: null, max_drawdown: 0.1 }, null), { ret: null, dd: null });
});

test("the bridge takes fees off the gross: gross plus its costs is the net", () => {
  const account = { gross: 50, net: 41, open: 0, fees: 5, funding: -4 };
  const b = bridge(account, [{ symbol: "BTCUSDT", pnl: 45, gross: 50 }]);
  assert.deepEqual(b.costs.map((s) => [s.key, s.value]), [["funding", -4], ["fees", -5]]);
  assert.equal(b.gross + b.costs.reduce((sum, s) => sum + s.value, 0), b.net);
});

test("drawdown now is how far the last equity is below its highest point", () => {
  assert.equal(drawdownNow(1000, [[1, 1200], [2, 900]]), 0.25);
  assert.equal(drawdownNow(1000, [[1, 750]]), 0.25);
  assert.equal(drawdownNow(1000, []), null);
});
