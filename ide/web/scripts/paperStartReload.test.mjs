// A start an earlier page sent without hearing its answer is asked of the daemon on the next load and never sent
// again by itself: the daemon would resolve a resent start against the contracts and research of now. A start the
// daemon accepts shows its run where the page is: a phone opens the run's own page (its Runs tab has no desktop Runs
// page to show), the desktop picks the run and shows its Runs page.
import assert from "node:assert/strict";
import { createContext } from "node:vm";
import { test } from "node:test";
import { loader } from "./load.mjs";

class ApiError extends Error { constructor(code, message) { super(message); this.code = code; } }
class NoAnswer extends ApiError {}
const atom = (value) => { const listeners = new Set(); return { get: () => value, set: (next) => { value = next; listeners.forEach((l) => l()); }, subscribe: (l) => (listeners.add(l), () => listeners.delete(l)) }; };

function storage() {
  const map = new Map();
  return { get length() { return map.size; }, key: (i) => [...map.keys()][i], getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => map.set(k, v), removeItem: (k) => map.delete(k) };
}

const idle = async () => ({ runs: [], running: 0, memory: null, starting: [] });
async function reload(sessionStorage, accepted, health = async () => ({}), runs = idle, phone = false, machines = []) {
  const calls = [], shown = [];
  const paperApi = async (path, init = {}) => {
    calls.push(`${init.method ?? "GET"} ${path.split("?")[0]}`);
    if (path === "/health") return health();
    if (path === "/runs" && !init.method) return runs();
    if (path.startsWith("/starts")) return { run: accepted ? { paper_id: 7, symbols: ["BTCUSDT"] } : null };
    return { paper_id: 7, symbols: ["BTCUSDT"] };
  };
  const poller = {};
  const context = createContext({ window: { sessionStorage, setTimeout: () => 0 }, crypto: { randomUUID: () => `${Math.random()}` } });
  const graph = loader({ context, sources: ["state/paper", "model/paperLifecycle", "state/paperRunActions", "lib/place", "lib/format", "lib/time", "lib/pendingStarts", "lib/storage", "lib/presence"], packages: [], stubs: {
    "lib/transport": { ApiError, NoAnswer, errorText: String }, "state/atom": { atom, useAtom: (a) => a.get() },
    "state/machines": { machines: atom(machines), machineOf: () => undefined, machineRuns: () => [], readMachine: async () => {}, useMachines: () => [], awayText: () => "is not answering" },
    "lib/paperApi": { paperApi, runApi: (key, path, init) => paperApi(`/runs/${key}${path}`, init), runKey: (r) => `${r.machine ? `${r.machine}/` : ""}${r.paper_id}`,
      runName: (r) => `run ${r.paper_id}`, viaHere: (m) => (m ? `/remote/${m}` : "") }, "lib/shared": { shared: (_, next) => next },
    "lib/polled": { polled: (read) => { poller.read = read; const first = read(); return { read: () => first, stop() {} }; } }, "model/chain": { ACTIVE: new Set() },
    "state/phone": { phoneNow: () => phone, openRun: (r) => shown.push(["openRun", r.kind, r.id]) },
    "state/shell": { showRunsPage: () => shown.push(["showRunsPage"]) },
    "state/stage": { chooseRun: (r) => shown.push(["chooseRun", r.paper_id]), pickWanted: () => false },
    "state/session": { sessionRequired: atom(false) },
  } });
  const paper = { ...await graph.namespace("state/paper.ts"), ...await graph.namespace("state/paperRunActions.ts") };
  const pending = graph.loaded("lib/pendingStarts.ts");
  return { paper, pending, calls, shown, tick: () => poller.read() };
}

const listed = async () => ({ runs: [{ paper_id: 7, candidate: "rsi@3", symbols: ["BTCUSDT"], state: "running" }], running: 1, memory: null, starting: [] });
for (const [phone, where, expected] of [
  [true, "a phone opens the started run's page", [["openRun", "paper", "7"]]],
  [false, "the desktop picks the started run and shows its Runs page", [["chooseRun", 7], ["showRunsPage"]]],
]) {
  test(where, async () => {
    const { paper, shown } = await reload(storage(), false, async () => ({}), listed, phone);
    assert.equal(await paper.startPaper("rsi@3", { symbols: ["BTCUSDT"] }), true);
    assert.deepEqual(shown, expected);
  });
}

test("an unanswered start is asked of the daemon on the next load, never posted again by itself", async () => {
  const disk = storage();
  (await reload(disk, false)).pending.pendingStart("example@1", { symbols: ["BTCUSDT"] });
  const { paper, pending, calls } = await reload(disk, false);
  await paper.detectPaperService();
  assert.deepEqual(calls.filter((c) => c.startsWith("POST")), []);
  assert.ok(calls.includes("GET /starts"));
  assert.equal(pending.unconfirmedStarts().length, 0, "the daemon has no record and is not starting it: a click is a new start");
  assert.equal(paper.notice.get()?.failed, true);
});

test("a start the daemon never received is said once, not on every later load of the tab", async () => {
  const disk = storage();
  (await reload(disk, false)).pending.pendingStart("example@1", { symbols: ["BTCUSDT"] });
  const said = [];
  for (let i = 0; i < 3; i++) {
    const { paper } = await reload(disk, false);
    await paper.detectPaperService();
    said.push(paper.notice.get()?.text ?? null);
  }
  assert.equal(said.filter(Boolean).length, 1, said.join(" | "));
});

test("an unanswered start of a version the daemon is still starting is kept and not called lost", async () => {
  const disk = storage();
  const op = (await reload(disk, false)).pending.pendingStart("example@1", { symbols: ["BTCUSDT"] }).op_id;
  const busy = async () => ({ runs: [], running: 0, memory: null, starting: ["example@1"] });
  const { paper, pending } = await reload(disk, false, async () => ({}), busy);
  await paper.detectPaperService();
  assert.equal(pending.unconfirmedStarts().map((p) => p.op_id).join(), op);
  assert.equal(paper.notice.get(), null);
});

test("an unanswered start the daemon accepted is confirmed on the next load", async () => {
  const disk = storage();
  (await reload(disk, true)).pending.pendingStart("example@1", { symbols: ["BTCUSDT"] });
  const { paper, pending, calls } = await reload(disk, true);
  await paper.detectPaperService();
  assert.deepEqual(calls.filter((c) => c.startsWith("POST")), []);
  assert.equal(pending.unconfirmedStarts().length, 0);
});

test("a server given no paper daemon answers 404, and the page calls Paper absent and asks nothing more", async () => {
  const { paper, calls } = await reload(storage(), false, async () => { throw new ApiError("NOT_FOUND", "/api/paper/health"); });
  await paper.detectPaperService();
  assert.equal(paper.paperService.get(), "absent");
  assert.deepEqual(calls, ["GET /health"]);
});

test("a version the daemon lists as starting, from another page or device, is busy here, and a start of it is refused without being sent", async () => {
  const listed = async () => ({ runs: [], running: 0, memory: null, starting: ["example@1"] });
  const { paper, calls } = await reload(storage(), false, async () => ({}), listed);
  await paper.detectPaperService();
  assert.equal(paper.isStarting("example@1"), true);
  assert.equal(paper.isStarting("other@1"), false);
  assert.equal(await paper.startPaper("example@1", { symbols: ["BTCUSDT"] }), false);
  assert.deepEqual(calls.filter((c) => c.startsWith("POST")), []);
  assert.equal(paper.refusal.get()?.code, "PAPER_RUN_ACTIVE", "a click from a dialog opened before says why");
});

test("an unanswered start found while the daemon is offline is asked of it once it answers again", async () => {
  const disk = storage();
  (await reload(disk, false)).pending.pendingStart("example@1", { symbols: ["BTCUSDT"] });
  let down = true;
  const { paper, calls, tick } = await reload(disk, false, async () => { if (down) throw new ApiError("PAPER_UNAVAILABLE", "no answer"); return {}; });
  await paper.detectPaperService();
  assert.equal(paper.paperService.get(), "offline");
  assert.ok(!calls.includes("GET /starts"));
  down = false;
  await tick();
  assert.equal(paper.paperService.get(), "present");
  assert.ok(calls.includes("GET /starts"));
  assert.equal(paper.notice.get()?.failed, true);
});

for (const code of ["LEDGER_UNAVAILABLE", "RUNTIME_UNAVAILABLE"]) {
  test(`a listing the daemon refuses ${code} is not shown as current: Paper turns offline and stays so while refused (#4165)`, async () => {
    const running = { runs: [{ paper_id: 1, candidate: "v@1", state: "running" }], running: 1, memory: null, starting: [] };
    let refused = false;
    const runs = async () => { if (refused) throw new ApiError(code, "down"); return running; };
    const { paper, tick } = await reload(storage(), false, async () => ({}), runs);
    await paper.detectPaperService();
    assert.equal(paper.paperService.get(), "present");
    refused = true;
    const seen = [];
    for (let i = 0; i < 5; i++) { await tick(); seen.push(paper.paperService.get()); }
    assert.deepEqual(seen, ["present", "offline", "offline", "offline", "offline"], "one refusal may be a blip; the daemon's /health still answers");
    assert.equal(paper.notice.get(), null, "the offline state says it, not a notice every poll");
    assert.equal(JSON.stringify(paper.paperRuns.get()?.runs), JSON.stringify(running.runs), "kept as the last facts");
    refused = false;
    await tick();
    assert.equal(paper.paperService.get(), "present");
  });
}

test("a listing refused for another reason keeps Paper present and says why", async () => {
  const { paper } = await reload(storage(), false, async () => ({}), async () => { throw new ApiError("PAPER_FAILED", "bad"); });
  await paper.detectPaperService();
  assert.equal(paper.paperService.get(), "present");
  assert.equal(paper.notice.get()?.failed, true);
});

test("a listing read after an action does not bring an offline daemon back past the check of this tab's unanswered starts", async () => {
  const disk = storage();
  (await reload(disk, false)).pending.pendingStart("example@1", { symbols: ["BTCUSDT"] });
  let down = true;
  const { paper, calls, tick } = await reload(disk, false, async () => { if (down) throw new ApiError("PAPER_UNAVAILABLE", "no answer"); return {}; });
  await paper.detectPaperService();
  down = false;
  await paper.resumePaper({ paper_id: 3, candidate: "v@1", state: "unsealed" });
  assert.equal(paper.paperService.get(), "offline", "only the next poll turns it present");
  await tick();
  assert.equal(paper.paperService.get(), "present");
  assert.ok(calls.includes("GET /starts"));
});

test("a page whose own server does not answer does not call a paper daemon offline: it may have none (#4118)", async () => {
  const { paper } = await reload(storage(), false, async () => { throw new NoAnswer("PAPER_UNAVAILABLE", "TypeError: Failed to fetch"); });
  await paper.detectPaperService();
  assert.equal(paper.paperService.get(), "checking");
});

test("a server that answers its paper daemon is down has one, and the page calls it offline", async () => {
  const { paper } = await reload(storage(), false, async () => { throw new ApiError("PAPER_UNAVAILABLE", "connection refused"); });
  await paper.detectPaperService();
  assert.equal(paper.paperService.get(), "offline");
});
