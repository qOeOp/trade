// A running Live run whose journal cannot be read is sent with null positions and orders (live/views.py). Every page
// says they are unknown, and says none only for an empty list the control sent, or for a run that cannot hold anything (#6172).
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Tooltip } from "radix-ui";
import { loader } from "./load.mjs";

const T = Date.UTC(2026, 10, 11, 0, 10), ns = (ms) => String(BigInt(ms) * 1_000_000n);
const run = (over = {}) => ({
  id: "r1", candidate: "rsi@1", environment: "live", running: false, ended: false, symbols: ["BTCUSDT", "ETHUSDT"], observedNs: { account: null, terminal: null },
  brake: { ratio: 0.15, start: null, peak: null }, hostState: null, accountOwned: true, stopRequested: false, accountCheck: null, equity: null,
  orders: null, positions: null, ...over,
});
const EMPTY = { orders: [], positions: [], hostState: "running", running: true };
const LONG = { event_type: "PositionOpened", ts_event: ns(T), observed_ns: ns(T), event_ref: { source: "native", cursor: "1" }, instrument_id: "BTCUSDT-PERP.BINANCE",
  position_id: "P-1", side: "LONG", signed_qty: "0.002", avg_px_open: "75000" };
const HELD = { ...EMPTY, positions: [LONG] };

const words = (html) => html.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ").trim();
const draw = (element) => words(renderToStaticMarkup(createElement(Tooltip.Provider, null, element)));
const load = (r, stubs = {}) => loader({ stubs: {
  "state/liveTrading": { useLiveTrading: () => { const own = { machine: null, view: { runs: [r], requests: [], availability: "ready", notify: null }, actions: {} }; return { ...own, places: [own] }; } },
  "state/timeZone": { useTimeZone: () => "UTC" },
  "widgets/runs/RunTile": { health: () => ({ text: "Running", tone: "pass" }) }, "ui/hooks/useNow": { useNow: () => T },
  "icons/Icon": { Icon: () => null }, ...stubs,
} }).namespace;

const holdings = async (r) => draw(createElement((await load(r)("widgets/live/LiveHoldings.tsx")).LiveHoldings, { run: r }));

test("the holdings: unknown, empty and held", async () => {
  assert.match(await holdings(run()), /^Positions Unknown: the run's events cannot be read\. Check Binance\..*Open orders Unknown$/);
  assert.match(await holdings(run(EMPTY)), /^Positions None open.*Open orders None$/);
  assert.match(await holdings(run(HELD)), /^Positions BTCUSDT .*0\.002 @ 75,000/);
  // Each list by itself, and a control that sends no such field.
  assert.match(await holdings(run({ ...EMPTY, orders: undefined })), /^Positions None open.*Open orders Unknown$/);
});

test("a run that ended, was never started or gave its account slot up holds nothing, whatever could be read", async () => {
  for (const over of [{ ended: true, hostState: "clean_stopped" }, { hostState: "prepared", accountOwned: null }, { accountOwned: false }])
    assert.match(await holdings(run(over)), /^Positions None open.*Open orders None$/, JSON.stringify(over));
  assert.match(await holdings(run({ accountOwned: null })), /Unknown/, "whether it has the slot is not known either");
});

test("a runner that has not written its first event is not known yet, neither none nor damaged", async () => {
  const starting = run({ hostState: "running", running: true, evidence: [{ source: "native", state: "missing" }] });
  assert.match(await holdings(starting), /^Positions Not known yet: the run's events are being written.*Open orders Not known yet$/);
  const growing = run({ evidence: [{ source: "native", state: "changed" }] });
  assert.match(await holdings(growing), /^Positions Not known yet/, "its journal grew while it was read");
  const gone = { evidence: [{ source: "native", state: "missing" }], hostState: "unresolved" };
  assert.match(await holdings(run(gone)), /Unknown: the run's events cannot be read/, "a run that is over with no journal is unknown");
});

test("what a stop does never says there is nothing to cancel or close when that is unknown", async () => {
  const effects = async (r) => {
    const ns_ = load(r), { StopEffects } = await ns_("widgets/live/LiveStop.tsx"), { liveSnapshot } = await ns_("model/runSnapshot.ts");
    return draw(createElement(StopEffects, { snap: liveSnapshot(r) }));
  };
  const unknown = await effects(run());
  assert.match(unknown, /Whether any is open now is unknown\. Closes any position it holds at market, one attempt\. What it holds now is unknown: check Binance\./);
  assert.match(await effects(run(EMPTY)), /It has none open now\. The run ends/);
  // A run that holds after a restart ends without an order (#6586).
  const holding = { ...HELD, heldNotice: "This run holds only positions that have their stop at Binance" };
  assert.match(await effects(run(HELD)), /Closes BTCUSDT long 0\.002 at market/);
  const watched = await effects(run(holding));
  assert.match(watched, /^Closes nothing: .*BTCUSDT long 0\.002 stays open\. To be out of it, close it at Binance\./);
  assert.doesNotMatch(watched, /at market|account flat|other order/);
  const entry = { event_type: "OrderAccepted", ts_event: ns(T), client_order_id: "E-1", instrument_id: "BTCUSDT-PERP.BINANCE", order_side: "BUY", quantity: "0.001", price: "70000", event_ref: { source: "native", cursor: "2" } };
  assert.match(await effects(run({ ...holding, orders: [entry] })), /1 other order may still be open and fill: check it at Binance\./);
  assert.match(await effects(run({ ...holding, orders: null })), /Which orders are open now is unknown: check Binance\./);

  // Nor does an interrupted run close anything: a stop keeps it from starting again.
  const interrupted = await effects(run({ ...HELD, running: false, hostState: "interrupted" }));
  assert.match(interrupted, /^Closes nothing itself: the run was interrupted\. .*BTCUSDT long 0\.002 stays open unless a stop already begun closes it\. To be out of it, close it at Binance\. If the run is left unresolved, even with nothing open, .*, then reconcile the run\./);
  assert.doesNotMatch(interrupted, /at market|account flat/);
});

test("an unresolved run whose journal cannot be read says that what it left open is unknown", async () => {
  const { unresolvedLine } = await loader().namespace("model/runSnapshot.ts");
  assert.equal(unresolvedLine(run({ hostState: "unresolved" })), "Live run rsi@1 is unresolved; what it left open is unknown");
  assert.equal(unresolvedLine(run({ hostState: "unresolved", orders: [], positions: [] })), "Live run rsi@1 is unresolved");
});

test("the chart's coins are not grouped as not traded, nor the chart said to have nothing yet", async () => {
  const seen = [];
  const stubs = { "state/shown": { useTargets: () => ({}), useShown: () => ({}) }, "widgets/charts/EquityChart": { EquityChart: () => null }, "widgets/charts/CandleChart": { CandleChart: () => null },
    "ui/CoinMenu": { CoinChip: () => null, CoinMenu: ({ groups }) => { seen.push(groups.map((g) => g.title)); return null; },
      coinGroups: () => [{ title: "Not traded", coins: [] }] } };
  const { LiveSwitches, LiveEquity } = await load(run(), stubs)("widgets/live/LiveSwitches.tsx");
  assert.match(draw(createElement(LiveEquity, { run: run() })), /events cannot be read/);
  const over = run({ ended: true, hostState: "clean_stopped", accountOwned: false, evidence: [{ source: "native", state: "invalid" }] });
  assert.match(draw(createElement(LiveEquity, { run: over })), /events cannot be read/, "an ended run's fills and equity are not known either");
  assert.match(draw(createElement(LiveEquity, { run: run(EMPTY) })), /its runtime predates them/);
  for (const r of [run(), run(EMPTY)]) draw(createElement(LiveSwitches, { run: r, view: "coins", symbol: "BTCUSDT", onView() {}, onSymbol() {} }));
  assert.deepEqual(seen, [["Contracts"], ["Not traded"]]);
  const { LiveChart } = await load(run(), stubs)("widgets/live/LiveChart.tsx");
  assert.match(draw(createElement(LiveChart, { run: run(), symbol: "BTCUSDT" })), /events cannot be read/);
  assert.match(draw(createElement(LiveChart, { run: run(EMPTY), symbol: "BTCUSDT" })), /places this run in time yet/);
});
