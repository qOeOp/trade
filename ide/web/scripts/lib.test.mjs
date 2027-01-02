// lib/: the page's own helpers for shared lines, pending starts, first-start setup and polling.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createContext } from "node:vm";
import { loader, namespace } from "./load.mjs";

// A new read that changed nothing must hand back the objects already drawn (lib/shared.ts): the page redraws by identity.
{
  const { shared } = await namespace("lib/shared.ts", { sources: [], packages: [] });
  const copy = (x) => JSON.parse(JSON.stringify(x));

  test("an equal read is the last one itself", () => {
    const view = { scope: { commit: "a" }, widgets: [{ points: [1, 2] }, { points: [] }], none: null };
    assert.equal(shared(view, copy(view)), view);
  });

  test("what changed is new and everything beside it stays", () => {
    const view = { scope: { commit: "a" }, widgets: [{ points: [1, 2] }, { points: [3] }] };
    const next = shared(view, { scope: { commit: "b" }, widgets: copy(view.widgets) });
    assert.notEqual(next, view);
    assert.equal(next.scope.commit, "b");
    assert.equal(next.widgets, view.widgets);

    const moved = shared(view, { scope: copy(view.scope), widgets: [{ points: [1, 2] }, { points: [4] }] });
    assert.equal(moved.scope, view.scope);
    assert.equal(moved.widgets[0], view.widgets[0]);
    assert.deepEqual(moved.widgets[1], { points: [4] });
  });

  test("a part added, removed or of another shape is not taken for the last one", () => {
    assert.deepEqual(shared({ a: 1 }, { a: 1, b: 2 }), { a: 1, b: 2 });
    assert.deepEqual(shared({ a: 1, b: 2 }, { a: 1 }), { a: 1 });
    assert.deepEqual(shared({ a: undefined }, { b: undefined }), { b: undefined });
    assert.deepEqual(shared([1, 2], [1]), [1]);
    assert.deepEqual(shared({ 0: 1 }, [1]), [1]);
    assert.equal(Array.isArray(shared({ 0: 1 }, [1])), true);
    assert.equal(shared(null, 1), 1);
    assert.equal(shared({ a: 1 }, null), null);
  });
}

// Paper starts still on their way (lib/pendingStarts.ts), kept per browser tab in its sessionStorage.
{
  function storage() {
    const map = new Map();
    return { get length() { return map.size; }, key: (i) => [...map.keys()][i], getItem: (k) => map.get(k) ?? null,
      setItem: (k, v) => map.set(k, v), removeItem: (k) => map.delete(k) };
  }
  function page(sessionStorage) {
    let n = 0;
    const context = createContext({ window: { sessionStorage }, crypto: { randomUUID: () => `page-${++n}-${Math.random()}` } });
    return namespace("lib/pendingStarts.ts", { context, sources: ["lib/storage"], packages: [] });
  }
  test("a lost response survives page reload and confirmation removes only its own pending command", async () => {
    const disk = storage(), first = await page(disk);
    const a = first.pendingStart("a@1", { symbols: ["BTCUSDT"] });
    const b = first.pendingStart("b@1", { universe: "pool" });
    const reload = await page(disk);
    assert.equal(reload.pendingStart("a@1", { symbols: ["BTCUSDT"] }).op_id, a.op_id);
    assert.equal(reload.unconfirmedStarts().length, 2);
    reload.confirmStart(a.op_id);
    const next = await page(disk);
    assert.equal(next.unconfirmedStarts().length, 1);
    assert.equal(next.unconfirmedStarts()[0].op_id, b.op_id);
    assert.equal("balance" in next.unconfirmedStarts()[0], false);
  });
  test("a different scope is a distinct user operation", async () => {
    const p = await page(storage());
    assert.notEqual(p.pendingStart("a@1", { symbols: ["BTCUSDT"] }).op_id,
      p.pendingStart("a@1", { symbols: ["ETHUSDT"] }).op_id);
  });
  test("a start refused because the version already has a run is settled, not sent again on the next load", async () => {
    const p = await page(storage());
    assert.equal(p.unsettled("PAPER_RUN_ACTIVE"), false);
    for (const code of ["PAPER_UNAVAILABLE", "PAPER_FAILED", "AUTH_REQUIRED"]) assert.equal(p.unsettled(code), true, code);
  });
}

// Which question the first-start page asks, given what the service knows and what it refused.
{
  const setupApi = (fetch = () => { throw new Error("no fetch"); }) => namespace("lib/setupApi.ts", {
    context: createContext({}), sources: [], packages: [], stubs: { "lib/transport": { pageFetch: fetch } },
  });

  const waiting = (repository = null) => ({ state: "waiting", repository, local: false, public_key: "k", key_refusal: null, step: null, refusal: null });

  test("a repository nobody named is asked for; a named one goes on to the key", async () => {
    const { question } = await setupApi();
    assert.equal(question(waiting(), null, null, false), "repository");
    assert.equal(question(waiting(), null, "o/r", false), "key", "answered on the page");
    assert.equal(question(waiting("o/r"), null, null, false), "key", "named by the deployment");
    assert.equal(question(waiting("o/r"), null, null, true), "repository", "going back to change it");
  });

  test("each refusal goes back to the question that can fix it", async () => {
    const { question } = await setupApi();
    for (const code of ["BOOTSTRAP_FAILED", "REMOTE_INVALID"]) assert.equal(question(waiting("o/r"), { code, message: "" }, null, false), "repository", code);
    for (const code of ["DOLTHUB_CREDENTIALS", "PUBLISH_FAILED"]) assert.equal(question(waiting("o/r"), { code, message: "" }, null, false), "key", code);
  });

  test("no setup port is told apart from one that does not answer now", async () => {
    const answers = [{ status: 404, ok: false, json: async () => ({}) }, { status: 502, ok: false, json: async () => ({ code: "SETUP_UNAVAILABLE" }) },
      { status: 200, ok: true, json: async () => { throw new Error("a page, not an answer"); } }, { status: 200, ok: true, json: async () => waiting() }];
    const { readSetup } = await setupApi(async () => answers.shift());
    assert.equal(await readSetup(), "none");
    assert.equal(await readSetup(), "down");
    assert.equal(await readSetup(), "down");
    assert.equal((await readSetup()).state, "waiting");
  });

  test("keeping the ledger on this computer asks with no repository", async () => {
    const sent = [];
    const { askSetup } = await setupApi(async (_url, init) => { sent.push(JSON.parse(init.body)); return { status: 202, ok: true, json: async () => ({ ...waiting(), state: "running", local: true }) }; });
    assert.equal((await askSetup({ local: true })).local, true);
    await askSetup("o/r");
    assert.deepEqual(sent, [{ local: true }, { repository: "o/r" }]);
  });

  test("a request's answer is its own kind's, a refusal as it came, or why there is none", async () => {
    const running = { state: "done", connect: { state: "idle" } }, sent = [];
    let reply;
    const api = await setupApi(async (url, init) => { sent.push([url, init.method, JSON.parse(init.body)]); return reply(); });
    const json = (body, status = 200) => () => ({ status, json: async () => body });
    reply = json(running);
    assert.equal(await api.makeKey(), running);
    await api.confirmCutover("0.10.0"); await api.withdrawCutover(); await api.addBackup("/V/x"); await api.connectDoltHub("o/r"); await api.askSetup("o/r");
    assert.deepEqual(sent, [["key", {}], ["cutover", { version: "0.10.0" }], ["cutover", { withdraw: true }], ["backup", { path: "/V/x" }], ["connect", { repository: "o/r" }], ["", { repository: "o/r" }]]
      .map(([path, body]) => [`/api/setup/${path}`, "POST", body]));
    const refusal = { code: "BUSY", message: "a replay runs" };
    reply = json(refusal, 409);
    assert.equal(await api.makeKey(), refusal);
    reply = json(waiting());
    assert.equal((await api.askSetup("o/r")).state, "waiting");
    assert.deepEqual({ ...await api.makeKey() }, { code: "SETUP_UNAVAILABLE", message: "200" }, "a first start's answer is not the running ledger's");
    reply = () => { throw new TypeError("Failed to fetch"); };
    for (const ask of [() => api.makeKey(), () => api.askSetup("o/r")]) assert.deepEqual({ ...await ask() }, { code: "SETUP_UNAVAILABLE", message: "TypeError: Failed to fetch" });
  });

  test("a setup request of an expired sign-in says so, not that its page is no JSON", async () => {
    const { askSetup } = await loader({ stubs: { "lib/transport": { pageFetch: async () => new Response("<html>", { status: 401 }) } } }).namespace("lib/setupApi.ts");
    assert.equal((await askSetup({ local: true })).code, "AUTH_REQUIRED");
  });

  test("a step reads as a sentence without the remote's host", async () => {
    const { stepLine } = await setupApi();
    assert.equal(stepLine("reading https://doltremoteapi.dolthub.com/o/r"), "Reading o/r…");
    assert.equal(stepLine(null), "Starting…");
  });
}

// The page's polls (lib/polled.ts): a hidden page reads nothing until it shows again, and a poll asks again only
// as long as its answers say to.
{
  async function page(statuses) {
    const timers = [], listeners = new Set(), asked = [];
    const document = { hidden: false, querySelector: () => null,
      addEventListener: (_, l) => listeners.add(l), removeEventListener: (_, l) => listeners.delete(l) };
    const context = createContext({
      Headers, document,
      window: { setTimeout: (tick, ms) => timers.push({ tick, ms }), clearTimeout: () => {} },
      fetch: async (url) => { asked.push(url); return new Response(JSON.stringify({ n: asked.length }), { status: statuses.shift() ?? 200 }); },
    });
    const { polled } = await loader({ context, sources: ["lib/transport", "lib/polled"], packages: [] }).namespace("lib/polled.ts");
    const settle = () => new Promise((done) => setImmediate(done));
    const show = async (hidden) => { document.hidden = hidden; listeners.forEach((l) => l()); await settle(); };
    return { polled, timers, asked, listeners, show, settle };
  }

  test("a read that comes due while the page is hidden waits until it shows", async () => {
    const p = await page([]), seen = [];
    await p.polled("/api/about", 60_000, (answer) => seen.push(answer.body.n)).read();
    assert.deepEqual(seen, [1]);
    await p.show(true);
    p.timers.at(-1).tick();
    await p.settle();
    assert.equal(p.asked.length, 1);
    await p.show(false);
    assert.deepEqual(seen, [1, 2]);
    assert.equal(p.timers.at(-1).ms, 60_000);
  });

  test("the answer sets the next wait; null stops until read again, and stop ends it", async () => {
    const p = await page([404, 200, 200]);
    const poll = p.polled("/api/market-import", (answer) => answer.status === 404 ? null : 1000);
    await poll.read();
    assert.equal(p.timers.length, 0);
    await poll.read();
    assert.deepEqual(p.timers.map((t) => t.ms), [1000]);
    poll.stop();
    p.timers[0].tick();
    await p.settle();
    assert.equal(p.listeners.size, 0);
    assert.equal(p.asked.length, 2);
    assert.equal(p.timers.length, 1);
  });
}

test("a shortcut acts on what is seen: never behind a dialog but the one it closes, and in a field only when it may", async () => {
  let press, dialog = null;
  const window = { addEventListener: (_, on) => { press = on; }, removeEventListener() {} };
  Object.assign(globalThis, { window, document: { querySelector: () => dialog } });
  const { bind } = await loader().namespace("lib/keys.ts"), ran = [];
  bind([{ keys: "b", run: () => ran.push("b") }, { keys: "k", whileTyping: true, closes: () => dialog === "palette", run: () => ran.push("k") }]);
  const on = (open, tagName) => {
    ran.length = 0;
    dialog = open;
    for (const key of ["b", "k"]) press({ key, code: key, target: { tagName, matches: (found) => found.includes(tagName.toLowerCase()) }, getModifierState: () => false, preventDefault() {} });
    return ran.join("");
  };
  assert.deepEqual([on(null, "BUTTON"), on(null, "INPUT"), on("settings", "BUTTON"), on("settings", "INPUT"), on("palette", "INPUT")], ["bk", "k", "", "", "k"]);
});
