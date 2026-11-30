// The launch page's Live reads (state/liveRun.ts) are polled per key: an answer that arrives for an earlier key is
// never shown for the key asked now.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

// One component's hooks, run in order on each render; an effect runs (after the last one's cleanup) when its deps change.
let slots = [], at = 0;
const react = {
  useState: (initial) => { const i = at++; if (!(i in slots)) slots[i] = initial; return [slots[i], (value) => { slots[i] = value; }]; },
  useEffect: (effect, deps) => {
    const i = at++, last = slots[i];
    if (last && deps.every((dep, k) => dep === last.deps[k])) return;
    last?.cleanup?.();
    slots[i] = { deps, cleanup: effect() };
  },
};
const render = (hook) => { at = 0; return hook(); };
// The polls the hooks start; each answer is handed over by the test, whether or not its poll was stopped since.
const polls = [];
const { useLiveHistory, useLivePaper } = await loader({ sources: ["state/liveRun"], packages: [], stubs: {
  react,
  "lib/polled": { polled: (ask, next, map) => { const poll = { ask, next, map, stopped: false, stop: () => { poll.stopped = true; } }; polls.push(poll); return poll; } },
  "lib/liveTradingApi": { liveApi: async (path) => answers[path], LiveApiError: class extends Error {} },
  "model/liveTradingMap": { liveEvidencePresentation: () => null, liveSourcePresentation: () => null },
  "model/view": { useView: () => ({}), useWidget: () => undefined },
  "lib/lines": { lineOf: () => null },
  "state/researchLines": { useResearchLines: () => ({ lines: [] }) },
  "state/atom": { useAtom: () => ({}) },
  "state/liveTrading": { useLiveTrading: () => ({}) },
  "state/liveWorkspace": { useLiveDraft: () => null },
  "state/paper": { usePaperRuns: () => null },
  "state/shown": { useShown: () => ({}) },
  "state/stage": { choices: {}, choiceOf: () => ({}) },
} }).namespace("state/liveRun.ts");
const answers = {
  "/candidates/a/1/history": { state: "passed", line: 1, judged_on: "a", missing: [] },
  "/candidates/b/1/history": { state: "passed", line: 2, judged_on: "b", missing: [] },
  "/candidates/a/1/paper/BTCUSDT": { state: "reconciled", source_sha256: "h", paper_id: 7, reasons: [] },
};
const found = (candidate, sourceHash = "h") => ({ read: "found", candidate, sourceHash });
const answer = async (poll) => poll.map(await poll.ask());

test("an answer for the candidate read before is not shown once another candidate is read", async () => {
  slots = []; polls.length = 0;
  assert.deepEqual(render(() => useLiveHistory(found("a@1"))), { state: "checking", line: null, judgedOn: null, missing: [] });
  await answer(polls[0]);
  assert.equal(render(() => useLiveHistory(found("a@1"))).line, 1);
  // The page moves to b@1: a's answer is no longer shown, and b is checking until b answers.
  assert.equal(render(() => useLiveHistory(found("b@1"))).state, "checking");
  assert.ok(polls[0].stopped);
  await answer(polls[0]);  // a late answer for a@1
  assert.equal(render(() => useLiveHistory(found("b@1"))).state, "checking");
  await answer(polls[1]);
  assert.equal(render(() => useLiveHistory(found("b@1"))).line, 2);
  assert.equal(render(() => useLiveHistory(null)), null);
});

test("a reconciliation read for one source is not shown for the next source of the same candidate", async () => {
  slots = []; polls.length = 0;
  render(() => useLivePaper(found("a@1"), ["BTCUSDT"]));
  await answer(polls[0]);
  assert.equal(render(() => useLivePaper(found("a@1"), ["BTCUSDT"])).paperId, 7);
  assert.deepEqual(render(() => useLivePaper(found("a@1", "h2"), ["BTCUSDT"])), { state: "checking", paperId: null, reasons: [] });
  assert.equal(polls.length, 2);
});
