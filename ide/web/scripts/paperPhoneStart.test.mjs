// A start the daemon accepts shows its run where the page is: a phone opens the run's own page (its Runs tab has no
// desktop Runs page to show), the desktop picks the run and shows its Runs page.
import assert from "node:assert/strict";
import { createContext } from "node:vm";
import { test } from "node:test";
import { loader } from "./load.mjs";

class ApiError extends Error { constructor(code, message) { super(message); this.code = code; } }
class NoAnswer extends ApiError {}
const atom = (value) => ({ get: () => value, set: (next) => { value = next; }, subscribe: () => () => {} });
const store = () => { const map = new Map(); return { get length() { return map.size; }, key: (i) => [...map.keys()][i],
  getItem: (k) => map.get(k) ?? null, setItem: (k, v) => map.set(k, v), removeItem: (k) => map.delete(k) }; };

async function start(phone) {
  const shown = [];
  const run = { paper_id: 7, candidate: "rsi@3", symbols: ["BTCUSDT"], state: "running" };
  const paperApi = async (path, init = {}) => {
    if (path.startsWith("/starts")) return { run: null };
    if (path === "/runs" && init.method === "POST") return { paper_id: 7, symbols: ["BTCUSDT"] };
    return { runs: [run], running: 1, memory: null, starting: [] };
  };
  const context = createContext({ window: { sessionStorage: store(), setTimeout: () => 0 }, crypto: { randomUUID: () => "op" } });
  const graph = loader({ context, sources: ["state/paper", "lib/pendingStarts", "lib/storage"], packages: [], stubs: {
    "lib/transport": { ApiError, NoAnswer, errorText: String }, "state/atom": { atom, useAtom: (a) => a.get() },
    "lib/paperApi": { paperApi }, "lib/shared": { shared: (_, next) => next }, "lib/polled": { polled: () => ({ read() {}, stop() {} }) },
    "model/chain": { ACTIVE: new Set(["running"]) }, "model/paperMemory": { full: () => null },
    "state/phone": { phoneNow: () => phone, openRun: (r) => shown.push(["openRun", r.kind, r.id]) },
    "state/shell": { showRunsPage: () => shown.push(["showRunsPage"]) },
    "state/stage": { chooseRun: (r) => shown.push(["chooseRun", r.paper_id]), pickWanted: () => false },
    "state/session": { sessionRequired: atom(false) },
  } });
  const paper = await graph.namespace("state/paper.ts");
  assert.equal(await paper.startPaper("rsi@3", { symbols: ["BTCUSDT"] }), true);
  return shown;
}

test("a phone opens the started run's page", async () => {
  assert.deepEqual(await start(true), [["openRun", "paper", 7]]);
});

test("the desktop picks the started run and shows its Runs page", async () => {
  assert.deepEqual(await start(false), [["chooseRun", 7], ["showRunsPage"]]);
});
