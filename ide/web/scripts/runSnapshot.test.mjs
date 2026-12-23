// A run as the desktop and the phone show it (model/runSnapshot.ts): what Live's native events and the paper listing say is
// held, working and used of the loss threshold. A wrong row here is a wrong position on a phone holding real money.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const { liveHeld, liveWorking, liveSnapshot, lastFill, liveMoney, liveStatus, paperHeld, paperIssues, paperEquity, marked, protects, away, runsDot } = await loader().namespace("model/runSnapshot.ts");

const T = Date.UTC(2026, 10, 11, 0, 10), ns = (ms) => String(BigInt(ms) * 1_000_000n);
const row = (type, ms, extra = {}) => ({ event_type: type, ts_event: ns(ms), observed_ns: ns(ms), event_ref: { source: "native", cursor: `${type}:${ms}` },
  instrument_id: "BTCUSDT-PERP.BINANCE", ...extra });
const run = (over = {}) => ({
  id: "r1", candidate: "rsi@1", running: true, ended: false, symbols: ["BTCUSDT"], observedNs: { account: ns(T), terminal: null },
  brake: { ratio: 0.15, start: 90, peak: 100 }, hostState: "running", stopRequested: false,
  equity: { budget: 90, minutes: [[1, 90], [2, 88.5], [3, null], [4, 91.84]] },
  orders: [row("OrderAccepted", T, { client_order_id: "E-1", order_side: "SELL", order_type: "LIMIT", price: "74700", quantity: "0.002" }),
    row("OrderFilled", T + 1000, { client_order_id: "E-1", order_side: "SELL", last_px: "74652.3", last_qty: "0.002" }),
    row("OrderAccepted", T + 2000, { client_order_id: "S-1", order_side: "BUY", order_type: "STOP_MARKET", trigger_price: "75880.0", quantity: "0.002" }),
    row("OrderAccepted", T + 3000, { client_order_id: "E-2", order_side: "BUY", order_type: "LIMIT", price: "70000", quantity: "0.002" }),
    row("OrderCanceled", T + 4000, { client_order_id: "E-2" })],
  positions: [row("PositionOpened", T + 1000, { position_id: "P-1", side: "SHORT", signed_qty: "-0.002", avg_px_open: "74652.3" }),
    row("PositionOpened", T - 9000, { position_id: "P-0", side: "LONG", signed_qty: "0.001", avg_px_open: "70000" }),
    row("PositionClosed", T - 5000, { position_id: "P-0", side: "FLAT", signed_qty: "0" })],
  ...over,
});

test("a Live run holds what its positions' latest native events leave open, and works what its orders' have not ended", () => {
  assert.deepEqual(liveHeld(run()).map((h) => [h.symbol, h.long, h.qty, h.entry]), [["BTCUSDT", false, 0.002, 74652.3]]);
  assert.deepEqual(liveWorking(run()).map((o) => [o.key, o.buy, o.type, o.trigger]), [["S-1", true, "stop market", 75880]],
    "the filled entry and the cancelled one are not working");
  // The control says which orders have not ended (live/views.py) and what their fills left of them.
  const said = (open, left) => run({ orders: [row("OrderAccepted", T, { client_order_id: "S", order_side: "BUY", order_type: "STOP_MARKET", trigger_price: "75880", quantity: "0.003", open, left }),
    row("OrderFilled", T + 1000, { client_order_id: "S", order_side: "BUY", last_qty: "0.001", open, left })] });
  assert.deepEqual(liveSnapshot(said(true, "0.002")).stops.map((o) => [o.key, o.qty, o.type]), [["S", 0.002, "stop market"]], "a stop filled in part still protects");
  assert.deepEqual(liveSnapshot(said(true, "0.002")).held.map((h) => h.stops), [[75880]]);
  assert.deepEqual(liveWorking(said(false)), []);
  const limit = [row("OrderAccepted", T, { client_order_id: "L", order_side: "SELL", order_type: "LIMIT", price: "74700", quantity: "0.002", open: true, left: "0.001" }),
    row("OrderFilled", T + 1000, { client_order_id: "L", order_side: "SELL", last_qty: "0.001", open: true, left: "0.001" })];
  assert.deepEqual(liveSnapshot(run({ orders: limit })).entries.map((o) => [o.key, o.qty, o.type, o.price]), [["L", 0.001, "limit", 74700]]);
  // A control of another release that does not say: the order is shown as one that may have filled, never as a stop in place.
  const unsaid = liveSnapshot(said());
  assert.deepEqual([unsaid.stops, unsaid.held.map((h) => h.stops), unsaid.entries.map((o) => [o.key, o.type])], [[], [[]], [["S", "stop market (may have filled)"]]]);
  const rest = run({ orders: [...said().orders, row("OrderFilled", T + 2000, { client_order_id: "S", order_side: "BUY", last_qty: "0.002" })] });
  assert.deepEqual(liveWorking(rest), [], "filled whole in two fills");
  const late = (orders) => liveWorking(run({ orders: [...orders, row("OrderCancelRejected", T + 3000, { client_order_id: "S" })] })).map((o) => o.key);
  assert.deepEqual([late(rest.orders), late(said().orders)], [[], ["S"]], "a cancel refused after the last fill opens nothing again");
  assert.deepEqual(lastFill(run()), { ms: T + 1000, symbol: "BTCUSDT", buy: false, qty: 0.002, px: 74652.3 });
});

test("a Live run holds each position its latest event leaves open, beside another closed on the same contract, and nothing once ended", () => {
  // A Hedge account: P1 long stays open while a short P2 on the same contract opens and closes after it.
  const hedge = run({ positions: [row("PositionOpened", T, { position_id: "P1", side: "LONG", signed_qty: "0.002", avg_px_open: "75000" }),
    row("PositionOpened", T + 1000, { position_id: "P2", side: "SHORT", signed_qty: "-0.001", avg_px_open: "75100" }),
    row("PositionClosed", T + 2000, { position_id: "P2", side: "FLAT", signed_qty: "0" })] });
  assert.deepEqual(liveHeld(hedge).map((h) => [h.key, h.symbol, h.long]), [["P1", "BTCUSDT", true]]);
  // Every ended state is flat at Binance, and one ended by venue_flat may lack the close in its records.
  assert.deepEqual(liveHeld(run({ running: false, ended: true })), [], "an ended run holds nothing, whatever its last position event left");
  const ended = liveSnapshot(run({ running: false, ended: true }));
  assert.deepEqual([ended.held, ended.working, ended.stops, ended.entries], [[], [], [], []], "nor any order: a stop it last saw accepted is not an open order");
});

test("the drawdown is from the highest equity; the deepest stays; the run stops the brake below the highest", () => {
  assert.deepEqual(liveMoney(run()), { start: 90, equity: 91.84, result: 91.84 - 90, peak: 100, drawdown: 100 - 91.84, deepest: 1.5,
    room: 15, stopsAt: 85 });
  assert.equal(liveMoney(run({ equity: null, brake: { ratio: null, start: null, peak: null } })), null, "no start, no figures");
});

test("a Live run's state reads as one word: unresolved before anything else, a requested stop while it runs", () => {
  assert.equal(liveStatus(run()).word, "Running");
  assert.equal(liveStatus(run({ stopRequested: true })).word, "Stopping");
  assert.deepEqual(liveStatus(run({ heldNotice: "held" })), { word: "Holding", tone: "misses" });
  assert.equal(liveStatus(run({ running: false, hostState: "unresolved" })).tone, "fail");
  // A hold whose check did not pass says what is wrong in the word and shows the hue of a missing stop; a covered hold keeps its look.
  const noStop = { word: "Holding, no stop", tone: "fail", body: "has a position with NO STOP at Binance: BTCUSDT LONG 0.002 (stops 0)." };
  assert.deepEqual(liveStatus(run({ heldNotice: "held", heldAlert: noStop })), { word: "Holding, no stop", tone: "fail" });
  assert.deepEqual(liveStatus(run({ heldNotice: "held", heldAlert: { ...noStop, word: "Holding, cancelling entries", tone: "misses" } })), { word: "Holding, cancelling entries", tone: "misses" });
  assert.equal(liveStatus(run({ heldNotice: "held", heldAlert: noStop, stopRequested: true })).word, "Stopping");
  assert.equal(liveStatus(run({ running: false, ended: true, hostState: "clean_stopped" })).word, "Ended");
});

test("the Runs dot, desktop and phone alike: red for an unresolved Live run or a silent paper daemon, green while either runs", () => {
  const idle = { runs: [], running: 0 };
  assert.equal(runsDot([run({ running: false, hostState: "unresolved" })], idle, "present"), "fail");
  assert.equal(runsDot([], idle, "offline"), "fail");
  assert.equal(runsDot([run()], idle, "present"), "meets");
  assert.equal(runsDot([run({ heldNotice: "held", heldAlert: { word: "Holding, no stop", tone: "fail", body: "" } })], idle, "present"), "fail", "a hold with a position and no stop");
  assert.equal(runsDot([run({ heldNotice: "held", heldAlert: { word: "Holding, cancelling entries", tone: "misses", body: "" } })], idle, "present"), "meets");
  assert.equal(runsDot([run({ heldNotice: "held" })], idle, "present"), "meets", "a hold whose stops are in place");
  assert.equal(runsDot([], { runs: [], running: 1 }, "present"), "meets");
  assert.equal(runsDot([run({ running: false, ended: true })], null, "absent"), undefined);
});

test("a paper run's card reads the listing: its held positions, its issues and its outline in seconds", () => {
  const paper = { paper_id: 8, symbols: ["BTCUSDT"], total_return: null, readings: {
    starting_balance_usdt: "100000", final_equity_usdt: "100390.18", total_return: 0.0039, missing_bars: 58, late_bars: 0, exceptions: 1, protection_gaps: 0,
    outline: [[1_700_000_000_000_000_000, 100000], [1_700_000_060_000_000_000, 100390.18]],
    held: { minute_ns: 1, orders: [], positions: [{ position_id: "P", instrument_id: "BTCUSDT-PERP.BINANCE", signed_qty: "-0.400", avg_px_open: "74652.30", mark: "73657.7", unrealized_pnl: "397.84", realized_pnl: "0" }] } } };
  assert.deepEqual(paperHeld(paper).map((h) => [h.long, h.qty, h.pnl, h.mark]), [[false, 0.4, 397.84, 73657.7]]);
  assert.deepEqual(paperIssues(paper).map((i) => i.text), ["58 missing bars", "1 exception"]);
  assert.deepEqual(paperEquity(paper), { starting: 100000, equity: 100390.18, ret: 0.0039, points: [[1_700_000_000, 100000], [1_700_000_060, 100390.18]] });
  assert.deepEqual(paperHeld({ ...paper, readings: { ...paper.readings, held: null } }), [], "before the runner's first state");
  const sealed = { paper_id: 9, total_return: -0.05, seal: { starting_balance_usdt: "10000", final_equity_usdt: "9500" } };
  assert.deepEqual(paperEquity(sealed), { starting: 10000, equity: 9500, ret: -0.05, points: [] }, "a sealed run's listing has no readings: its seal's start");
});

test("a Live position is marked at its venue's mark price, its stop found on the other side and its distance from the mark", () => {
  const short = { key: "P", symbol: "BTCUSDT", long: false, qty: 0.002, entry: 74652.3, mark: null, pnl: null };
  const [m] = marked([short], { ETHUSDT: 2000, BTCUSDT: 73652.3 });
  assert.equal(m.mark, 73652.3);
  assert.ok(Math.abs(m.pnl - 2) < 1e-9, "a short gains as the price falls");
  assert.deepEqual(marked([short], undefined).map((h) => [h.mark, h.pnl]), [[null, null]], "no mark, no estimate");
  const stop = { key: "S", symbol: "BTCUSDT", buy: true, qty: 0.002, type: "stop market", trigger: 75880, price: null, reduceOnly: true };
  assert.equal(protects({ ...stop, buy: false }, [short]), false, "a sell stop does not protect a short");
  assert.equal(protects(stop, [short]), true);
  assert.ok(Math.abs(away(75880, 73652.3) - 0.030245) < 1e-5);
});

test("a Live run's snapshot gives each position the stop protecting it and keeps entries apart from stops", () => {
  const open = run({ orders: [...run().orders, row("OrderAccepted", T + 5000, { client_order_id: "E-3", order_side: "SELL", order_type: "LIMIT", price: "80000", quantity: "0.002" })] });
  const s = liveSnapshot({ ...open, marks: { BTCUSDT: 73652.3 } });
  assert.deepEqual(s.held.map((h) => [h.symbol, h.stops, h.mark]), [["BTCUSDT", [75880], 73652.3]]);
  assert.deepEqual([s.stops.map((o) => o.key), s.entries.map((o) => o.key), s.fills], [["S-1"], ["E-3"], 1]);
  assert.equal(s.money.stopsAt, 85, "the brake is the run's number, not a figure read back from its facts");
});

test("a position protected by two working stops keeps both triggers, nearest the mark first", () => {
  const two = run({ orders: [row("OrderAccepted", T + 5000, { client_order_id: "S-2", order_side: "BUY", order_type: "STOP_MARKET", trigger_price: "77000", quantity: "0.001" }), ...run().orders] });
  const s = liveSnapshot({ ...two, marks: { BTCUSDT: 73652.3 } });
  assert.deepEqual(s.held.map((h) => h.stops), [[75880, 77000]]);
  assert.deepEqual(s.stops.map((o) => o.key).sort(), ["S-1", "S-2"]);
});

test("an accepted stop keeps the side and trigger its earlier events gave, and an amendment's trigger wins", () => {
  const stop = { client_order_id: "S-9" };
  const orders = [row("OrderInitialized", T, { ...stop, order_side: "SELL", order_type: "STOP_MARKET", trigger_price: "75239.9", quantity: "0.002" }),
    row("OrderSubmitted", T + 100, stop), row("OrderAccepted", T + 200, stop)];
  const long = [row("PositionOpened", T - 1000, { position_id: "P-9", side: "LONG", signed_qty: "0.002", avg_px_open: "76000" })];
  const s = liveSnapshot(run({ orders, positions: long }));
  assert.deepEqual(s.stops.map((o) => [o.key, o.buy, o.type, o.trigger, o.qty]), [["S-9", false, "stop market", 75239.9, 0.002]]);
  assert.deepEqual(s.held[0].stops, [75239.9], "the accepted stop protects the long");
  const amended = liveSnapshot(run({ orders: [...orders, row("OrderUpdated", T + 300, { ...stop, trigger_price: "75500", quantity: "0.002" })], positions: long }));
  assert.deepEqual(amended.held[0].stops, [75500]);
});
