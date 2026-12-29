// #3879: a Market page drawing a held snapshot says it is offline and how old its prices are; before its first read of
// Live the phone's Runs tab says it is reading, not "Not connected · No Live run", which is what a failed read says.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

async function home(read, availability) {
  const view = { runs: [], availability, notify: null };
  const { namespace } = loader({ stubs: {
    "state/liveTrading": { useLiveTrading: () => ({ view, actions: {}, read, places: [{ machine: null, view, actions: {}, read }] }) },
    "state/paper": { usePaperRuns: () => ({ runs: [] }), useListingAt: () => ({ runs: [] }), usePaperService: () => "present" },
    "state/machines": { useMachines: () => [], awayText: () => "" },
    "state/phone": { usePhoneRun: () => null },
    "state/timeZone": { useTimeZone: () => "UTC" },
    "ui/hooks/useNow": { useNow: () => 0 },
    "icons/Icon": { Icon: () => null },
    "shell/phone/RunCards": { clock: () => "", LiveCard: () => null, PaperCard: () => null, UnresolvedNotice: () => null },
    "shell/phone/RunPaperSheet": { RunPaperSheet: () => null },
    "shell/phone/PhoneTop": { PhoneTop: () => null },
    "shell/phone/LivePage": { LivePage: () => null },
    "shell/phone/PaperPage": { PaperPage: () => null },
    "ui/PhoneBar": { PhonePage: ({ children }) => createElement("div", null, children) },
  } });
  const { RunsTab } = await namespace("shell/phone/RunsTab.tsx");
  return renderToStaticMarkup(createElement(RunsTab));
}

test("an unread Live is reading, a failed read is not connected", async () => {
  const unread = await home(false, "unavailable");
  assert.match(unread, /Reading/);
  assert.doesNotMatch(unread, /Not connected|No Live run/);
  const failed = await home(true, "unavailable");
  assert.match(failed, /Not connected/);
  assert.doesNotMatch(failed, /No Live run/, "it may have one");
  assert.match(await home(true, "ready"), /No Live run/);
});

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
