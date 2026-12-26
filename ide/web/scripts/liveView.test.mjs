// What the Live page draws from a run's events: its chart capsule and its event list.
import assert from "node:assert/strict";
import { test } from "node:test";
import { Tooltip } from "radix-ui";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { namespace } from "./load.mjs";

// The Live chart's capsule: the side held and No stop read from the same positions as the Positions line (#3930).
{
  const { LiveSwitches } = await namespace("widgets/live/LiveSwitches.tsx", { stubs: {
    "widgets/charts/EquityChart": { EquityChart: () => null }, "state/shown": { useTargets: () => ({}), useShown: () => ({}) },
    // The capsule as the coin it is given: its symbol, side and warning (CoinMenu draws them).
    "ui/CoinMenu": { CoinChip: ({ coin }) => `${coin.symbol} ${coin.side ?? ""} ${coin.warn ?? ""}`, CoinMenu: () => null, coinGroups: () => [] } } });

  const T = Date.UTC(2026, 10, 29), ns = (ms) => String(BigInt(ms) * 1_000_000n);
  const pos = (type, ms, extra) => ({ event_type: type, ts_event: ns(ms), observed_ns: ns(ms), instrument_id: "BTCUSDT-PERP.BINANCE", ...extra });
  const capsule = (run) => renderToStaticMarkup(createElement(Tooltip.Provider, null, createElement(LiveSwitches,
    { run: { id: "r", symbols: ["BTCUSDT"], orders: [], equity: null, running: true, ended: false, ...run }, view: "coins", symbol: "BTCUSDT", onView() {}, onSymbol() {} })))
    .split(/<[^>]*>/).join(" ");

  test("a Hedge pair's capsule holds the leg still open and warns for either leg without its stop", () => {
    const long = pos("PositionOpened", T, { position_id: "P1", side: "LONG", signed_qty: "0.002", avg_px_open: "75000" });
    const short = pos("PositionOpened", T + 1000, { position_id: "P2", side: "SHORT", signed_qty: "-0.001", avg_px_open: "75100" });
    assert.match(capsule({ positions: [long, short, pos("PositionClosed", T + 2000, { position_id: "P2", side: "FLAT", signed_qty: "0" })] }), /BTCUSDT\s+LONG/,
      "a short opened and closed after the long leaves the long held");
    const gap = (side) => ({ word: "No stop", tone: "fail", body: "", gaps: [{ symbol: "BTCUSDT", side, position: "0.001", stops: "0" }] });
    assert.match(capsule({ positions: [long, short], heldAlert: gap("SHORT") }), /BTCUSDT SHORT No stop/, "No stop beside the leg that lacks it");
    assert.match(capsule({ positions: [long, short], heldAlert: gap("LONG") }), /BTCUSDT LONG No stop/);
    assert.doesNotMatch(capsule({ positions: [long, short, pos("PositionClosed", T + 2000, { position_id: "P2", side: "FLAT", signed_qty: "0" })], ended: true, running: false }), /LONG|SHORT/,
      "an ended run holds no side");
  });
}

// The side an order event reads (model/liveEvents.ts), from the order evidence Live retained.
{
  const { eventSideReader } = await namespace("model/liveEvents.ts", { sources: ["lib/time", "lib/place"], packages: [] });
  const row = (event_type, fields = {}) => ({ event_type, client_order_id: "same-order", instrument_id: "BTCUSDT-PERP.BINANCE",
    observed_ns: "1", event_ref: { source: "native", cursor: event_type }, ...fields });

  test("submitted/accepted direction comes from unchanged retained order evidence", () => {
    const rows = [row("OrderSubmitted"), row("OrderAccepted"), row("OrderFilled", { order_side: "BUY", last_qty: "0.001" })];
    const before = JSON.stringify(rows), side = eventSideReader("Order", rows);
    assert.deepEqual(rows.map(side), ["BUY", "BUY", "BUY"]);
    assert.equal(JSON.stringify(rows), before, "do not enrich or rewrite native rows");
    assert.equal(rows[0].last_qty, undefined, "fill quantity is not order context");
  });

  test("directions never cross order or instrument identity", () => {
    const side = eventSideReader("Order", [row("OrderInitialized", { order_side: "SELL" })]);
    assert.equal(side(row("OrderAccepted", { client_order_id: "other" })), undefined);
    assert.equal(side(row("OrderAccepted", { instrument_id: "ETHUSDT-PERP.BINANCE" })), undefined);
    assert.equal(side(row("OrderAccepted", { client_order_id: undefined })), undefined);
  });

  test("a truncated event window leaves absent direction unavailable", () => {
    const accepted = row("OrderAccepted");
    assert.equal(eventSideReader("Order", [accepted])(accepted), undefined);
  });

  test("conflicting directions remain unknown regardless of event order", () => {
    const buy = row("OrderInitialized", { order_side: "BUY" }), sell = row("OrderFilled", { order_side: "SELL" });
    for (const rows of [[buy, sell, buy], [sell, buy, sell]]) {
      const side = eventSideReader("Order", rows);
      assert.equal(side(row("OrderAccepted")), null);
      assert.equal(side(buy), "BUY", "the original event remains visible");
      assert.equal(side(sell), "SELL");
    }
  });

  test("explicit invalid fields are not silently repaired from another event", () => {
    const side = eventSideReader("Order", [row("OrderInitialized", { order_side: "BUY" })]);
    assert.equal(side(row("OrderAccepted", { order_side: null })), null);
  });

  test("position sides remain event-time observations, never order inference", () => {
    const side = eventSideReader("Position", [row("OrderFilled", { order_side: "BUY" })]);
    assert.equal(side(row("PositionOpened", { side: "LONG" })), "LONG");
    assert.equal(side(row("PositionClosed", { side: "FLAT" })), "FLAT");
    assert.equal(side(row("PositionClosed")), undefined);
  });
}

// The Live event list (widgets/live/LiveEvents.tsx) draws each event with that side.
{
  const { LiveEvents, eventNotes } = await namespace("widgets/live/LiveEvents.tsx", { stubs: {
    "state/linking": { hoverProps: () => ({}) },
    "icons/Icon": { Icon: () => null },
    "state/timeZone": { useTimeZone: () => "UTC" },
  } });

  test("actual event table shares known direction without inventing event quantity", () => {
    const rows = ["OrderInitialized", "OrderSubmitted", "OrderAccepted"].map((event_type, index) => ({
      event_type, instrument_id: "BTCUSDT-PERP.BINANCE", client_order_id: "same-order", observed_ns: "1",
      event_ref: { source: "native", cursor: String(index) },
      ...(index === 0 ? { order_side: "SELL", quantity: "0.001" } : {}),
    }));
    const render = (data) => renderToStaticMarkup(createElement(LiveEvents, { kind: "Order", rows: data, embedded: true }));
    const html = render(rows);
    assert.equal((html.match(/>SELL<\/td>/g) ?? []).length, 3);
    assert.equal((html.match(/>0\.001<\/td>/g) ?? []).length, 1);
    assert.doesNotMatch(html, />Unknown<\/td>/);
    const unavailable = render([rows[1]]);
    assert.doesNotMatch(unavailable, />Unknown<\/td>/);
    assert.doesNotMatch(unavailable, />SELL<\/td>/);
    const invalid = render([{ ...rows[1], order_side: null }]);
    assert.match(invalid, />Unknown<\/td>/);
  });

  test("the reading notes are an info icon's text, not a block above or under the events table", () => {
    const rows = [{ event_type: "OrderAccepted", instrument_id: "BTCUSDT-PERP.BINANCE", client_order_id: "o1", observed_ns: "1", event_ref: { source: "native", cursor: "1" } }];
    for (const kind of ["Order", "Position"]) {
      const html = renderToStaticMarkup(createElement(LiveEvents, { kind, rows, embedded: true }));
      assert.doesNotMatch(html, /Up to 200 retained native events|Unknown marks invalid/, kind);
      assert.match(eventNotes(kind), /^Up to 200 retained native events\. These are not current /);
      assert.match(eventNotes(kind), /For Side, — means no direction is available; Unknown marks invalid or conflicting direction evidence\.$/);
    }
    assert.match(eventNotes("Order"), /Side uses the known direction of the same order\./);
    assert.doesNotMatch(eventNotes("Position"), /same order/);
  });
}
