// A refused Paper action or comparison shows what the product says to do next: the server's `next_actions` reach the
// page's refusal and are set as NextSteps, backquoted words as code, the same as the Research and History pages show
// theirs. A checkout's `paper serve` sends the catalogue's command lines; a distributed install's sends the page's
// words (paper/page.py), with no command line in them.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const checkout = ["Stop a running one with `paper stop --paper-id N`, then start again."];
const distributed = ["Stop a running one with Stop on its run's page, then start again; a run larger than the budget or "
  + "the host's headroom needs fewer contracts."];
const uncovered = ["market-import imports each archived day of the contracts it follows by itself (Binance archives a "
  + "day the day after); your Agent sets which with `market_follow`. Try again once the run's days are archived, or "
  + "compare now on Binance REST for a preliminary comparison."];

async function refusedStop(steps) {
  globalThis.window ??= { setTimeout: () => 0 };
  globalThis.document ??= { querySelector: () => null };
  globalThis.fetch = async () => new Response(JSON.stringify({ code: "PAPER_MEMORY_FULL", message: "4 paper runs are running",
    missing: [], write_status: "not_written", next_actions: steps }), { status: 409, headers: { "content-type": "application/json" } });
  const { namespace } = loader({ stubs: {
    // A server render reads each atom as it stands.
    "state/atom": { atom: (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; }, useAtom: (a) => a.get() },
    "state/phone": { phoneNow: () => false, openRun() {} }, "state/stage": { chooseRun() {}, pickWanted() {} },
    "state/shell": { showRunsPage() {} }, "state/session": { sessionRequired: { set() {} } }, "icons/Icon": { Icon: () => null },
  } });
  const paper = await namespace("state/paper.ts");
  await paper.stopPaper({ paper_id: 7, candidate: "rsi@3" });
  return { paper, view: await namespace("widgets/paper/PaperRefusal.tsx") };
}

test("a refused action keeps the steps its refusal names and shows each command as code", async () => {
  const { paper, view } = await refusedStop(checkout);
  assert.deepEqual(paper.refusal.get(), { title: "Paper run not stopped · rsi@3", code: "PAPER_MEMORY_FULL",
    message: "4 paper runs are running", next: checkout });
  const shown = renderToStaticMarkup(createElement(view.PaperRefusal));
  assert.match(shown, /<li[^>]*>Stop a running one with <code[^>]*>paper stop --paper-id N<\/code>, then start again\.<\/li>/);
  assert.match(shown, /PAPER_MEMORY_FULL/);
});

test("on a distributed install a refused action shows the page's own step, no command line", async () => {
  const { view } = await refusedStop(distributed);
  const shown = renderToStaticMarkup(createElement(view.PaperRefusal));
  assert.match(shown, /<li[^>]*>Stop a running one with Stop on its run&#x27;s page, then start again;/);
  assert.doesNotMatch(shown, /<code/);
});

async function refusedComparison(steps) {
  globalThis.window ??= { setTimeout: () => 0 };
  globalThis.document ??= { querySelector: () => null };
  globalThis.fetch = async () => new Response(JSON.stringify({ code: "COMPARE_UNCOVERED", message: "the market ends before the run",
    next_actions: steps }), { status: 409, headers: { "content-type": "application/json" } });
  const { namespace } = loader({ stubs: {
    "state/atom": { atom: (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; }, useAtom: (a) => a.get() },
    "state/timeZone": { useTimeZone: () => "UTC" }, "state/paperStream": { pickTrade() {}, usePickedTrade: () => null },
    "icons/Icon": { Icon: () => null }, "ui/Tip": { Tip: ({ children }) => children },
  } });
  const state = await namespace("state/compare.ts");
  await state.compare(7);
  const r = state.useComparison();
  assert.deepEqual(r.error, { code: "COMPARE_UNCOVERED", message: "the market ends before the run", next_actions: steps });
  const { Compare } = await namespace("widgets/paper/Compare.tsx");
  return renderToStaticMarkup(createElement(Compare, { r, paperId: 7, only: null, digits: new Map() }));
}

test("a refused comparison keeps its steps and its failed view shows them", async () => {
  const shown = await refusedComparison(checkout);
  assert.match(shown, /<li[^>]*>Stop a running one with <code[^>]*>paper stop --paper-id N<\/code>, then start again\.<\/li>/);
});

test("on a distributed install an uncovered comparison says market-import imports by itself and to try again", async () => {
  const shown = await refusedComparison(uncovered);
  assert.match(shown, /market-import imports each archived day[^<]*<code[^>]*>market_follow<\/code>\. Try again once/);
  assert.doesNotMatch(shown, /market import --month/);
  assert.match(shown, />Try again</);
});
