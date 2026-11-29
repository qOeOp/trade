// The Live chart's capsule: the side held and No stop read from the same positions as the Positions line (#3930).
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { Tooltip } from "radix-ui";
import { renderToStaticMarkup } from "react-dom/server";
import { namespace } from "./load.mjs";

const { LiveSwitches } = await namespace("widgets/live/LiveSwitches.tsx", { stubs: {
  "widgets/paper/EquityChart": { EquityChart: () => null }, "state/shown": { useTargets: () => ({}), useShown: () => ({}) },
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
