// "Run paper" says why it cannot start inside the dialog: Start waits while the paper memory has no room, and a
// refused start is shown in the modal with its next steps, not over the page where the modal would cover it.
import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { namespace } from "./load.mjs";

const part = ({ children }) => children;
const parts = { Root: part, Portal: part, Overlay: () => null, Content: part, Title: part, Description: part, Close: part, Cancel: part, Action: part };
const walk = (node) => !node || typeof node !== "object" ? [] : Array.isArray(node) ? node.flatMap(walk) : [node, ...walk(node.props?.children)];
const text = (nodes) => nodes.flatMap((n) => [n.props?.children].flat()).filter((c) => typeof c === "string").join(" ");

async function dialog({ memory, startPaper }) {
  const slots = [];
  let cursor = 0;
  const hooks = { ...React,
    useState(initial) { const at = cursor++; if (!(at in slots)) slots[at] = initial; return [slots[at], (value) => { slots[at] = value; }]; },
    useEffect() {},
  };
  let refused = null;
  const refusal = { get: () => refused, set: (value) => { refused = value; } };
  const { PaperDialogs } = await namespace("widgets/paper/PaperDialogs.tsx", { stubs: {
    react: hooks,
    "radix-ui": { Dialog: parts, AlertDialog: parts },
    "state/atom": { useAtom: (a) => a.value },
    "state/phone": { phoneNow: () => false },
    "state/paper": { startDialog: { value: "rsi@3", set() {} }, stopDialog: { value: null }, deleteDialog: { value: null },
      usePaperRuns: () => ({ runs: [], running: 0, memory, starting: [] }), refusal,
      full: (listing) => listing?.memory?.full ? `No room for another paper run: ${listing.memory.full}` : null,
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
  return { render, refusal, start: () => render().find((node) => node.type?.name === "FormButton" && node.props.primary) };
}

test("Start waits while the paper memory has no room, and the dialog says why", async () => {
  const starts = [];
  const { render, start } = await dialog({ memory: { full: "running and paused runs reserve 900 of the 900 MiB paper budget; stop a run first" },
    startPaper: (_, ...args) => { starts.push(args); return Promise.resolve(false); } });
  assert.equal(start().props.disabled, true);
  assert.match(text(render()), /No room for another paper run: .*stop a run first/);
});

test("a refused start is shown in the dialog with its next steps, and taken off the page", async () => {
  const { render, start, refusal } = await dialog({ memory: null, startPaper: (refusal) => {
    refusal.set({ title: "Paper run not started · rsi@3", code: "PAPER_NOT_IN_UNIVERSE", message: "XYZUSDT is not a member",
      next: ["Name only current members with `--symbols`."] });
    return Promise.resolve(false);
  } });
  start().props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  const nodes = render();
  assert.equal(refusal.get(), null, "nothing left over the page behind the modal");
  assert.match(text(nodes), /XYZUSDT is not a member/);
  assert.match(text(nodes), /PAPER_NOT_IN_UNIVERSE/);
  const steps = nodes.find((node) => node.type?.name === "NextSteps");
  assert.deepEqual(steps?.props.steps, ["Name only current members with `--symbols`."]);
  assert.equal(start().props.disabled, false, "the contracts can be changed and started again");
});
