// Stop, resume and delete of a Paper run: each asks the server for its action, holds the run busy meanwhile, then
// says so and reads the listing again, or shows the refusal; each ignores a second click while one runs, and a stop
// ignores a run the listing already shows stopping.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader, namespace as real } from "./load.mjs";

globalThis.window ??= { setTimeout: () => 0 };

async function load(refused = null) {
  const asked = [];
  let listing = { runs: [], running: 0, memory: null, starting: [] };
  const { namespace } = loader({ stubs: { "state/editors": { locate() {}, openSource() {} }, "state/selection": { isKnown: (id) => id === "rsi@3" }, "lib/clipboard": { copyText() {} },
    "ui/ContextMenu": { Menu: () => null, MenuItem: () => null, MenuSeparator: () => null }, "state/timeZone": { useTimeZone: () => "UTC" },
    "icons/Icon": { Icon: () => null }, "ui/Tip": { Tip: ({ children }) => children },
    // A server render reads each atom as it stands.
    "state/atom": { atom: (initial) => { let value = initial; const heard = []; return { get: () => value, set: (next) => { value = next; heard.forEach((l) => l()); }, subscribe: (l) => heard.push(l) }; }, useAtom: (a) => a.get() }, "state/phone": { phoneNow: () => false, usePhone: () => false, openRun() {} }, "state/stage": { chooseRun() {}, pickWanted() {} },
    "state/shell": { showRunsPage() {} }, "state/session": { sessionRequired: { set() {} } }, "lib/paperApi": { ...await real("lib/paperApi.ts"),
    async paperApi(path) {
      if (path.startsWith("/starts")) return { run: null };
      asked.push([path, "GET", []]);
      return listing;
    },
    async runApi(key, action, init) {
      const path = `/runs/${key}${action}`;
      const busy = [paper.stopping, paper.resuming, paper.deleting].map((a) => [...a.get()]);
      asked.push([path, init?.method ?? "GET", busy]);
      if (path === refused) throw new Error("no");
      return { runs: [] };
    },
  } } });
  const paper = { ...await namespace("state/paper.ts"), ...await namespace("state/paperRunActions.ts") };
  const list = (next) => { listing = next; return paper.refresh(null); };
  return { paper, asked, list, tile: await namespace("widgets/runs/RunTile.tsx") };
}
const run = { paper_id: 7, candidate: "rsi@3" };

test("each action asks for its own path with the run held busy, then says so and reads the listing", async () => {
  for (const [action, busy, said] of [["stop", 0, /^Paper stopping · rsi@3/], ["resume", 1, /^Resume requested · run 7/],
    ["delete", 2, /^Paper run deleted · rsi@3 · run 7/]]) {
    const { paper, asked } = await paper_(action);
    assert.deepEqual(asked.map(([path, method]) => [path, method]), [[`/runs/7/${action}`, "POST"], ["/runs", "GET"]]);
    assert.deepEqual(asked[0][2][busy], ["7"]);
    assert.match(paper.notice.get().text, said);
    assert.deepEqual([paper.stopping, paper.resuming, paper.deleting].map((a) => a.get().size), [0, 0, 0]);
    assert.equal(paper.refusal.get(), null);
  }
});

test("a refused action shows its own refusal, reads no listing and frees the run", async () => {
  for (const [action, title] of [["stop", "Paper run not stopped · rsi@3"], ["resume", "Paper run not resumed · run 7"],
    ["delete", "Paper run not deleted · rsi@3"]]) {
    const { paper, asked } = await paper_(action, `/runs/7/${action}`);
    assert.equal(asked.length, 1);
    assert.equal(paper.refusal.get().title, title);
    assert.deepEqual([paper.stopping, paper.resuming, paper.deleting].map((a) => a.get().size), [0, 0, 0]);
  }
});

test("a second stop, resume or delete while one runs asks nothing", async () => {
  for (const [action, busy] of [["stop", "stopping"], ["resume", "resuming"], ["delete", "deleting"]]) {
    const { paper, asked } = await load();
    paper[busy].set(new Set(["7"]));
    await paper[`${action}Paper`](run);
    assert.equal(asked.length, 0);
  }
});

test("a stop is held busy from the click, before the server answers, and a run listed stopping is not asked again", async () => {
  const { paper, asked } = await load();
  const sent = paper.stopPaper(run);
  assert.deepEqual([...paper.stopping.get()], ["7"], "busy in the same frame as the click");
  await paper.stopPaper(run);
  await sent;
  assert.equal(asked.filter(([path]) => path === "/runs/7/stop").length, 1);
  await paper.stopPaper({ ...run, state: "stopping" });
  assert.equal(asked.filter(([path]) => path === "/runs/7/stop").length, 1);
});

async function paper_(action, refused) {
  const loaded = await load(refused);
  await loaded.paper[`${action}Paper`](run);
  return loaded;
}

test("the run's Stop says Stopping… and is off from the click, and while the listing shows it stopping", async () => {
  const { paper, tile } = await load();
  const live = { ...run, state: "running", symbols: [], recovery: null };
  const stop = () => renderToStaticMarkup(createElement(tile.RunButton, { run: live }));
  assert.match(stop(), /<button[^>]*>.*Stop<\/button>/s);
  paper.stopping.set(new Set(["7"]));
  assert.match(stop(), /<button[^>]*disabled=""[^>]*>.*Stopping…<\/button>/s);
  paper.stopping.set(new Set());
  live.state = "stopping";
  assert.match(stop(), /<button[^>]*disabled=""[^>]*>.*Stopping…<\/button>/s);
});

test("while another lifecycle operation holds the lock, a tile's Run again is off saying why, and a start is refused at once", async () => {
  const { paper, tile, asked, list } = await load();
  const sealed = { ...run, paper_id: 3, state: "sealed", symbols: [], seal: { started_ns: 1 } };
  const again = () => renderToStaticMarkup(createElement(tile.RunButton, { run: sealed }));
  const listed = (runs, starting = []) => list({ runs: [sealed, ...runs], running: 0, memory: null, starting });
  await listed([]);
  assert.doesNotMatch(again(), /aria-disabled="true"/);
  for (const [runs, starting, resumes, said] of [
    [[{ ...run, state: "stopping", symbols: [] }], [], [], /^Paper run 7 · rsi@3 is stopping and sealing/],
    [[{ ...run, state: "unsealed", symbols: [] }], [], ["7"], /^Paper run 7 · rsi@3 is resuming/],
    [[], ["ema@2"], [], /^ema@2 is being started/]]) {
    await listed(runs, starting);
    paper.resuming.set(new Set(resumes));
    assert.match(again(), /aria-disabled="true"/);
    assert.match(paper.startBlocked(paper.paperRuns.get(), "rsi@3"), said);
  }
  paper.resuming.set(new Set());
  await listed([]);
  paper.starting.set(new Map([["ema@2", 0]]));  // this page's own start of another version
  assert.match(paper.startBlocked(paper.paperRuns.get(), "rsi@3"), /^ema@2 is being started/);
  assert.equal(paper.startBlocked(paper.paperRuns.get(), "ema@2"), null, "its own start is shown by its own button");
  paper.starting.set(new Map());
  await listed([{ ...run, state: "stopping", symbols: [] }]);
  const { lifecycleBusy } = await loader().namespace("model/paperLifecycle.ts"), inFlight = { starts: paper.starting.get(), stops: paper.stopping.get(), resumes: paper.resuming.get() };
  // Resume and Delete take the same lock: off, saying which run holds it, but not for the run's own state.
  const resumable = { ...run, paper_id: 5, state: "ended", symbols: [], recovery: null };
  assert.match(renderToStaticMarkup(createElement(tile.RunButton, { run: resumable })), /aria-disabled="true"[^>]*>.*Resume/s);
  assert.match(lifecycleBusy(paper.paperRuns.get(), "Resume", { run: "5" }, inFlight, null), /^Paper run 7 · rsi@3 is stopping and sealing; Resume opens once it is sealed/);
  assert.match(renderToStaticMarkup(createElement(tile.DeleteButton, { run: sealed })), /aria-disabled="true"/);
  assert.equal(lifecycleBusy(paper.paperRuns.get(), "Resume", { run: "7" }, inFlight, null), null, "a run is not held by itself");
  // A start's preparation has a lock of its own (paper/recovery.py PREPARING): it holds up another start, and nothing else.
  const preparing = { ...paper.paperRuns.get(), runs: [], starting: ["ema@2"] }, here = { ...inFlight, starts: new Map([["ema@3", 0]]) };
  for (const action of ["Resume", "Delete"]) assert.equal(lifecycleBusy(preparing, action, { run: "5" }, here, null), null);
  assert.match(lifecycleBusy(preparing, "Start", { candidate: "rsi@3" }, inFlight, null), /^ema@2 is being started/);
  const items = (node) => !node || typeof node !== "object" ? [] : Array.isArray(node) ? node.flatMap(items) : [node, ...items(node.props?.children)];
  const menu = (r) => Object.fromEntries(items(tile.RunMenu({ run: r, children: null }).props.items)
    .filter((item) => item.props?.label).map((item) => [item.props.label, item.props.disabled === true]));
  assert.equal(menu(resumable)["Resume this run"], true, "the right-click menu is off as the tile is");
  assert.equal(menu(sealed)["Delete run…"], true);
  const locatable = (candidate) => !menu({ ...sealed, candidate })["Locate version in graph"];
  assert.deepEqual([sealed.candidate, "other@1", null].map(locatable), [true, false, false], "only a version the line drawn holds");
  // aria-disabled only greys a button: its click is what must send nothing.
  const resume = items(tile.RunButton({ run: resumable })).find((node) => node.props?.children === "Resume");
  resume.props.onClick({ stopPropagation() {} });
  assert.equal(asked.filter(([path]) => path === "/runs/5/resume").length, 0, "the off Resume asks nothing");
  assert.equal(await paper.startPaper("carry@39", { symbols: ["BTCUSDT"] }), false);
  assert.equal(asked.filter(([path, method]) => path === "/runs" && method === "POST").length, 0, "no start waits on the lock");
  assert.equal(paper.refusal.get().code, "PAPER_LIFECYCLE_BUSY");
});
