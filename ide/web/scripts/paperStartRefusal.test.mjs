// "Run paper" says why it cannot start inside the dialog: Start waits while the paper memory has no room or another run
// is still stopping and sealing (its start could only wait on that run's lifecycle lock and be refused), and comes back
// once the listing says otherwise; a paper refusal is shown in the modal, not over the page where the modal would cover
// it until the dialog closes.
import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { namespace } from "./load.mjs";

const part = ({ children }) => children;
const parts = { Root: part, Portal: part, Overlay: () => null, Content: part, Title: part, Description: part, Close: part, Cancel: part, Action: part };
const walk = (node) => !node || typeof node !== "object" ? [] : Array.isArray(node) ? node.flatMap(walk) : [node, ...walk(node.props?.children)];
const text = (nodes) => nodes.flatMap((n) => [n.props?.children].flat()).filter((c) => typeof c === "string").join(" ");
const settled = () => new Promise((resolve) => setImmediate(resolve));

async function dialog({ memory = null, startPaper = () => Promise.resolve(false) } = {}) {
  const paper = await namespace("state/paper.ts", { stubs: { "state/phone": { openRun() {}, phoneNow: () => false },
    "state/shell": { showRunsPage() {} }, "state/stage": { chooseRun() {}, pickWanted() {} }, "state/session": { sessionRequired: { set() {} } } } });
  const listing = { runs: [], running: 0, memory, starting: [] };
  const slots = [];
  let cursor = 0;
  const hooks = { ...React,
    useState(initial) { const at = cursor++; if (!(at in slots)) slots[at] = initial; return [slots[at], (value) => { slots[at] = value; }]; },
    useEffect(effect) { effect(); },
  };
  let refused = null;
  const refusal = { get value() { return refused; }, get: () => refused, set: (value) => { refused = value; } };
  const { PaperDialogs } = await namespace("widgets/paper/PaperDialogs.tsx", { stubs: {
    react: hooks,
    "radix-ui": { Dialog: parts, AlertDialog: parts },
    "state/atom": { useAtom: (a) => a.value },
    "state/phone": { phoneNow: () => false },
    "state/paper": { startDialog: { value: "rsi@3", set() {} }, stopDialog: { value: null }, deleteDialog: { value: null },
      useStartBlocked: (candidate) => paper.startBlocked(listing, candidate), useLifecycleBusy: () => null, usePaperRuns: () => listing, refusal,
      deletePaper() {}, startDefaults: () => new Promise(() => {}), stopPaper() {}, useStarting: () => false,
      startPaper: (...args) => startPaper(refusal, ...args) },
    "icons/Icon": { Icon: () => null },
  } });
  const render = () => {
    cursor = 0;
    const outer = walk(PaperDialogs()).find((node) => node.type?.name === "StartDialog");
    cursor = 100;
    return walk(outer.type(outer.props));
  };
  render().find((node) => node.type?.name === "Checkbox").props.onChange({ target: { checked: true } });
  return { render, refusal, listing, stopping: paper.stopping, start: () => render().find((node) => node.type?.name === "FormButton" && node.props.primary) };
}

test("Start waits while a start could only be refused, says why, and comes back by itself", async () => {
  const run = (paper_id, state, extra = {}) => ({ paper_id, candidate: "carry@39", symbols: ["BTCUSDT"], state, ...extra });
  const { render, listing, stopping, start } = await dialog({ memory: { full: "running and paused runs reserve 900 of the 900 MiB paper budget; stop a run first" } });
  const waits = (said) => { assert.equal(start().props.disabled, true); assert.match(text(render()), said); };
  waits(/No room for another paper run: .*stop a run first/);
  listing.memory = null;
  listing.runs = [run(7, "stopping")];
  waits(/Paper run 7 · carry@39 is stopping and sealing; Start opens once it is sealed/);
  listing.runs = [run(7, "running")];
  stopping.set(new Set([7]));  // asked from this page, before the listing shows it
  waits(/Paper run 7 · carry@39 is stopping and sealing/);
  stopping.set(new Set());
  listing.runs = [run(7, "ended")];
  waits(/Paper run 7 · carry@39 has ended and is being sealed or resumed/);
  // A refused recovery holds the lock only briefly each tick: it waits on the user, not Start.
  listing.runs = [run(7, "ended", { recovery: { code: "PAPER_RESUME_REFUSED", message: "no checkpoint" } })];
  assert.equal(start().props.disabled, false);
  listing.runs = [run(7, "sealed")];
  assert.equal(start().props.disabled, false, "sealed: Start is offered again without reopening the dialog");
});

test("a refused start is shown in the dialog with its next steps and taken off the page, and can be started again", async () => {
  const { render, start, refusal } = await dialog({ startPaper: (refusal) => {
    refusal.set({ title: "Paper run not started · rsi@3", code: "PAPER_NOT_IN_UNIVERSE", message: "XYZUSDT is not a member",
      next: ["Name only current members with --symbols, or take them all with --universe pool."] });
    return Promise.resolve(false);
  } });
  start().props.onClick();
  await settled();
  render();
  const nodes = render();
  assert.equal(refusal.get(), null, "nothing left over the page behind the modal");
  assert.match(text(nodes), /Paper run not started · rsi@3/);
  assert.match(text(nodes), /XYZUSDT is not a member/);
  assert.match(text(nodes), /PAPER_NOT_IN_UNIVERSE/);
  assert.deepEqual(nodes.find((node) => node.type?.name === "NextSteps")?.props.steps,
    ["Name only current members with --symbols, or take them all with --universe pool."]);
  assert.equal(start().props.disabled, false, "the contracts can be changed and started again");
});

test("another paper action's refusal while the dialog is open is shown in it, under that action's title", async () => {
  const { render, refusal } = await dialog();
  refusal.set({ title: "Paper run not stopped · ema@2", code: "PAPER_FAILED", message: "the daemon did not answer" });
  render();
  const nodes = render();
  assert.equal(refusal.get(), null);
  assert.match(text(nodes), /Paper run not stopped · ema@2/);
});

