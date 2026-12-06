// "Run paper" starts once however it is asked: Cmd/Ctrl+Enter while a start is in flight is ignored as the
// disabled Start button is, so the dialog keeps saying Starting… until that start settles.
import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { namespace } from "./load.mjs";

const part = ({ children }) => children;
const parts = { Root: part, Portal: part, Overlay: () => null, Content: part, Title: part, Description: part, Close: part, Cancel: part, Action: part };

test("a second Cmd+Enter during a start sends nothing and keeps the dialog busy", async () => {
  const slots = [];
  let cursor = 0;
  const hooks = { ...React,
    useState(initial) { const at = cursor++; if (!(at in slots)) slots[at] = initial; return [slots[at], (value) => { slots[at] = value; }]; },
    useEffect() {},
  };
  const starts = [];
  let settle;
  const { PaperDialogs } = await namespace("widgets/paper/PaperDialogs.tsx", { stubs: {
    react: hooks,
    "radix-ui": { Dialog: parts, AlertDialog: parts },
    "state/atom": { useAtom: (a) => a.value },
    "state/phone": { phoneNow: () => false },
    // As state/paper.ts answers: the in-flight candidate's second start is refused at once.
    "state/paper": { startDialog: { value: "rsi@3", set() {} }, stopDialog: { value: null }, deleteDialog: { value: null }, useStartBlocked: () => null, useLifecycleBusy: () => null, refusal: { get: () => null, set() {} },
      usePaperRuns: () => ({ runs: [], running: 0, memory: null, starting: [] }),
      deletePaper() {}, startDefaults: () => new Promise(() => {}), stopPaper() {}, useStarting: () => false,
      startPaper: (...args) => { starts.push(args); return starts.length > 1 ? Promise.resolve(false) : new Promise((resolve) => { settle = resolve; }); } },
    "icons/Icon": { Icon: () => null },
  } });
  const walk = (node) => !node || typeof node !== "object" ? [] : Array.isArray(node) ? node.flatMap(walk) : [node, ...walk(node.props?.children)];
  const dialog = () => {
    cursor = 0;
    const outer = walk(PaperDialogs()).find((node) => node.type?.name === "StartDialog");
    cursor = 100;  // StartDialog's own state, apart from PaperDialogs'
    return walk(outer.type(outer.props));
  };
  const content = () => dialog().find((node) => typeof node.props?.onKeyDown === "function");
  const start = () => dialog().find((node) => node.type?.name === "FormButton" && node.props.primary);
  const enter = { key: "Enter", metaKey: true, ctrlKey: false };
  dialog().find((node) => node.type?.name === "Checkbox").props.onChange({ target: { checked: true } });
  content().props.onKeyDown(enter);
  assert.equal(start().props.children, "Starting…");
  content().props.onKeyDown(enter);
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(starts.length, 1, "the second Cmd+Enter is not a second start");
  assert.equal(start().props.children, "Starting…", "the first start is still in flight");
  assert.equal(start().props.disabled, true);
  settle(true);
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(start().props.children, "Start");
});
