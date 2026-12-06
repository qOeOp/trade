// The phone's Stop sheet starts over each time it opens: after a refused stop, Request stop… again offers Hold to stop,
// one on its way or without a reply shows its progress, and a stop Live has recorded is not asked again.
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

async function sheet(view, run = { id: "r1", candidate: "a@1", ended: false }) {
  const { useState, render } = hooks(), sent = [], action = { busy: false, failed: false, submit: (f) => f() };
  const Sheet = () => null, HoldButton = () => null;
  const { StopSheet } = await loader({ stubs: {
    react: { useState },
    "ui/Sheet": { Sheet }, "ui/HoldButton": { HoldButton }, "ui/chat/Field": { FormButton: () => null },
    "widgets/live/LiveActionState": { useLiveAction: () => action, LiveActionFailure: () => null },
    "widgets/live/LiveStop": { StopEffects: () => null }, "icons/Icon": { Icon: () => null }, "lib/paperApi": { fixed: String },
    "model/runSnapshot": { liveSnapshot: () => ({ held: [], entries: [], status: { word: "Running" } }) },
    "state/liveTrading": { useLiveTrading: () => ({ view, actions: { stop: (id) => {
      // As the client does, the new request is published as sending before the call returns.
      sent.push(id); view.requests = [...view.requests, stop(`q${view.requests.length + 1}`, "sending")];
    } } }) },
    "state/market": { useSnapshot: () => null }, "shell/phone/RunCards": { Version: ({ name }) => name },
  } }).namespace("shell/phone/StopSheet.tsx");
  const show = (open) => { const { props } = render(StopSheet, { run, open, onClose() {} }); return { title: props.title, hold: find(props.children, HoldButton), text: text(props.children) }; };
  return { show, sent, action };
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

test("a stop still on its way shows its progress when the sheet reopens", async () => {
  const { show, action } = await sheet({ requests: [] });
  show(true).hold.props.onHeld();
  action.busy = true;
  show(false);
  assert.equal(show(true).title, "Stopping the Live run");
});

test("a stop without a reply keeps Send again when the sheet reopens", async () => {
  const view = { requests: [] }, { show } = await sheet(view);
  show(true).hold.props.onHeld();
  view.requests = [stop("q1", "no_reply")];
  show(false);
  const again = show(true);
  assert.equal(again.title, "Stopping the Live run");
  assert.match(again.text, /No reply received/);
});

test("a stop Live has recorded is not offered again", async () => {
  const { show } = await sheet({ requests: [] }, { id: "r1", candidate: "a@1", ended: false, stopRequested: true });
  assert.equal(show(true).hold.props.disabled, true);
});
