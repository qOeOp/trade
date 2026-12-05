// The backtest's Profit and loss bridge (widgets/detail/StagePerformance.tsx) counts only closed cycles as trades.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const empty = () => null, pass = ({ children }) => createElement("div", null, children);

test("a cycle still open at the window's end lands in Other, not in its contract's winning trades", async () => {
  let drawn = null;
  const account = { starting: 1000, gross: 50, net: 45, open: 0, fees: 5, funding: 0, trades: [] };
  const cycles = [{ symbol: "BTCUSDT", pnl: 28, gross: 30, open: false }, { symbol: "ETHUSDT", pnl: 19, gross: 20, open: true }];
  const { StagePerformance } = await loader({ stubs: {
    "state/backtest": { useBacktest: () => ({ kind: "ready", b: { account, stats: {}, cycles, exposures: [], periods: null } }) },
    "state/runData": { useRunData: () => null },
    "state/shown": { useShown: () => ({ stage: "backtest", run: null, name: "v@1" }) },
    "state/stageReading": { useStageReading: () => false },
    "ui/Eased": { Eased: pass },
    "ui/Missing": { Skeleton: empty },
    "ui/Section": { CardGroup: pass, Section: pass },
    "widgets/paper/Calendar": { Calendar: empty },
    "widgets/paper/Bridge": { PnlBridge: ({ b }) => { drawn = b; return null; } },
    "widgets/paper/MarketExposure": { MarketExposure: empty, PeriodsAndRegimes: empty },
    "widgets/paper/Reliability": { CostsAndCapacity: empty, Reliability: empty },
    "widgets/paper/Performance": { Performance: empty },
  } }).namespace("widgets/detail/StagePerformance.tsx");
  renderToStaticMarkup(createElement(StagePerformance));
  assert.deepEqual(drawn.trades.map((s) => [s.key, s.value]), [["win:BTCUSDT", 30], ["other", 20]]);
});
