// The phone's Live page shows a protective stop once, on its position (StopLine), as the desktop does
// (widgets/live/LiveHoldings.tsx): Open orders lists only the orders that do not protect a held position.
// Its head and the Runs tab's Live card mark a Demo run Demo, never Live, and show equity, return, last fill and the
// held-check note (#4631).
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const T = Date.UTC(2026, 10, 11, 0, 10), ns = (ms) => String(BigInt(ms) * 1_000_000n);
// Live's native events as live/views.py keeps them: an order's and a position's latest rows.
const row = (type, ms, extra = {}) => ({ event_type: type, ts_event: ns(ms), observed_ns: ns(ms), event_ref: { source: "native", cursor: `${type}:${ms}` },
  instrument_id: "BTCUSDT-PERP.BINANCE", ...extra });
const run = (orders) => ({
  id: "r1", candidate: "rsi@1", environment: "live", running: true, ended: false, symbols: ["BTCUSDT"], observedNs: { account: ns(T), terminal: null },
  brake: { ratio: 0.15, start: 90, peak: 100 }, hostState: "running", stopRequested: false, accountCheck: null,
  equity: { budget: 90, minutes: [[1, 90], [2, 91]] }, marks: { BTCUSDT: 75000 },
  orders: [row("OrderFilled", T, { client_order_id: "E-1", order_side: "SELL", last_px: "74652.3", last_qty: "0.002" }), ...orders],
  positions: [row("PositionOpened", T, { position_id: "P-1", side: "SHORT", signed_qty: "-0.002", avg_px_open: "74652.3" })],
});
const STOP = row("OrderAccepted", T + 1000, { client_order_id: "S-1", order_side: "BUY", order_type: "STOP_MARKET", trigger_price: "75880.0", quantity: "0.002" });
const ENTRY = row("OrderAccepted", T + 2000, { client_order_id: "E-2", order_side: "SELL", order_type: "LIMIT", price: "76000", quantity: "0.001" });

function load(r, actions = {}) {
  const view = { runs: [r], availability: "available", notify: null };
  return loader({ stubs: {
    "state/liveTrading": { useLiveTrading: () => ({ view, actions, places: [{ machine: null, view, actions }] }) },
    "state/timeZone": { useTimeZone: () => "UTC" },
    "state/phone": { closeRun() {}, openRun() {}, usePhone: () => true },
    "widgets/runs/RunTile": { health: () => ({ text: "Running", tone: "pass" }) },
    "ui/hooks/useNow": { useNow: () => T },
    "icons/Icon": { Icon: () => null },
    "shell/phone/PhoneTop": { PhoneTop: ({ aside }) => createElement("header", null, aside) },
    "shell/phone/StopSheet": { StopSheet: () => null },
    "shell/phone/LossTrack": { LossTrack: () => null },
    "widgets/phone/EquityLine": { EquityLine: () => null },
    "ui/PhoneBar": { PhonePage: ({ children }) => createElement("div", null, children) },
  } }).namespace;
}
async function page(r, actions) {
  const { LivePage } = await load(r, actions)("shell/phone/LivePage.tsx");
  return renderToStaticMarkup(createElement(LivePage, { id: "r1" }));
}
async function card(r) {
  const { LiveCard } = await load(r)("shell/phone/RunCards.tsx");
  return renderToStaticMarkup(createElement(LiveCard, { run: r, now: T }));
}
const openOrders = (html) => html.slice(html.indexOf("Open orders"), html.indexOf("Facts"));

test("a position's protective stop shows on its line, not again under Open orders", async () => {
  const html = await page(run([STOP]));
  assert.match(html, /Stop 75,880/);
  const orders = openOrders(html);
  assert.match(orders, /None/);
  assert.doesNotMatch(orders, /stop market|75,880/);
});

test("Request stop is offered while the run runs or its state is unknown, not once it ended or is unresolved", async () => {
  for (const [hostState, extra, offered] of [["running", {}, true], [null, { running: false }, true], [null, { running: false, stopRequested: true }, false], [null, { running: false, accountOwned: true }, true],
    [null, { running: false, accountOwned: false }, false],
    ["clean_stopped", { running: false, ended: true }, false], ["unresolved", { running: false }, false], ["prepared", { running: false }, false]]) {
    const html = await page({ ...run([]), hostState, ...extra }, { stop() {} });
    assert.equal(/Request stop…/.test(html), offered, `${hostState} ${JSON.stringify(extra)}`);
  }
});

test("the card says ended only of a run that ended, not of an interrupted one the control starts again", async () => {
  for (const [hostState, ended] of [["interrupted", false], ["clean_stopped", true]])
    assert.match(await card({ ...run([]), hostState, running: false, ended }), ended ? /· ended / : /· observed .* ago/);
});

test("a position is left open at Binance only where the run is known to have no runner", async () => {
  for (const [hostState, running, left] of [["running", true, false], [null, false, false], ["interrupted", false, true], ["unresolved", false, true]])
    for (const draw of [page, card])
      assert.equal(/left open at Binance/.test(await draw({ ...run([STOP]), hostState, running })), left, `${hostState} ${draw.name}`);
});

test("Open orders keeps the entry orders beside the stop", async () => {
  const orders = openOrders(await page(run([STOP, ENTRY])));
  assert.match(orders, /limit/);
  assert.match(orders, /76,000/);
  assert.doesNotMatch(orders, /stop market|75,880/);
});

test("a position with two working stops shows both, not one", async () => {
  const second = row("OrderAccepted", T + 3000, { client_order_id: "S-2", order_side: "BUY", order_type: "STOP_MARKET", trigger_price: "77000.0", quantity: "0.001" });
  const html = await page(run([second, STOP]));
  assert.match(html, /2 stops 75,880 \/ 77,000 · nearest 1\.2% away/);
  assert.doesNotMatch(openOrders(html), /stop market/);
});

test("the head marks a Demo run Demo and a Live run Live, with equity, return, last fill and the held note", async () => {
  const note = "BTCUSDT short has no protective stop at Binance";
  const alerted = (environment) => ({ ...run([]), environment, heldAlert: { word: "Unprotected", tone: "fail", body: note, gaps: [], note } });
  const text = (html) => html.replace(/<[^>]+>/g, " ").replace(/[\s\u00a0]+/g, " ");
  const badge = /title="Binance Demo Trading: not the real account"/;
  for (const [environment, word] of [["demo", "Demo"], ["live", "Live"]]) {
    const pageHtml = await page(alerted(environment)), cardHtml = await card(alerted(environment));
    const pageHead = text(pageHtml.slice(0, pageHtml.indexOf("Position"))), cardText = text(cardHtml);
    assert.match(pageHead, new RegExp(`^ ?${word} `), `page top bar says ${word}`);
    assert.match(cardText, new RegExp(`${word} · BTCUSDT`), `card line says ${word}`);
    assert.match(cardHtml, new RegExp(`aria-label="${word} run rsi@1"`), `card label says ${word}`);
    for (const [where, html] of [["page", pageHtml.slice(0, pageHtml.indexOf("Position"))], ["card", cardHtml]]) {
      if (environment === "demo") assert.match(html, badge, `${where}: a Demo run carries the Demo badge`);
      else assert.doesNotMatch(text(html), /Demo/, `${where}: a Live run is not marked Demo`);
    }
    for (const [where, head] of [["page", pageHead], ["card", cardText]]) {
      assert.match(head, /91 \.00 USDT/, `${where}: equity`);
      assert.match(head, /\+1\.00 · \+1\.11%/, `${where}: return`);
      assert.match(head, new RegExp(note), `${where}: held note`);
      assert.match(head, /Last fill 00:10 UTC · Sell 0\.002 @ 74,652\.3/, `${where}: last fill`);
    }
  }
});
