import assert from "node:assert/strict";
import { test } from "node:test";
import { createContext } from "node:vm";
import { storage } from "./harness.mjs";
import { loader } from "./load.mjs";

const ok = (data, status = 200) => new Response(JSON.stringify({ ok: true, data }), { status, headers: { "content-type": "application/json" } });
const refused = (code, status = 400) => new Response(JSON.stringify({ ok: false, error: { code, message: "Safe service message" } }), { status });
const done = (call, action, subject = {}) => ok({ request_id: call.body.request_id, action, ...subject });
async function harness(saved = new Map(), stateMode = false) {
  const calls = [], observations = [], errors = [], meta = { content: "old-nonce" };
  let count = 0, handler = () => refused("UNEXPECTED");
  const timers = [];
  const document = { querySelector: () => meta, hidden: false, addEventListener: () => {}, removeEventListener: () => {} };
  const context = createContext({
    Headers, Response, console, document,
    crypto: { randomUUID: () => `00000000-0000-4000-8000-${String(++count).padStart(12, "0")}`, getRandomValues: (bytes) => bytes.fill(3) },
    window: { setTimeout: (callback) => { timers.push(callback); return callback; }, clearTimeout: (callback) => { if (timers.includes(callback)) timers.splice(timers.indexOf(callback), 1); }, sessionStorage: storage(saved) },
    fetch: async (url, init) => { const call = { url, method: init.method, token: init.headers?.get?.("x-trade-paper-token"), body: init.body === undefined ? null : JSON.parse(init.body) }; calls.push(call); return handler(call); },
  });
  const graph = loader({ context });
  const commands = await graph.namespace(stateMode ? "state/liveTrading.ts" : "lib/liveTradingCommands.ts");
  const client = stateMode ? null : commands.createLiveCommands({ onRequest: (v) => observations.push(v), onError: (e) => errors.push(e), refresh: async () => {} });
  return {
    client, commands, state: stateMode ? commands : null, timers, calls, observations, errors, saved, meta, document, handle: (next) => { handler = next; },
    api: graph.loaded("lib/liveTradingApi.ts"),
  };
}

test("Live double-click shares one POST with the explicitly confirmed source hash", async () => {
  const h = await harness(); let reply;
  h.handle(() => new Promise((resolve) => { reply = resolve; }));
  const first = h.client.invoke("start", "/runs/run-a/start", { run_id: "run-a" }, () => ({ confirm_real_orders: "exact-source-hash" }));
  const second = h.client.invoke("start", "/runs/run-a/start", { run_id: "run-a" }, () => { throw new Error("second payload must not run"); });
  assert.equal(first, second);
  assert.equal(h.calls.length, 1);
  assert.equal(h.calls[0].body.confirm_real_orders, "exact-source-hash");
  reply(done(h.calls[0], "start", { run_id: "run-a" }));
  assert.equal((await first).outcome, "effect_recorded");
  assert.equal(h.observations.at(-1).outcome, "effect_recorded");
});

test("a save with no reply stores nothing, sends nothing by itself, and Send again repeats it once with its ID", async () => {
  const h = await harness();
  h.handle(() => { throw new Error("fictional-secret-in-a-raw-error"); });
  const lost = await h.client.invoke("credential_save", "/credentials", {}, () => ({ api_key: "fictional-key", api_secret: "fictional-secret" }));
  assert.equal(lost.outcome, "no_reply");
  assert.equal(h.saved.size, 0);
  assert.equal(h.calls.length, 1);
  assert.doesNotMatch(h.errors.map((e) => e.message).join(" ") + JSON.stringify(h.observations), /fictional-key|fictional-secret/);
  h.handle((call) => done(call, "credential_save", { credential_ref: "fictional-reference" }));
  const again = await h.client.resend(lost.request_id);
  assert.deepEqual(h.calls[1].body, h.calls[0].body);
  assert.equal(again.request_id, lost.request_id);
  assert.equal(again.outcome, "effect_recorded");
  assert.equal(again.target.credential_ref, "fictional-reference");
  assert.equal(await h.client.resend(lost.request_id), null, "a reply drops the body");
  assert.equal(h.calls.length, 2);
});

test("nonce renewal is the only POST retry and preserves the complete original body", async () => {
  const h = await harness();
  h.handle((call) => h.calls.length === 1
    ? new Response("{}", { status: 403, headers: { "x-trade-paper-token": "renewed" } })
    : done(call, "stop", { run_id: "run-a" }));
  await h.client.invoke("stop", "/runs/run-a/stop", { run_id: "run-a" }, () => ({}));
  assert.deepEqual(h.calls.map((c) => c.token), ["old-nonce", "renewed"]);
  assert.deepEqual(h.calls[0].body, h.calls[1].body);
  assert.equal(h.calls.filter((c) => c.method === "POST").length, 2);
});

test("session expiry, an unreadable reply, a foreign receipt or Live's unconfirmed record is no reply, never resent by itself", async () => {
  const cases = [() => new Response("Login", { status: 401 }), () => new Response("not json", { status: 200 }),
    () => ok({ request_id: "web-different", action: "preflight", run_id: "run-a" }), () => refused("LIVE_RECORD_UNAVAILABLE", 500)];
  for (const reply of cases) {
    const h = await harness(); h.handle(reply);
    const request = await h.client.invoke("preflight", "/runs/run-a/preflight", { run_id: "run-a" }, () => ({}));
    assert.equal(request.outcome, "no_reply");
    assert.equal(h.calls.length, 1);
  }
});

test("a refusal is Live's answer, in the page's words: no Send again holds its body", async () => {
  for (const status of [400, 409, 503]) {
    const h = await harness(); h.handle(() => refused("LIVE_CREDENTIAL_BUSY", status));
    const request = await h.client.invoke("credential_save", "/credentials", {}, () => ({ api_key: "dummy-key", api_secret: "dummy-secret" }));
    assert.equal(request.outcome, "refused");
    assert.equal(request.code, "LIVE_CREDENTIAL_BUSY");
    assert.match(request.message, /^A Live run that has not ended still uses the saved API key/, "the page's words for the code");
    assert.equal(await h.client.resend(request.request_id), null);
    assert.equal(h.calls.length, 1);
  }
});

test("a new click is a new request, and once Live does it an earlier one with no reply is dropped", async () => {
  const dropped = [], h = await harness();
  const client = h.commands.createLiveCommands({ onRequest: () => {}, onDrop: (id) => dropped.push(id), onError: () => {}, refresh: async () => {} });
  h.handle(() => { throw new Error("offline"); });
  const lost = await client.invoke("stop", "/runs/run-a/stop", { run_id: "run-a" }, () => ({}));
  h.handle((call) => done(call, "stop", { run_id: "run-a" }));
  const next = await client.invoke("stop", "/runs/run-a/stop", { run_id: "run-a" }, () => ({}));
  assert.notEqual(next.request_id, lost.request_id);
  assert.equal(next.outcome, "effect_recorded");
  assert.deepEqual(dropped, [lost.request_id]);
  assert.equal(await client.resend(lost.request_id), null);
});

test("prepare run IDs fit the native limit", async () => {
  const h = await harness();
  assert.match(h.commands.newLiveRunId(), /^web-[a-f0-9]{19}$/);
});

test("Live bootstrap, refresh and visible polling only read; disabled deployment exposes no writes", async () => {
  const h = await harness(new Map(), true);
  h.handle((call) => call.url === "/api/live" ? ok({
    availability: "ready", write_enabled: false, write_reason: "Configuration incomplete", credentials: { live: [], demo: [] }, runs: [],
    defaults: { environment: "live", drawdown_brake: "0.15", duration_seconds: 8100, leverage: "3" }, notify: { configured: false, last_sent_ns: null, last_error: null, dropped: 0 },
  }) : refused("UNEXPECTED"));
  await h.state.detectLiveTrading();
  await h.state.detectLiveTrading();
  await h.state.refreshLiveTrading();
  assert.equal(h.timers.length, 1);
  h.timers[0]();
  await new Promise((resolve) => setImmediate(resolve));
  assert(h.calls.every((call) => call.method === "GET" && call.body === null));
  const { view, actions } = h.state.liveTrading.get();
  assert.equal(view.notice, "Configuration incomplete");
  assert.equal(view.requests.length, 0);
  assert.equal(actions.start, undefined);
  assert.equal(actions.saveCredentials, undefined);
  assert.equal(typeof actions.refresh, "function");
});

test("an IDE without Live is read once, not every 15 s: its answer does not change by itself (#4119, #6193)", async () => {
  for (const code of ["LIVE_NOT_CONFIGURED"]) {
    const h = await harness(new Map(), true);
    h.handle(() => refused(code, 503));
    await h.state.detectLiveTrading();
    assert.equal(h.calls.length, 1);
    assert.equal(h.timers.length, 0, "no next read is scheduled");
    assert.equal(h.state.liveTrading.get().view.reason, code);
    h.handle(() => ok({ availability: "ready", write_enabled: false, write_reason: null, credentials: { live: [], demo: [] }, runs: [],
      defaults: { environment: "live", drawdown_brake: "0.15", duration_seconds: 8100, leverage: "3" }, notify: { configured: false, last_sent_ns: null, last_error: null, dropped: 0 } }));
    await h.state.refreshLiveTrading();
    assert.equal(h.timers.length, 1, "Live found by a refresh is read on");
    h.handle(() => refused(code, 503));
    await h.state.refreshLiveTrading();
    assert.equal(h.timers.length, 1, "Live once read is asked for again, whatever one answer says");
  }
  const h = await harness(new Map(), true);
  h.handle(() => refused("EXEC_REMOTE_UNAVAILABLE", 503));
  await h.state.detectLiveTrading();
  assert.equal(h.timers.length, 1, "a host that did not answer is read again");
});

test("on an IDE without Live the launch page reads the selected candidate once, not every 30 s (#4119)", async () => {
  const timers = [], calls = [];
  const context = createContext({ Headers, Response, console,
    document: { querySelector: () => ({ content: "n" }), hidden: false, addEventListener: () => {}, removeEventListener: () => {} },
    window: { setTimeout: (callback) => timers.push(callback), clearTimeout: () => {} },
    fetch: async (url) => { calls.push(url); return refused("LIVE_NOT_CONFIGURED", 503); } });
  let effect = null;
  const graph = loader({ context, stubs: { react: { useEffect: (f) => { effect = f; }, useState: (v) => [v, () => {}] },
    "state/researchLines": { useResearchLines: () => ({}) }, "state/researchReadings": { useLineReadings: () => ({ lines: {} }) }, "state/atom": { useAtom: () => null }, "state/liveTrading": { useLiveTrading: () => ({ places: [] }) },
    "state/liveWorkspace": { useLiveDraft: () => null }, "state/paper": { usePaperRuns: () => null }, "state/shown": { useShown: () => ({}) },
    "state/stage": { choices: null, choiceOf: () => ({}) }, "model/view": { useView: () => ({}), useWidget: () => null }, "lib/lines": { lineOf: () => null } } });
  const { useLiveSource } = await graph.namespace("state/liveRun.ts");
  assert.equal(useLiveSource("rsi@4").read, "reading");
  effect();
  for (let i = 0; i < 20; i++) await new Promise((resolve) => setImmediate(resolve));
  assert.equal(calls.length, 1);
  assert.equal(timers.length, 0, "no next read is scheduled");
});

test("a home-read failure retains explicit stop and local maintenance for a known run", async () => {
  const h = await harness(new Map(), true);
  const retainedRun = {
    run_id: "run-a", source: { source_sha256: "source", entry_class: "Strategy" }, candidate: { strategy_id: "fixture", revision: "1" },
    runtime: { digest: "sha256:fixture" }, symbols: [],
    config: { environment: "live", drawdown_brake: "0.15", duration_seconds: "8100", leverage: "3" },
    host: { state: "running", mode: "run", account_owned: true, exit_code: null }, stop_requested: false, terminal: null,
    custody: { released: false, release_reason: null, archived: false }, account: null, orders: null, positions: null, evidence: [], complete: false,
  };
  h.handle(() => ok({ availability: "ready", write_enabled: true, write_reason: null, credentials: { live: [], demo: [] }, runs: [retainedRun],
    defaults: { environment: "live", drawdown_brake: "0.15", duration_seconds: 8100, leverage: "3" }, notify: { configured: false, last_sent_ns: null, last_error: null, dropped: 0 } }));
  await h.state.detectLiveTrading();
  h.handle((call) => call.method === "POST" ? done(call, "stop", { run_id: "run-a" }) : refused("LIVE_OBSERVATION_UNAVAILABLE", 503));
  await h.state.refreshLiveTrading();
  const { view, actions } = h.state.liveTrading.get();
  assert.equal(view.availability, "unavailable");
  assert.equal(view.runs[0].id, "run-a");
  assert.equal(actions.start, undefined);
  assert.equal(actions.prepare, undefined);
  for (const name of ["stop", "resend"]) assert.equal(typeof actions[name], "function");
  await actions.stop("run-a");
  assert.equal(h.calls.filter((call) => call.method === "POST").length, 1);
  assert.equal(h.calls.find((call) => call.method === "POST").url, "/api/live/runs/run-a/stop");
});

test("release admission never hides STOP", async () => {
  const h = await harness(new Map(), true);
  const home = { availability: "ready", write_enabled: false,
    write_reason: "LIVE_RELEASE_UNAVAILABLE", credentials: { live: [], demo: [] }, runs: [],
    defaults: { environment: "live", drawdown_brake: "0.15", duration_seconds: 8100, leverage: "3" }, notify: { configured: false, last_sent_ns: null, last_error: null, dropped: 0 } };
  h.handle(() => ok(home));
  await h.state.detectLiveTrading();
  let actions = h.state.liveTrading.get().actions;
  for (const name of ["stop", "resend", "refresh", "inspect"]) assert.equal(typeof actions[name], "function");
  for (const name of ["prepare", "start", "preflight", "reconcile", "saveCredentials", "removeCredential"]) assert.equal(actions[name], undefined);
  h.handle((call) => call.method === "POST" ? done(call, "stop", { run_id: "known-run" }) : refused("LIVE_RELEASE_UNAVAILABLE", 503));
  await h.state.refreshLiveTrading();
  actions = h.state.liveTrading.get().actions;
  assert.equal(typeof actions.stop, "function");
  assert.equal(actions.start, undefined);
  await actions.stop("known-run");
  assert.equal(h.calls.filter((call) => call.method === "POST").length, 1);
  assert.equal(h.calls.find((call) => call.method === "POST").url, "/api/live/runs/known-run/stop");
});


const DEFAULTS = { environment: "live", drawdown_brake: "0.15", duration_seconds: 8100, leverage: "3" };
const NOTIFY = { configured: false, last_sent_ns: null, last_error: null, dropped: 0 };
const liveRun = (id, { state = "running", owned = true } = {}) => ({
  run_id: id, source: { source_sha256: "source", entry_class: "Strategy" }, candidate: { strategy_id: "fixture", revision: "1" }, runtime: { digest: "d" }, symbols: ["BTCUSDT"],
  config: { environment: "live", drawdown_brake: "0.15", duration_seconds: null, leverage: "3" }, host: { state, mode: "run", account_owned: owned, exit_code: null },
  stop_requested: false, terminal: null, custody: { released: false, release_reason: null, archived: false }, account: null, orders: null, positions: null, evidence: [], complete: false });
const liveHome = (runs) => ({ availability: "ready", write_enabled: true, write_reason: null, execution_only: true, runs, defaults: DEFAULTS, notify: NOTIFY,
  credentials: { live: [{ credential_ref: "k", observed_ns: "1", selected: true, available: true, removed: false, referenced_runs: runs.map((r) => r.run_id) }], demo: [] } });
const PAPER = { at: 1, value: { runs: [] }, error: null };
const machine = (name, live) => ({ name, host: "h", port: 22, fingerprint: `SHA256:${name}`, reading: false, paper: PAPER, live });
const says = (runs) => ({ at: 1, value: liveHome(runs), error: null });
const down = (value = null) => ({ at: value && 1, value, error: { code: "EXEC_REMOTE_UNAVAILABLE", message: "It does not answer." } });

/** The page's Live state on a workstation whose fleet answers `fleet()`; POSTs go to `post`. */
async function remote(fleet, post = () => refused("UNEXPECTED")) {
  const h = await harness(new Map(), true); h.meta.content = "remote";
  h.handle((call) => call.method === "POST" ? post(call)
    : call.url === "/api/exec/machines" ? new Response(JSON.stringify({ machines: fleet() }))
    : new Response(JSON.stringify(fleet().find((m) => call.url === `/api/exec/machines/${m.name}`) ?? {}), { status: 200 }));
  // The page's meta tag for the execution plane is asked by another selector: this page is a workstation's.
  h.document.querySelector = (selector) => selector.includes("trade-plane") ? null : h.meta;
  await h.state.detectLiveTrading();
  return h;
}

test("remote Live: every machine's runs in one list, an action goes to the machine of its run, whatever another says", async () => {
  const fleet = [machine("osaka", down(liveHome([liveRun("web-1")]))), machine("tokyo", says([liveRun("web-1"), liveRun("web-2")]))];
  const h = await remote(() => fleet, (call) => done(call, "stop", { run_id: "web-1" }));
  const { view, actions, places } = h.state.liveTrading.get();
  assert.deepEqual(Array.from(view.runs, (r) => r.id), ["osaka/web-1", "tokyo/web-1", "tokyo/web-2"]);
  assert.deepEqual(Array.from(view.runs, (r) => r.silent === true), [true, false, false], "one that does not answer keeps its last facts, said to be old");
  assert.equal(view.availability, "ready", "one unreachable machine closes nothing for the others");
  assert.deepEqual(Array.from(places, (p) => [p.machine, p.view.availability, typeof p.actions.prepare].join()), ["osaka,unavailable,undefined", "tokyo,ready,function"]);
  assert.deepEqual(Array.from(view.credentials.live.flatMap((c) => Array.from(c.runIds))), ["osaka/web-1", "tokyo/web-1", "tokyo/web-2"]);
  await actions.stop("tokyo/web-1");
  await actions.stop("osaka/web-1");
  assert.deepEqual(h.calls.filter((c) => c.method === "POST").map((c) => c.url), ["/api/exec/remote/tokyo/live/runs/web-1/stop", "/api/exec/remote/osaka/live/runs/web-1/stop"]);
  assert.equal(h.state.liveTrading.get().view.requests.at(-1).target.run_id.endsWith("/web-1"), true);
});

test("remote Live: no machine registered, one removed, and one read for the first time later", async () => {
  let fleet = [];
  const h = await remote(() => fleet), state = () => h.state.liveTrading.get();
  assert.equal(state().view.reason, "EXEC_REMOTE_UNCONFIGURED");
  fleet = [machine("tokyo", { at: null, value: null, error: null })];
  await h.state.refreshLiveTrading();
  assert.equal(state().read, false, "a machine not read yet is being read, not failed");
  fleet = [machine("tokyo", says([liveRun("web-1")]))];
  await h.state.refreshLiveTrading();
  assert.deepEqual(Array.from(state().view.runs, (r) => r.id), ["tokyo/web-1"]);
  fleet = [];
  await h.state.refreshLiveTrading();
  assert.equal(state().view.runs.length, 0);
  assert.equal(state().view.reason, "EXEC_REMOTE_UNCONFIGURED");
});

test("a prepared run is known by its machine; a lost answer is not sent again by itself, and Send again repeats it there", async () => {
  let lost = true;
  const h = await remote(() => [machine("osaka", says([])), machine("tokyo", says([]))], (call) => lost ? refused("EXEC_RESPONSE_UNKNOWN", 502) : done(call, "prepare", { run_id: call.body.run_id }));
  const place = () => h.state.liveTrading.get().places[1];
  const request = await place().actions.prepare({ candidate: "s@1", symbols: ["BTCUSDT"], environment: "live", values: { drawdown_brake: "15", duration_seconds: "", leverage: "3" } });
  assert.equal(request.outcome, "no_reply");
  const posts = () => h.calls.filter((c) => c.method === "POST");
  assert.equal(posts().length, 1);
  lost = false;
  const again = await h.state.liveTrading.get().actions.resend(request.request_id);
  assert.deepEqual(posts().map((c) => c.url), Array(2).fill("/api/exec/remote/tokyo/live/runs"));
  assert.deepEqual(posts()[0].body, posts()[1].body);
  assert.equal(again.target.run_id, `tokyo/${posts()[0].body.run_id}`);
});

test("a candidate's research is read on this computer, whichever machine runs it", async () => {
  const h = await harness(); h.meta.content = "remote"; h.handle(() => ok({}));
  await h.api.researchApi("/candidates/s/2");
  h.meta.content = ""; await h.api.researchApi("/candidates/s/2");
  assert.deepEqual(h.calls.map((c) => c.url), ["/api/exec/live/candidates/s/2", "/api/live/candidates/s/2"]);
});

test("coalesced prepares return the same receipt while another operation finishes between them", async () => {
  const h = await harness(); let replyPrepare;
  h.handle((call) => call.url === "/api/live/runs" ? new Promise((resolve) => { replyPrepare = resolve; }) : done(call, "stop", { run_id: "other-run" }));
  const first = h.client.invoke("prepare", "/runs", { run_id: "prepared-run" }, () => ({}));
  const second = h.client.invoke("prepare", "/runs", { run_id: "discarded-run" }, () => { throw new Error("no duplicate payload"); });
  assert.equal(first, second);
  await h.client.invoke("stop", "/runs/other-run/stop", { run_id: "other-run" }, () => ({}));
  assert.equal(h.observations.at(-1).target.run_id, "other-run");
  replyPrepare(done(h.calls[0], "prepare", { run_id: "prepared-run", credential_ref: "a".repeat(32) }));
  const receipt = await first;
  assert.equal(receipt.action, "prepare");
  assert.equal(receipt.target.run_id, "prepared-run");
  assert.equal(await second, receipt);
  assert.equal(h.calls.filter((call) => call.url === "/api/live/runs").length, 1);
});

test("remote Live: a newer listing a machine left before it went silent is taken, and a page server that is down makes nothing look current", async () => {
  let fleet = [machine("osaka", says([]))], dead = false;
  const h = await remote(() => { if (dead) throw new Error("down"); return fleet; }), state = () => h.state.liveTrading.get();
  fleet = [machine("osaka", down(liveHome([liveRun("web-9")])))];
  await h.state.refreshLiveTrading();
  assert.deepEqual(Array.from(state().view.runs, (r) => [r.id, r.silent].join()), ["osaka/web-9,true"]);
  fleet = [machine("osaka", says([liveRun("web-9")]))];
  await h.state.refreshLiveTrading();
  assert.equal(state().view.runs[0].silent, undefined);
  dead = true;
  await h.state.refreshLiveTrading(); await h.state.refreshLiveTrading();
  assert.equal(state().view.availability, "unavailable");
  assert.equal(state().view.runs[0].silent, true);
  assert.equal(state().view.reason, "EXEC_PAGE_UNAVAILABLE");
});

test("remote Live: a page whose server never answered says so, not that it is reading", async () => {
  const h = await remote(() => { throw new Error("down"); });
  await h.state.refreshLiveTrading();
  const { read, view } = h.state.liveTrading.get();
  assert.deepEqual([read, view.reason], [true, "EXEC_PAGE_UNAVAILABLE"]);
});

test("remote Live: a machine registered again under its name does not inherit the old one's runs, nor its being chosen", async () => {
  let fleet = [machine("osaka", says([liveRun("web-1")]))];
  const h = await remote(() => fleet);
  h.state.liveMachine.set("osaka");
  await h.state.refreshLiveTrading();
  assert.equal(h.state.liveMachine.get(), "osaka");
  fleet = [{ ...machine("osaka", down()), fingerprint: "SHA256:another" }];
  await h.state.refreshLiveTrading();
  assert.equal(h.state.liveTrading.get().view.runs.length, 0);
  assert.equal(h.state.liveMachine.get(), null);
});

test("a machine that runs Paper only is no place to ask about the account", async () => {
  const h = await remote(() => [machine("paperbox", { at: null, value: null, error: { code: "LIVE_NOT_CONFIGURED", message: "none" } }), machine("osaka", down()),
    machine("new", { at: null, value: null, error: null }), machine("tokyo", says([]))]);
  const { besides } = await loader().namespace("model/livePlaces.ts"), found = besides(h.state.liveTrading.get().places, "tokyo");
  assert.deepEqual([Array.from(found.unread), Array.from(found.awaited)], [["osaka"], ["new"]]);
  const { allListed } = await loader().namespace("model/livePlaces.ts"), state = h.state.liveTrading.get();
  const but = (...names) => allListed({ ...state, read: true, places: state.places.filter((place) => !names.includes(place.machine)) });
  assert.deepEqual([but(), but("osaka"), but("new"), but("osaka", "new")], [false, false, false, true], "no Live run is said only once all have listed theirs");
});

test("Send again that does not get to the machine says nothing of the start it repeats", async () => {
  const h = await harness();
  h.handle(() => refused("EXEC_RESPONSE_UNKNOWN", 502));
  const lost = await h.client.invoke("start", "/runs/run-a/start", { run_id: "run-a" }, () => ({}));
  h.handle(() => refused("EXEC_REMOTE_UNAVAILABLE", 503));
  const again = await h.client.resend(lost.request_id);
  assert.equal(again.outcome, "no_reply");
  assert.ok(again.message, "why it did not get there is said on the launch page too");
  for (const code of ["EXEC_ACCOUNT_BUSY", "EXEC_ACCOUNT_UNREAD", "LIVE_PAPER_UNRECONCILED"]) {
    h.handle(() => refused(code, 409));
    assert.equal((await h.client.resend(lost.request_id)).outcome, "no_reply", `${code}: the first may still be under way`);
  }
  h.handle(() => refused("LIVE_ACCOUNT_NOT_FLAT", 409));
  assert.equal((await h.client.resend(lost.request_id)).outcome, "refused", "Live's own answer to this request");
  h.handle(() => refused("EXEC_REMOTE_UNAVAILABLE", 503));
  assert.equal((await h.client.invoke("start", "/runs/run-b/start", { run_id: "run-b" }, () => ({}))).outcome, "refused", "a first one was never sent");
});

test("remote Live: a page server started again leaves a machine as being read, and one whose Live is gone holds nothing", async () => {
  let fleet = [machine("osaka", says([liveRun("web-9")])), machine("tokyo", says([]))];
  const h = await remote(() => fleet), { besides } = await loader().namespace("model/livePlaces.ts");
  const found = () => { const { elsewhere, unread, awaited } = besides(h.state.liveTrading.get().places, "tokyo"); return [elsewhere.map((r) => r.id), [...unread], [...awaited]]; };
  const plain = (value) => JSON.parse(JSON.stringify(value));
  assert.deepEqual(plain(found()), [["osaka/web-9"], [], []]);
  fleet = [machine("osaka", { at: null, value: null, error: null }), fleet[1]];
  await h.state.refreshLiveTrading();
  assert.deepEqual(plain(found()), [["osaka/web-9"], [], ["osaka"]], "its last facts count while it is read");
  assert.equal(h.state.liveTrading.get().view.runs[0].silent, true);
  fleet = [machine("osaka", { at: null, value: null, error: { code: "LIVE_NOT_CONFIGURED", message: "none" } }), fleet[1]];
  await h.state.refreshLiveTrading();
  assert.deepEqual(plain(found()), [[], [], []]);
});
