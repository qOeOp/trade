// #3879: a Market page drawing a held snapshot says it is offline and how old its prices are.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

// #3885: the desktop launch page says why Live takes no run from the atom's view; before the first read it is reading.
test("the desktop launch page reads Live before its first read, not that it is not answering", async () => {
  const { namespace } = loader({ stubs: {} });
  const { liveTrading } = await namespace("state/liveTrading.ts"), { unavailableReason } = await namespace("model/liveLaunchText.ts");
  assert.equal(unavailableReason(liveTrading.get().view), "Reading Live.");
  assert.equal(liveTrading.get().view.notice, "Reading Live.");  // the Live dialogs' notice
  assert.match(unavailableReason({ ...liveTrading.get().view, reason: "LIVE_UNAVAILABLE" }), /not answering/);
});

test("a snapshot's prices show their age, one held while the service is offline that too", async () => {
  const { namespace } = loader({ stubs: { "icons/Icon": { Icon: () => null }, "state/market": { marketCoin: {}, useMarketView() {}, useOverviewService() {}, useSnapshot() {} }, "state/marketLocal": { useMarketLocal() {} } } });
  const { PricesAge } = await namespace("widgets/market/CoinsWindow.tsx");
  const age = (snapshot, now, offline) => renderToStaticMarkup(createElement(PricesAge, { snapshot, now, offline })).split(/<[^>]+>/).join("");
  const at = Date.UTC(2026, 10, 29, 12), snapshot = (updated) => ({ sources: { quotes: { updated, error: null } } });
  const old = snapshot(new Date(at - 600_000).toISOString());
  assert.equal(age(old, at, true), "Offline · prices from 10 min ago");
  assert.equal(age(snapshot(null), at, true), "Offline · last prices held");
  assert.equal(age(old, at, false), "Updated 10 min ago", "its feed may have stopped behind a service that answers");
  assert.equal(age(snapshot(null), at, false), "");
});
