// Paper on registered remote machines (state/machines.ts, state/paper.ts): their runs beside this computer's, a machine
// that does not answer keeping its last ones, and a start on a machine sent once and looked up when its answer is lost.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { find, storage, walk } from "./harness.mjs";
import { loader } from "./load.mjs";

const START = { format: "paper-start-v1", runtime: "r", version: "0.9.8" };
const run = (paper_id, extra = {}) => ({ paper_id, candidate: "rsi@3", symbols: ["BTCUSDT"], state: "running", created_at: "2026-12-26T00:00:00Z", ...extra });
const listing = (runs = [], extra = {}) => ({ runs, running: runs.length, memory: { full: null, free: 2048 }, starting: [], start: START, ...extra });
const machine = (name, value, error = null) => ({ name, host: `${name}.example`, port: 22, fingerprint: "SHA256:x", reading: false,
  paper: { at: 1_700_000_000, value, error }, live: { at: null, value: null, error: null } });
const DOWN = { code: "EXEC_REMOTE_UNAVAILABLE", message: "cannot be reached" };

/** The page over `server`: a request's answer by "METHOD path", a function of its body; a string is refused with that code. */
async function page(server, disk = new Map()) {
  const asked = [], stages = [], links = [];
  globalThis.window = { setTimeout: () => 0, clearTimeout() {}, sessionStorage: storage(disk), localStorage: storage() };
  globalThis.document = { querySelector: () => null, addEventListener() {}, removeEventListener() {}, hidden: false };
  globalThis.fetch = async (url, init = {}) => {
    const key = `${init.method ?? "GET"} ${url.split("?")[0]}`, found = server[key];
    asked.push(key);
    const answer = typeof found === "function" ? found(init.body ? JSON.parse(init.body) : new URL(url, "http://x").searchParams) : found;
    if (answer === undefined) throw new Error(`not served: ${key}`);
    const status = typeof answer === "string" ? 409 : 200;
    const refused = { code: answer, message: answer }, wrapped = url.startsWith("/api/exec/") ? { ok: false, error: refused } : refused;
    return new Response(JSON.stringify(status === 200 ? answer : wrapped), { status });
  };
  const graph = loader({ stubs: {
    "state/phone": { phoneNow: () => false, openRun() {} }, "state/shell": { showRunsPage() {} },
    "state/stage": { chooseRun: (r) => stages.push(r), pickWanted: (runs, listed) => { links.push([null, "box", "gone"].map(listed)); return false; } },
  } });
  const paper = await graph.namespace("state/paper.ts"), fleet = await graph.namespace("state/machines.ts");
  const actions = await graph.namespace("state/paperRunActions.ts"), pending = await graph.namespace("lib/pendingStarts.ts");
  await fleet.readMachines();
  await paper.refresh(null);
  return { paper, fleet, actions, pending, asked, stages, links };
}
const base = (machines, own = listing()) => ({ "GET /api/paper/runs": () => own, "GET /api/exec/machines": () => ({ machines }) });
const posts = (asked) => asked.filter((key) => key.startsWith("POST"));

test("the same run number on two computers is two runs, and a machine that is down keeps its own as last read", async () => {
  const { paper } = await page(base([machine("box", listing([run(7)])), machine("far", listing([run(7), run(8, { state: "sealed" })]), DOWN)], listing([run(7)])));
  const { runKey } = await import("node:vm").then(() => loader().namespace("lib/paperApi.ts"));
  const runs = paper.paperRuns.get().runs;
  assert.deepEqual(runs.map(runKey), ["7", "box/7", "far/7", "far/8"]);
  assert.deepEqual(runs.map((r) => r.unread), [undefined, undefined, 1_700_000_000_000, 1_700_000_000_000]);
  assert.equal(paper.paperRuns.get().running, 2, "a run on a machine that does not answer is not counted as running");
  assert.deepEqual(runs.map((r) => paper.runService(r, "offline")), ["offline", "present", "offline", "offline"], "this computer's daemon says nothing of a machine's run");
});

test("this computer's daemon down hides no machine's runs", async () => {
  const { paper } = await page({ ...base([machine("box", listing([run(4)]))]), "GET /api/paper/runs": "PAPER_UNAVAILABLE" });
  assert.deepEqual(paper.paperRuns.get().runs.map((r) => r.machine), ["box"]);
});

test("a place says why it cannot take a start: not answering, another version, no room, an operation of its own", async () => {
  const busy = listing([run(5, { candidate: "ema@2", state: "stopping" })]);
  const { paper } = await page(base([machine("down", listing(), DOWN), machine("old", listing([], { start: undefined })), machine("other", listing([], { start: { ...START, format: "paper-start-v2", version: "1.0.0" } })),
    machine("full", listing([], { memory: { full: "stop a run first" } })), machine("busy", busy), machine("free", listing())]));
  const why = (place) => paper.unreachable(place) ?? paper.startBlocked(paper.listingAt(place), "rsi@3", undefined, place);
  assert.match(why("down"), /down is not answering/);
  assert.match(why("old"), /old runs an earlier version/);
  assert.match(why("other"), /other runs version 1\.0\.0/);
  assert.match(why("full"), /No room for another paper run on full: stop a run first/);
  assert.match(why("busy"), /Paper run 5 on busy · ema@2 is stopping/);
  assert.equal(why("free"), null);
  assert.equal(why(null), null, "another computer's operation holds nothing here");
});

test("a start on a machine goes through this computer, once, and its run is shown there", async () => {
  const started = machine("box", listing([run(4)]));
  const { paper, asked, stages } = await page({ ...base([machine("box", listing())]), "GET /api/paper/remote/box/starts": { run: null, starting: false },
    "POST /api/paper/remote/box/runs": ({ candidate, op_id }) => { assert.equal(candidate, "rsi@3"); assert.match(op_id, /^paper-web:/); return { paper_id: 4, symbols: ["BTCUSDT"] }; },
    "GET /api/exec/machines/box": started });
  assert.equal(await paper.startPaper("rsi@3", { symbols: ["BTCUSDT"] }, "box"), true);
  assert.deepEqual(posts(asked), ["POST /api/paper/remote/box/runs"]);
  assert.deepEqual(stages.map((r) => [r.machine, r.paper_id]), [["box", 4]]);
});

test("a lost answer is looked up, never sent again, and the version starts nowhere else until it is known", async () => {
  const disk = new Map();
  let found = { run: null, starting: true };
  const server = { ...base([machine("box", listing())]), "GET /api/paper/remote/box/starts": () => found, "GET /api/exec/machines/box": machine("box", listing()) };
  const first = await page({ ...server, "GET /api/paper/remote/box/starts": { run: null }, "POST /api/paper/remote/box/runs": "EXEC_RESPONSE_UNKNOWN" }, disk);
  assert.equal(await first.paper.startPaper("rsi@3", { symbols: ["BTCUSDT"] }, "box"), false);
  assert.equal(first.paper.refusal.get().title, "Not known yet whether it started · rsi@3 on box", "not said to have failed");
  assert.deepEqual(first.pending.unconfirmedStarts().map((p) => p.machine), ["box"], "kept: what became of it is not known");
  const { paper, pending, asked } = await page(server, disk);  // the page reloaded
  assert.equal(await paper.startPaper("rsi@3", { symbols: ["BTCUSDT"] }), false, "not here");
  assert.match(paper.refusal.get().message, /Whether rsi@3 started on box is not known yet/);
  assert.equal(await paper.startPaper("rsi@3", { symbols: ["BTCUSDT"] }, "box"), false, "nor there again while it is under way");
  assert.equal(pending.unconfirmedStarts().length, 1);
  found = { run: { paper_id: 4, symbols: ["BTCUSDT"] }, starting: false };
  assert.equal(await paper.startPaper("rsi@3", { symbols: ["BTCUSDT"] }, "box"), true, "the run it became");
  assert.deepEqual(posts(asked), []);
  assert.equal(pending.unconfirmedStarts().length, 0);
});

test("a look-up that fails does not forget the start it asked about", async () => {
  const disk = new Map(), server = { ...base([machine("box", listing())]), "GET /api/exec/machines/box": machine("box", listing()) };
  await (await page({ ...server, "GET /api/paper/remote/box/starts": { run: null }, "POST /api/paper/remote/box/runs": "EXEC_RESPONSE_UNKNOWN" }, disk)).paper.startPaper("rsi@3", {}, "box");
  const { paper, pending } = await page({ ...server, "GET /api/paper/remote/box/starts": "EXEC_REMOTE_UNAVAILABLE" }, disk);
  assert.equal(await paper.startPaper("rsi@3", {}, "box"), false);
  assert.equal(pending.unconfirmedStarts().length, 1);
});

test("stop, resume and delete go to the machine that has the run", async () => {
  const { actions, paper, asked } = await page({ ...base([machine("box", listing([run(7)]))], listing([run(7)])),
    "POST /api/exec/remote/box/paper/runs/7/stop": { state: "stopping" }, "GET /api/exec/machines/box": machine("box", listing([run(7, { state: "stopping" })])) });
  const there = paper.paperRuns.get().runs.find((r) => r.machine === "box");
  await actions.stopPaper(there);
  assert.deepEqual(posts(asked), ["POST /api/exec/remote/box/paper/runs/7/stop"]);
  assert.equal(paper.paperRuns.get().runs.find((r) => !r.machine).state, "running");
});

test("a machine's refusal keeps its code and words", async () => {
  const { actions, paper } = await page({ ...base([machine("box", listing([run(7)]))]), "POST /api/exec/remote/box/paper/runs/7/stop": "EXEC_REMOTE_UNAVAILABLE" });
  await actions.stopPaper(paper.paperRuns.get().runs[0]);
  assert.deepEqual([paper.refusal.get().code, paper.refusal.get().message], ["EXEC_REMOTE_UNAVAILABLE", "EXEC_REMOTE_UNAVAILABLE"]);
});

test("a start whose first look-up failed was never sent, and leaves nothing behind", async () => {
  const { paper, pending, asked } = await page({ ...base([machine("box", listing())]), "GET /api/paper/remote/box/starts": "EXEC_RESPONSE_UNKNOWN" });
  assert.equal(await paper.startPaper("rsi@3", {}, "box"), false);
  assert.equal(paper.refusal.get().title, "Paper run not started · rsi@3 on box");
  assert.deepEqual([posts(asked), pending.unconfirmedStarts()], [[], []]);
});

test("a start on this computer whose answer was lost is looked up while the page stays open", async () => {
  const { paper, pending } = await page({ ...base([machine("box", listing())]), "GET /api/paper/starts": { run: null }, "POST /api/paper/runs": "PAPER_FAILED" });
  paper.paperService.set("present");
  assert.equal(await paper.startPaper("rsi@3", {}), false);
  assert.equal(await paper.startPaper("rsi@3", {}, "box"), false);
  assert.match(paper.refusal.get().message, /started on this computer is not known yet/);
  await paper.refresh(null);
  await new Promise((done) => setImmediate(done));
  assert.equal(pending.unconfirmedStarts().length, 0);
});

test("a linked run is waited for until its own computer has listed its runs", async () => {
  const { links } = await page(base([machine("box", listing([run(9)]))]));
  assert.deepEqual(links[0], [false, true, true], "the machines are read first: this computer's runs are not known yet");
  assert.deepEqual(links.at(-1), [true, true, true]);
  const down = await page(base([machine("box", null, DOWN)]));
  assert.deepEqual(down.links.at(-1), [true, true, true], "a machine that does not answer is not waited for");
  const reading = await page(base([machine("box", null)]));
  assert.deepEqual(reading.links.at(-1), [true, false, true], "a machine not read yet may still have it");
});

test("a changed host key is not called silence", async () => {
  const { paper } = await page(base([machine("box", listing([run(7)]), { code: "EXEC_REMOTE_HOST_KEY", message: "changed" })]));
  assert.match(paper.unreachable("box"), /box shows another host key/);
  assert.match(paper.paperRuns.get().runs[0].away, /another host key/);
});

test("a list asked for before a machine was read or registered does not replace what came after", async () => {
  let release, held = false;
  const old = machine("box", listing()), fresh = machine("box", listing([run(4)]));
  const answers = [old, old, fresh];
  const { fleet } = await page({ ...base([]), "GET /api/exec/machines": () => ({ machines: [answers.length > 1 ? answers.shift() : answers[0]] }), "GET /api/exec/machines/box": fresh });
  const plain = globalThis.fetch;
  globalThis.fetch = async (url, init) => { const answer = await plain(url, init); if (url === "/api/exec/machines" && !held) { held = true; await new Promise((go) => { release = go; }); } return answer; };
  const list = fleet.readMachines();
  while (!release) await new Promise((done) => setImmediate(done));
  await fleet.readMachine("box");
  release();
  await list;
  assert.equal(fleet.machines.get()[0].paper.value.runs.length, 1);
});

test("removing the last machine while this computer's daemon is down leaves none of its runs", async () => {
  const { fleet, paper } = await page({ ...base([machine("box", listing([run(7)]))]), "GET /api/paper/runs": "PAPER_UNAVAILABLE", "POST /api/paper/machines/box/remove": { line: null } });
  assert.equal(paper.paperRuns.get().runs.length, 1);
  await fleet.removeMachine("box", false);
  assert.equal(paper.paperRuns.get(), null);
});

test("while this page's own server does not answer, no machine's runs look current", async () => {
  let down = false;
  const { fleet, paper } = await page({ ...base([]), "GET /api/exec/machines": () => (down ? "PAGE_DOWN" : { machines: [machine("box", listing([run(7)]))] }) });
  const [seen] = paper.paperRuns.get().runs;
  assert.equal(seen.unread, undefined);
  down = true;
  await fleet.readMachines();
  assert.equal(paper.paperRuns.get().runs[0].unread, undefined, "one miss may be a blip");
  await fleet.readMachines();
  assert.match(paper.paperRuns.get().runs[0].away, /this page's own server does not answer/);
  assert.match(paper.unreachable("box"), /cannot be read/);
  down = false;
  await fleet.readMachines();
  assert.equal(paper.unreachable("box"), null);
});

test("a page server started again, which has not read a machine yet, takes nothing away and calls nothing current", async () => {
  let fleet = [machine("box", listing([run(7)]))];
  const { fleet: state, paper } = await page({ ...base([]), "GET /api/exec/machines": () => ({ machines: fleet }) });
  const nothing = { at: null, value: null, error: null };
  fleet = [{ ...machine("box", null), paper: nothing, live: nothing }];
  await state.readMachines();
  assert.match(paper.paperRuns.get().runs[0].away, /being read again/);
  assert.match(paper.unreachable("box"), /box is being read again/);
});

test("a machine's answer older than a list taken meanwhile does not replace it", async () => {
  const at = (when, value) => ({ ...machine("box", value), paper: { at: when, value, error: null } });
  const { fleet } = await page({ ...base([at(200, listing([run(4), run(5)]))]), "GET /api/exec/machines/box": at(100, listing([run(4)])) });
  await fleet.readMachine("box");
  assert.equal(fleet.machines.get()[0].paper.value.runs.length, 2);
});

test("a check that fails just after the page server started again says so, over what this page last read", async () => {
  const { fleet, paper } = await page({ ...base([machine("box", listing([run(4)]))]),
    "GET /api/exec/machines/box": { ...machine("box", null), paper: { at: null, value: null, error: { code: "EXEC_REMOTE_UNAVAILABLE", message: "x" } } } });
  await fleet.readMachine("box");
  assert.equal(fleet.machines.get()[0].paper.value.runs.length, 1);
  assert.match(paper.unreachable("box"), /not answering/);
});

test("a look-up from before a start was sent again does not drop it", async () => {
  let answer, held = true;
  const server = { ...base([]), "GET /api/paper/starts": { run: null }, "POST /api/paper/runs": "PAPER_FAILED" };
  const { paper, pending } = await page(server);
  paper.paperService.set("present");
  await paper.startPaper("rsi@3", {});
  const plain = globalThis.fetch;
  globalThis.fetch = async (url, init) => { const got = await plain(url, init); if (url.includes("/starts") && held) { held = false; await new Promise((go) => { answer = go; }); } return got; };
  await paper.refresh(null);
  while (!answer) await new Promise((done) => setImmediate(done));
  await paper.startPaper("rsi@3", {});
  answer();
  await new Promise((done) => setImmediate(done)); await new Promise((done) => setImmediate(done));
  assert.equal(pending.unconfirmedStarts().length, 1);
});

test("Live's Register a machine is off with its form and needs a Paper daemon", async () => {
  let paper = true, machines = [], reason = "EXEC_REMOTE_UNAVAILABLE", availability = "unavailable"; const dialogs = [], chosen = [], PlaceList = () => null;
  const { LiveRunOn } = await loader({ stubs: {
    "state/machines": { useMachines: () => machines, machinesDialog: { set: (value) => dialogs.push(value) } }, "ui/hooks/useNow": { useNow: () => 0 }, "lib/plane": { remoteLive: () => true },
    "state/liveTrading": { useLiveTrading: () => ({ places: ["tokyo", "osaka"].map((machine) => ({ machine, view: { availability, reason, runs: [] } })) }), liveMachine: { set: (name) => chosen.push(name) } }, "widgets/machines/RunOn": { gibFree: () => "" },
    "state/paper": { usePaperPanel: () => paper }, "widgets/machines/PlaceList": { PlaceList }, "ui/TextButton": { TextButton: "button" },
    "state/liveWorkspace": { useLiveDraft: () => null, useLivePlace: () => ({ machine: "tokyo" }) },
  } }).namespace("widgets/live/LiveRunOn.tsx");
  const register = (disabled) => walk(LiveRunOn({ disabled })).find((node) => node.type === "button")?.props;
  assert.deepEqual([register(true).disabled, register(false).disabled], [true, false]);
  register(false).onClick();
  assert.deepEqual([dialogs, chosen], [[{ page: "register" }], ["tokyo"]], "a second machine leaves the settings on the one they show");
  paper = false;
  assert.equal(register(false), undefined);
  // The machine's line says why it takes no run, as the page no longer does above it; being read is no warning.
  const line = (at = 0) => { const { why, text } = find(LiveRunOn({ disabled: false }), PlaceList).props.places[at]; return [why, text]; };
  machines = [{ name: "tokyo", live: { at: null, value: null, error: { code: reason } }, paper: {} }];
  assert.deepEqual(line(), ["This machine is not answering over SSH. Check that it is on, then refresh.", ""]);
  reason = "LIVE_READING"; machines[0].live.error = null;
  assert.deepEqual(line(), [null, "Reading Live."]);
  reason = "LIVE_RELEASE_UNAVAILABLE"; machines[0].live.value = {};
  availability = "ready"; machines[0].paper = { value: { start: { version: "0.9.11" } } };
  assert.deepEqual(line(), [null, "Version 0.9.11"], "a machine that was read: the page says what it waits for");
  machines.push({ ...machines[0], name: "osaka" });
  assert.match(line(1)[0], /switching to a new release/, "one not chosen says it here, where else would not");
  // The settings keep a notice the line does not say: another's words, or a code it has none for.
  const { toldByLine } = await loader().namespace("model/liveLaunchText.ts"), told = (availability, reason) => toldByLine({ availability, reason });
  assert.deepEqual([told("unavailable", "EXEC_REMOTE_UNAVAILABLE"), told("unavailable", null), told("unavailable", "LIVE_RECORD_UNAVAILABLE"), told("ready", "LIVE_RELEASE_UNAVAILABLE")], [true, true, false, false]);
});

test("one computer is a line with nothing to pick; several are a radio group with the chosen one checked (#7132)", async () => {
  const { PlaceList } = await loader().namespace("widgets/machines/PlaceList.tsx");
  const at = (place, blocked = false) => ({ place, why: blocked ? "Not answering" : null, text: blocked ? "" : "Ready" });
  const html = (places, value) => renderToStaticMarkup(createElement(PlaceList, { places, value, onChange() {}, disabled: false, foot: "Register" }));
  const one = html([at("tokyo", true)], "tokyo");
  assert.doesNotMatch(one, /radio|<input/);
  assert.match(one, /Run on.*tokyo.*role="status" class="text-misses-fg">Not answering.*Register/);
  const three = html([at(null), at("tokyo"), at("osaka", true)], "tokyo");
  assert.equal(three.match(/type="radio"/g).length, 3);
  assert.match(three, /role="radiogroup"/);
  assert.match(three, /checked=""[^>]*\/><span[^>]*>tokyo/);
  assert.equal(three.match(/checked=""/g).length, 1);
  assert.equal(three.match(/role="status"/g).length, 1, "only the chosen one's reason is announced");
});
