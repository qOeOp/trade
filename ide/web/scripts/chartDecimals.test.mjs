// The candle chart's price decimals (#6592) and what it says with no bar: a contract no order names has its bars'
// decimals, a journal's prices printed at the contract's own, the backtest's and Live's read as numbers.
import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { test } from "node:test";
import { loader } from "./load.mjs";

const SYMBOL = "1000PEPEUSDT", empty = () => null;
const bar = (price) => ({ kind: "bar", ts_event: 60e9, instrument_id: `${SYMBOL}-PERP.BINANCE`, open: price, high: price, low: price, close: price, volume: "1" });

async function chart({ bars = [], lines = [], state = "running", candles = null, readings = { started_ns: 1 } }) {
  let props = null;
  const { ChartCard } = await loader({ stubs: {
    "state/atom": { useAtom: () => "trades" }, "state/compare": { useComparison: () => null }, "state/paperStream": { tradesTab: {} },
    "state/backtest": { backtestNote: empty }, "state/backtestBars": { barsNote: empty, useBacktestBars: empty, useBuyAndHold: () => ({ closes: null, note: null }) },
    "model/stage": { chartHistory: (stage, stretches, backtest) => ({ stretches: stage === "backtest" ? [] : stretches, backtest }) },
    "ui/TextButton": { TextButton: empty }, "widgets/charts/ChartSkeleton": { ChartSkeleton: empty }, "widgets/charts/EquityChart": { EquityChart: empty },
    "widgets/charts/ChartSwitches": { ChartSwitches: empty }, "widgets/paper/Observation": { Observation: empty },
    "widgets/charts/equityStretches": { continuous: empty, stretchName: () => "" },
    "widgets/charts/backtestCandles": { leadOf: () => ({ candles, blanks: [], cycles: [], span: {} }) },
    "widgets/charts/CandleChart": { CandleChart: (p) => { props = p; return null; } },
  } }).namespace("widgets/paper/ChartCard.tsx");
  const run = { paper_id: 1, candidate: "a@1", state, symbols: [SYMBOL], readings };
  const s = { symbol: SYMBOL, lines, bars, loaded: true, answered: true, state: null, seal: null, readings: null };
  const stretches = [{ chain: [run], selected: true, run, piece: { bars, lines, readings: { equity: [[1, 1]] }, seal: null } }];
  renderToStaticMarkup(createElement(ChartCard, { version: "a@1", run, view: SYMBOL, s, a: null, fills: [], stretches, trial: candles && 7,
    backtest: candles && { kind: "ready", body: { market: "2026-12-01", cycles: [], starting: 1 } }, testing: candles !== null, paper: null }));
  return props;
}

test("a paper run's candles take their bars' decimals before any order", async () => {
  assert.equal((await chart({ bars: [bar("0.0131200")] })).places, 7);
  const order = { kind: "order", type: "OrderFilled", client_order_id: "O-1", instrument_id: `${SYMBOL}-PERP.BINANCE`, last_px: "0.0131205", last_qty: "100" };
  assert.equal((await chart({ lines: [order] })).places, 7);
  assert.equal((await chart({})).places, 2, "nothing says");
});

test("a backtest's candles take the most decimals their prices need", async () => {
  const candle = (close) => ({ time: 0, open: 0.013, high: 0.0134, low: 0.0129, close, volume: 1 });
  assert.equal((await chart({ candles: [candle(0.0133849), candle(0.0133)] })).places, 7);
  assert.equal((await chart({ candles: [{ time: 0, open: 64000, high: 64100.5, low: 63999, close: 64000, volume: 1 }] })).places, 1);
});

test("a run that ended without a bar is not waiting for one", async () => {
  const states = {};
  for (const state of ["running", "stopping", "ended", "unsealed", "sealed"]) states[state] = (await chart({ state })).ended;
  assert.deepEqual(states, { running: false, stopping: false, ended: true, unsealed: true, sealed: true });
  assert.equal((await chart({ state: "unsealed", readings: null })).ended, false, "declared, its container not made yet: it is starting");
  const { CandleChart } = await loader({ stubs: {
    "state/atom": { useAtom: () => null }, "state/timeZone": { useTimeZone: () => "UTC" }, "state/theme": { useResolvedTheme: () => "dark" },
    "state/paperStream": { chartFocus: {}, pickedDay: {} }, "ui/Tip": { TIP_BOX: "" }, "widgets/charts/CandleLegend": { CandleLegend: empty },
    "widgets/charts/candleController": { CandleController: class { notes = {}; } }, "widgets/charts/stretchKeys": { stretchKey: empty },
  } }).namespace("widgets/charts/CandleChart.tsx");
  const said = (ended) => renderToStaticMarkup(createElement(CandleChart, { symbol: SYMBOL, bars: [], lead: null, stretches: [], ended, started: 60_000 }));
  assert.match(said(true), /The run ended without a 1000PEPEUSDT bar</);
  assert.match(said(false), /Waiting for the first 1000PEPEUSDT bar · started /);
});
