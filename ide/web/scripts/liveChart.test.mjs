import assert from "node:assert/strict";
import { test } from "node:test";
import { hooks } from "./harness.mjs";
import { namespace } from "./load.mjs";

const model = await namespace("model/liveChart.ts"), { liveChart } = model;
const { chartLevels } = await namespace("widgets/charts/chartLevels.ts");

const MIN = 60_000, T = Date.UTC(2026, 10, 6, 20, 3), ns = (ms) => String(BigInt(ms) * 1_000_000n);
const order = (type, ms, extra = {}) => ({ event_type: type, ts_event: ns(ms), observed_ns: ns(ms + 40), event_ref: { source: "native", cursor: `${type}:${ms}` },
  instrument_id: "BTCUSDT-PERP.BINANCE", ...extra });
const run = (over = {}) => ({ id: "run", symbols: ["BTCUSDT"], running: false, observedNs: { account: ns(T - 20_000), terminal: ns(T + 41_000) },
  orders: [order("OrderInitialized", T, { order_side: "SELL", order_type: "LIMIT", price: "75838.20", quantity: "0.001" }),
    order("OrderFilled", T + 3_000, { order_side: "SELL", order_type: "LIMIT", last_px: "75893.00", last_qty: "0.001" }),
    order("OrderFilled", T + 31_000, { order_side: "BUY", order_type: "MARKET", last_px: "75886.0", last_qty: "0.001" })], positions: [], ...over });

test("a stopped run's chart spans an hour either side of its account check and terminal event, with its native fills unnetted", () => {
  const c = liveChart(run(), T + 86_400_000);
  assert.deepEqual([c.symbol, c.running, c.from, c.to], ["BTCUSDT", false, T - 61 * MIN, T + 61 * MIN]);
  assert.deepEqual(c.fills.map((f) => [f.buy, f.px, f.qty, f.opening, f.exit]), [[false, 75893, 0.001, null, null], [true, 75886, 0.001, null, null]],
    "Live sums no fills, so none is called an entry or an exit");
  assert.deepEqual([c.places, c.size], [2, 3]);
});

test("a running run reaches now; nothing placing a run in time draws no chart; a long run keeps its last three days", () => {
  const now = T + 10 * MIN + 5_000;
  const c = liveChart(run({ running: true, observedNs: { account: ns(T - 20_000), terminal: null } }), now);
  assert.equal(c.running, true);
  assert.equal(c.to, T + 12 * MIN, "the minute forming now and the next, never an hour ahead");
  assert.equal(c.fills.length, 2);
  assert.equal(liveChart(run({ orders: [order("OrderFilled", T, { order_side: "BUY", last_qty: "0.001", last_px: null })] }), now).fills.length, 0, "a fill with no price places nothing");
  assert.equal(liveChart(run({ orders: [], observedNs: { account: null, terminal: null } }), now), null);
  assert.equal(liveChart(run({ symbols: null }), now), null);
  const long = liveChart(run({ observedNs: { account: ns(T - 10 * 86_400_000), terminal: ns(T + 41_000) } }), T + 86_400_000);
  assert.equal(long.to - long.from, 3 * 86_400_000);
});

test("a run on several contracts charts the one asked for, with only its own fills and decimals, over the run's window", () => {
  const two = run({ symbols: ["BTCUSDT", "ETHUSDT"], orders: [...run().orders,
    order("OrderFilled", T + 9_000, { instrument_id: "ETHUSDT-PERP.BINANCE", order_side: "BUY", last_px: "2500.123", last_qty: "0.0100" })] });
  const btc = liveChart(two, T + 86_400_000), eth = liveChart(two, T + 86_400_000, "ETHUSDT");
  assert.equal(btc.symbol, "BTCUSDT", "the first contract by default");
  assert.deepEqual([eth.symbol, eth.fills.length, eth.fills[0].px, eth.places, eth.size], ["ETHUSDT", 1, 2500.123, 3, 4]);
  assert.deepEqual([eth.from, eth.to], [btc.from, btc.to]);
  assert.equal(btc.fills.length, 2);
  assert.equal(liveChart(two, T, "SOLUSDT"), null, "a contract the run does not trade");
});

test("a position the stop check found without its stop is a level on the contract's chart, with the warning in its own words", () => {
  const colors = { fg: "fg", up: "up", down: "down", muted: "muted", pnlUp: "pnlUp", pnlDown: "pnlDown", fail: "fail", position: "position", tag: "tag" };
  const level = (held) => chartLevels({ orders: [], held, mark: 75_000, places: 1, size: 3, c: colors }).find((l) => l.id === "average");
  const parts = (held) => level(held).parts.map((p) => [p.text, p.color]);
  assert.deepEqual(parts({ long: true, quantity: 0.002, average: 75_893, pnl: null, warn: "No stop" }), [["Long", "up"], ["0.002", "fg"], ["No stop", "fail"]]);
  assert.deepEqual(parts({ long: true, quantity: 0.002, average: 75_893, pnl: null }), [["Long", "up"], ["0.002", "fg"]], "no warning, as every other chart draws it");
  assert.equal(level({ long: true, quantity: 0.002, average: 75_893, pnl: null, warn: "No stop" }).price, 75_893);
});

test("a Hedge pair's level names the leg the capsule shows: the one without its stop, else the first (#3949)", () => {
  const { liveLevel } = model;
  const pos = (id, ms, side, qty, px) => ({ event_type: "PositionOpened", ts_event: ns(ms), observed_ns: ns(ms), instrument_id: "BTCUSDT-PERP.BINANCE", position_id: id, side, signed_qty: qty, avg_px_open: px });
  const pair = run({ running: true, positions: [pos("P1", T, "LONG", "0.002", "75000"), pos("P2", T + 1000, "SHORT", "-0.001", "75100")] });
  const gap = (side) => ({ word: "Holding, no stop", tone: "fail", body: "", note: null, gaps: [{ symbol: "BTCUSDT", side, position: "0.001", stops: "0" }] });
  assert.deepEqual(liveLevel({ ...pair, heldAlert: gap("SHORT") }, "BTCUSDT"), { long: false, quantity: 0.001, average: 75100, pnl: null, warn: "No stop" });
  assert.deepEqual(liveLevel({ ...pair, heldAlert: gap("LONG") }, "BTCUSDT"), { long: true, quantity: 0.001, average: 75000, pnl: null, warn: "No stop" });
  assert.deepEqual(liveLevel(pair, "BTCUSDT"), { long: true, quantity: 0.002, average: 75000, pnl: null });
  assert.equal(liveLevel({ ...pair, ended: true }, "BTCUSDT"), null, "an ended run holds no level");
});

test("a running run's minutes follow the page's polls, and are read again once its environment is known (#6963, #6966)", async () => {
  const h = hooks({ effects: "deps" }), asked = [], polls = [];
  const { LiveChart } = await namespace("widgets/live/LiveChart.tsx", { stubs: { react: h.react,
    "widgets/charts/CandleChart": { CandleChart: () => null }, "widgets/charts/ChartSkeleton": { ChartSkeleton: () => null },
    "lib/barsApi": { fetchMinutes: async (_place, environment) => { asked.push(environment); return { kind: "bars", bars: [] }; } },
    "lib/polled": { polled: (read, ms) => { polls.push(ms); return { read, stop: () => polls.push("stopped") }; } } } });
  const going = (environment) => run({ running: true, environment, observedNs: { account: ns(T - 20_000), terminal: null } });
  h.settle(LiveChart, { run: going(null), symbol: "BTCUSDT" });
  assert.deepEqual([asked, polls], [[], [MIN]]);
  h.settle(LiveChart, { run: going("demo"), symbol: "BTCUSDT" });
  assert.deepEqual(asked, ["demo"]);
  h.settle(LiveChart, { run: run({ environment: "demo" }), symbol: "BTCUSDT" });
  assert.deepEqual(polls, [MIN, "stopped"]);
});
