// The phone's Stop sheet starts over each time it opens: after a refused stop, Request stop… again offers Hold to stop,
// and the new attempt follows only the request it sends, not the refusal before it.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

// A one-component hook runner: state slots kept by call order across renders, as React keeps them.
function hooks() {
  let slots = [], at = 0, dirty = false;
  const useState = (initial) => {
    const i = at++;
    if (!(i in slots)) slots[i] = typeof initial === "function" ? initial() : initial;
    return [slots[i], (next) => { slots[i] = typeof next === "function" ? next(slots[i]) : next; dirty = true; }];
  };
  const render = (component, props) => {
    let tree;
    do { dirty = false; at = 0; tree = component(props); } while (dirty);
    return tree;
  };
  return { useState, render };
}

const find = (node, type) => {
  if (!node || typeof node !== "object") return null;
  if (Array.isArray(node)) { for (const n of node) { const hit = find(n, type); if (hit) return hit; } return null; }
  if (node.type === type) return node;
  return find(node.props?.children, type);
};
const text = (node) => !node || typeof node === "boolean" ? "" : typeof node !== "object" ? String(node)
  : Array.isArray(node) ? node.map(text).join("") : text(node.props?.children);

async function sheet(view) {
  const { useState, render } = hooks(), sent = [];
  const Sheet = () => null, HoldButton = () => null;
  const { StopSheet } = await loader({ stubs: {
    react: { useState },
    "ui/Sheet": { Sheet }, "ui/HoldButton": { HoldButton }, "ui/chat/Field": { FormButton: () => null },
    "widgets/live/LiveActionState": { useLiveAction: () => ({ busy: false, failed: false, submit: (f) => f() }), LiveActionFailure: () => null },
    "widgets/live/LiveStop": { StopEffects: () => null }, "icons/Icon": { Icon: () => null }, "lib/paperApi": { fixed: String },
    "model/runSnapshot": { liveSnapshot: () => ({ held: [], entries: [], status: { word: "Running" } }) },
    "state/liveTrading": { useLiveTrading: () => ({ view, actions: { stop: (id) => sent.push(id) } }) },
    "state/market": { useSnapshot: () => null }, "shell/phone/RunCards": { Version: ({ name }) => name },
  } }).namespace("shell/phone/StopSheet.tsx");
  const run = { id: "r1", candidate: "a@1", ended: false };
  const show = (open) => { const { props } = render(StopSheet, { run, open, onClose() {} }); return { title: props.title, hold: find(props.children, HoldButton), text: text(props.children) }; };
  return { show, sent };
}

const stop = (id, outcome) => ({ request_id: id, action: "stop", target: { run_id: "r1" }, outcome });

test("after a refused stop, opening the sheet again offers Hold to stop", async () => {
  const view = { requests: [] }, { show, sent } = await sheet(view);
  show(true).hold.props.onHeld();
  assert.deepEqual(sent, ["r1"]);
  view.requests = [stop("q1", "refused")];
  assert.match(show(true).text, /Stop refused by Live/);
  show(false);
  const again = show(true);
  assert.equal(again.title, "Stop this Live run?");
  assert.ok(again.hold, "Hold to stop is offered again");
});

test("a new attempt follows its own request, not the refusal before it", async () => {
  const view = { requests: [stop("q1", "refused")] }, { show } = await sheet(view);
  show(true).hold.props.onHeld();
  const pending = show(true).text;
  assert.match(pending, /Stop requested/);
  assert.doesNotMatch(pending, /refused/);
  view.requests = [stop("q1", "refused"), stop("q2", "effect_recorded")];
  assert.match(show(true).text, /Stop requested/);
});
