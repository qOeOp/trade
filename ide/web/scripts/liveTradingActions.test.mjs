import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { namespace } from "./load.mjs";

// Render the actual action component with deterministic hook scheduling. DOM styling/portals are
// outside this unit test; its real event handlers and useLiveAction pending refs are exercised.
async function component(name, fixtures = {}, all = false) {
  const slots = [];
  let cursor = 0;
  const hooks = { ...React,
    useState(initial) { const at = cursor++; if (!(at in slots)) slots[at] = initial; return [slots[at], (value) => { slots[at] = value; }]; },
    useRef(initial) { const at = cursor++; if (!(at in slots)) slots[at] = { current: initial }; return slots[at]; },
    useEffect() {},
  };
  const exports = await namespace(`widgets/live/${name}.tsx`, { stubs: {
    "icons/Icon": { Icon: () => null },
    "ui/InfoTip": { InfoTip: () => null },
    "ui/IconButton": { IconButton: function IconButton() { return null; } },
    "state/market": { useSnapshot: () => null },
    ...fixtures,
    react: hooks,
    "radix-ui": { Dialog: Object.fromEntries(["Root", "Portal", "Overlay", "Content", "Title", "Description", "Close"].map((key) => [key, `Dialog${key}`])), Collapsible: {} },
  } });
  if (all) return { ...exports, reset: () => { cursor = 0; } };
  return (props) => { cursor = 0; return exports[name](props); };
}
// StopButtons holds no hooks, so it is expanded in place to reach its buttons.
const descendants = (node) => !node || typeof node !== "object" ? [] : Array.isArray(node) ? node.flatMap(descendants)
  : node.type?.name === "StopButtons" ? [node, ...descendants(node.type(node.props))]
  : [node, ...descendants(node.props?.children), ...descendants(node.props?.footer)];
const control = (tree, label) => descendants(tree).find((node) => ["FormButton", "TextButton"].includes(node.type?.name) && node.props.children === label);

test("a stop is sent only on its confirming second click", async () => {
  const exports = await component("LiveStop", {}, true);
  const render = (props) => { exports.reset(); return exports.StopButtons({ stop: exports.useStopRequest(props.run, props.actions) }); };
  const realNow = Date.now;
  let now = 1_000_000;
  Date.now = () => now;
  try {
    let releaseStop, stops = 0;
    const props = { run: { id: "run-review", candidate: "fixture" }, actions: {
      stop: (id) => { stops++; assert.equal(id, "run-review"); return new Promise((resolve) => { releaseStop = resolve; }); },
    } };
    const tree = render(props);
    assert.equal(control(tree, "Request stop…").props.disabled, false);
    control(tree, "Request stop…").props.onClick();
    assert.equal(stops, 0, "the first click only arms the stop");
    const armed = render(props), buttons = descendants(armed).filter((n) => ["FormButton", "TextButton"].includes(n.type?.name)).map((n) => n.props.children);
    assert.ok(buttons.indexOf("Confirm stop") < buttons.indexOf("Cancel"), "Cancel, not Confirm stop, takes the place of Request stop…");
    control(armed, "Cancel").props.onClick();
    assert.ok(control(render(props), "Request stop…"), "Cancel disarms it, sending nothing");
    assert.equal(stops, 0);
    // A double click on Request stop…: its second click lands 120 ms after the first and sends nothing.
    control(render(props), "Request stop…").props.onClick();
    now += 120;
    control(render(props), "Confirm stop").props.onClick();
    assert.equal(stops, 0, "a click within 500 ms of arming is not a confirmation");
    now += 600;
    const confirm = control(render(props), "Confirm stop");
    confirm.props.onClick(); confirm.props.onClick();
    assert.equal(stops, 1);
    assert.equal(control(render(props), "Submitting stop…").props.disabled, true);
    releaseStop();
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(control(render(props), "Request stop…").props.disabled, false);
  } finally { Date.now = realNow; }
});

test("a run whose stop Live has recorded says Stopping… and cannot be asked again", async () => {
  const exports = await component("LiveStop", {}, true);
  exports.reset();
  const tree = exports.StopButtons({ stop: exports.useStopRequest({ id: "run-review", candidate: "fixture", stopRequested: true }, { stop: () => {} }) });
  assert.equal(control(tree, "Stopping…").props.disabled, true);
});

test("copy sends the complete selected identity to the clipboard helper", async () => {
  const copied = [];
  const render = await component("LiveRunIdentity", { "lib/clipboard": { copyText: async (text) => { copied.push(text); return true; } } });
  const props = { run: { id: "web-0123456789abcdef012", host: [] } };
  // The ID and its copy icon are LiveRunId's, a child the identity row renders.
  const id = (props) => { const node = descendants(render(props)).find((item) => item.type?.name === "LiveRunId"); return node.type(node.props); };
  const icon = (tree, label) => descendants(tree).find((node) => node.type?.name === "IconButton" && node.props.label === label);
  icon(id(props), "Copy run ID").props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(copied, [props.run.id]);
  assert.ok(icon(id(props), "Copied"));
  assert.ok(icon(id({ run: { ...props.run, id: "another-run" } }), "Copy run ID"));
});
