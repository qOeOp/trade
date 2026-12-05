// A backtest or its bars the page could not read (lib/transport.ts getJson): the chart and the status bar say the
// reason they were given, and that this IDE does not serve them only where it has no such route.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createContext } from "node:vm";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader, namespace } from "./load.mjs";

async function read(fetch) {
  return (await namespace("lib/transport.ts", { context: createContext({ fetch }), sources: [], packages: [] })).getJson("/api/trial?trial_id=3");
}
const answer = (status, body) => async () => new Response(JSON.stringify(body), { status });
const { backtestNote } = await namespace("state/backtest.ts", { stubs: { "model/view": { useView() {} }, "state/shown": { useShown() {} } } });
const { barsNote } = await namespace("state/backtestBars.ts");
let shown = null;
const empty = (...names) => Object.fromEntries(names.map((n) => [n, () => null]));
const { StatusBar } = await loader({ stubs: {
  "model/view": { useView: () => ({ line: {} }), useWidget: () => null },
  "state/atom": { useAtom: (a) => a, atom: (v) => v },
  "state/backtest": { useBacktest: () => shown },
  "state/linking": { requestFocus() {}, useHovered: () => null },
  "state/paper": { notice: null, usePaperRuns: () => null },
  "state/selection": { select() {}, useSelection: () => null },
  "state/runData": { useRunData: () => null },
  "state/update": { viewStatus: { text: "", busy: false } },
  "state/shell": { useOnMarketPage: () => false, useOnRunsPage: () => true },
  "state/stage": { paperTab: "equity" },
  "state/shown": { useShown: () => ({ stage: "backtest", name: "trial 3" }) },
  "ui/Breadcrumbs": empty("Breadcrumbs"), "ui/Tip": empty("Tip"),
  "widgets/market/MarketImportStatus": empty("MarketImportStatus"), "widgets/paper/PaperStartStatus": empty("PaperStartStatus"),
  "widgets/UpdateStatus": empty("UpdateStatus"), "widgets/About": empty("PublicCopyStatus", "ReleaseStatus"),
  "widgets/ResearchSync": empty("ResearchSyncStatus"), "widgets/VersionLine": empty("VersionLine"),
} }).namespace("shell/StatusBar.tsx");

const cases = [
  ["the page offline", async () => { throw new TypeError("Failed to fetch"); }, "TypeError: Failed to fetch"],
  ["the product silent", answer(400, { code: "PRODUCT_UNAVAILABLE", message: "replay report: timed out" }), "replay report: timed out"],
  ["no JSON", async () => new Response("<html>", { status: 502 }), "HTTP 502"],
  ["an answer cut off", async () => new Response("{\"trial", { status: 200 }), "the answer is not JSON"],
  ["no such route", answer(404, { code: "NOT_FOUND", message: "/api/trial" }), "/api/trial is not served by this IDE"],
];
for (const [name, fetch, why] of cases) test(`${name}: the notes say why`, async () => {
  shown = await read(fetch);
  assert.equal(shown.kind, "absent");
  assert.equal(backtestNote(shown, 3), `Backtest · ${why}`);
  assert.equal(barsNote(shown), `Backtest bars · ${why}`);
  const text = renderToStaticMarkup(createElement(StatusBar)).split(/<[^>]*>/).join("");
  assert.ok(text.includes(`trial 3 · ${why}`), text);
});

const plain = (value) => JSON.parse(JSON.stringify(value));  // out of the vm context
test("a refusal keeps the steps the product names, and the History page shows them under it (#4179)", async () => {
  // shared/refusals.py's steps for MARKET_DAY_UNRESOLVED on an empty market (the first two of three).
  const steps = ["Pass head or a market day (YYYY-MM-DD) of the market; `market coverage` without --market-day prints the newest as market_day.",
                 "A market that is still empty (MARKET_EMPTY in the message) has no market day: import two months with `market import` first (the first has no members)."];
  const refusal = { code: "MARKET_DAY_UNRESOLVED", message: "market reference None did not resolve (MARKET_EMPTY)", next_actions: steps };
  assert.deepEqual(plain(await read(answer(400, refusal))), { kind: "refused", code: refusal.code, message: refusal.message, next: steps });
  assert.deepEqual(plain((await read(answer(400, { code: "LINE_UNKNOWN", message: "x" }))).next), [], "a refusal naming none");
  const context = createContext({ fetch: answer(400, refusal) });
  const { fetchHistory } = await namespace("lib/historyApi.ts", { context, sources: ["lib/transport"], packages: [] });
  assert.deepEqual(plain(await fetchHistory(null)), { kind: "failed", message: refusal.message, next: steps });
  const { HistoryPage } = await loader({ stubs: {
    "state/history": { useHistory: () => ({ history: null, reading: false, error: refusal.message, next: steps }) },
    "state/researchLines": { useResearchLines: () => ({ lines: [] }) },
    "widgets/history/LinePanels": { LineSummary: () => null, PickedBar: () => null, usePicked: () => ({}) },
    "widgets/history/LineHeader": empty("LineHeader", "PriorTip"), "state/shell": { showToolWindow() {} }, "state/stage": { openTrial() {} },
    "ui/Dropdown": empty("DropdownChoice"), "ui/HistoryTile": empty("HistoryTile"), "ui/InfoTip": empty("InfoTip"),
    "ui/SortHead": empty("SortHead"), "ui/Tip": empty("Tip"),
  } }).namespace("widgets/history/HistoryPage.tsx");
  const page = renderToStaticMarkup(createElement(HistoryPage)).split(/<[^>]*>/).join("");
  assert.ok(page.includes("Can't read the history tests") || page.includes("Can&#x27;t read the history tests"), page);
  assert.ok(page.includes("import two months with market import first"), page);
});
