// A start an earlier page sent without hearing its answer is asked of the daemon on the next load and never sent
// again by itself: the daemon would resolve a resent start against the contracts and research of now.
import assert from "node:assert/strict";
import { createContext } from "node:vm";
import { test } from "node:test";
import { loader } from "./load.mjs";

class ApiError extends Error { constructor(code, message) { super(message); this.code = code; } }
const atom = (value) => { const listeners = new Set(); return { get: () => value, set: (next) => { value = next; listeners.forEach((l) => l()); }, subscribe: (l) => (listeners.add(l), () => listeners.delete(l)) }; };

function storage() {
  const map = new Map();
  return { get length() { return map.size; }, key: (i) => [...map.keys()][i], getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => map.set(k, v), removeItem: (k) => map.delete(k) };
}

const idle = async () => ({ runs: [], running: 0, memory: null, starting: [] });
async function reload(sessionStorage, accepted, health = async () => ({}), runs = idle) {
  const calls = [];
  const paperApi = async (path, init = {}) => {
    calls.push(`${init.method ?? "GET"} ${path.split("?")[0]}`);
    if (path === "/health") return health();
    if (path === "/runs" && !init.method) return runs();
    if (path.startsWith("/starts")) return { run: accepted ? { paper_id: 7, symbols: ["BTCUSDT"] } : null };
    return { paper_id: 7, symbols: ["BTCUSDT"] };
  };
  const poller = {};
  const context = createContext({ window: { sessionStorage, setTimeout: () => 0 }, crypto: { randomUUID: () => `${Math.random()}` } });
  const graph = loader({ context, sources: ["state/paper", "lib/pendingStarts", "lib/storage"], packages: [], stubs: {
    "lib/transport": { ApiError, errorText: String }, "state/atom": { atom, useAtom: (a) => a.get() },
    "lib/paperApi": { paperApi }, "lib/shared": { shared: (_, next) => next },
    "lib/polled": { polled: (read) => { poller.read = read; const first = read(); return { read: () => first, stop() {} }; } }, "model/chain": { ACTIVE: new Set() },
    "model/paperMemory": { full: () => null }, "state/phone": { phoneNow: () => false, openRun: () => {} },
    "state/shell": { showRunsPage: () => {} }, "state/stage": { chooseRun: () => {}, pickWanted: () => {} },
    "state/session": { sessionRequired: atom(false) },
  } });
  const paper = await graph.namespace("state/paper.ts");
  const pending = graph.loaded("lib/pendingStarts.ts");
  return { paper, pending, calls, tick: () => poller.read() };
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
