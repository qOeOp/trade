// The phone's Live Stop acts on a 1.5 s hold. A key hold whose key-up goes elsewhere (focus left the button, or the
// button was disabled mid-hold) must not still fire the irreversible stop (#4256, #4699).
import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { loader } from "./load.mjs";

// One component instance at a time: state and refs keep their slots across renders, an effect runs when its
// dependencies change, and frames run only when the test advances the clock.
let slots = [], at = 0, frames = new Map(), nextFrame = 1, clock = 0;
const react = { ...React,
  useState: (v) => { const i = at++; if (!(i in slots)) slots[i] = { value: v }; const s = slots[i]; return [s.value, (n) => { s.value = n; }]; },
  useRef: (v) => { const i = at++; if (!(i in slots)) slots[i] = { current: v }; return slots[i]; },
  useEffect: (f, deps) => {
    const i = at++, was = slots[i];
    if (was && deps && deps.every((d, k) => Object.is(d, was.deps[k]))) return;
    if (was?.cleanup) was.cleanup();
    slots[i] = { deps, cleanup: f() };
  },
};
Object.assign(globalThis, {
  requestAnimationFrame: (f) => { frames.set(nextFrame, f); return nextFrame++; },
  cancelAnimationFrame: (id) => { frames.delete(id); },
});
Object.defineProperty(globalThis, "performance", { value: { now: () => clock }, configurable: true });
const { HoldButton } = await loader({ stubs: { react, "theme/roles": { wash: () => "" } } }).namespace("ui/HoldButton.tsx");

const mount = () => { slots = []; frames = new Map(); clock = 0; };
const render = (props) => { at = 0; return HoldButton({ children: "Hold to stop", ...props }); };
// Runs the frames due over `ms`, a frame every 16 ms.
const hold = (ms) => { for (const end = clock + ms; clock < end;) { clock += 16; const due = [...frames.values()]; frames.clear(); due.forEach((f) => f()); } };
const enter = { key: "Enter", repeat: false, preventDefault() {} };

test("a key hold that lasts 1.5 s stops the run", () => {
  mount();
  let held = 0;
  render({ onHeld: () => held++ }).props.onKeyDown(enter);
  hold(1600);
  assert.equal(held, 1);
});

test("focus leaving the button mid-hold cancels the stop", () => {
  mount();
  let held = 0;
  const button = render({ onHeld: () => held++ });
  button.props.onKeyDown(enter);
  hold(500);
  button.props.onBlur();
  hold(2000);
  assert.equal(held, 0);
});

test("the button disabled mid-hold cancels the stop", () => {
  mount();
  let held = 0;
  const onHeld = () => held++;
  render({ onHeld }).props.onKeyDown(enter);
  hold(500);
  render({ onHeld, disabled: true });
  hold(2000);
  assert.equal(held, 0);
});

test("the button keeps the action as its name and reads the hold hint after it", () => {
  mount();
  const button = render({ onHeld() {} });
  assert.equal(button.props["aria-label"], undefined);
  const text = button.props.children.filter((c) => typeof c?.props?.children === "string").map((c) => c.props.children);
  assert.deepEqual(text, ["Hold to stop", ", hold for 1.5 seconds to confirm"]);
});

test("a pointer hold that lasts 1.5 s stops the run", () => {
  mount();
  let held = 0;
  render({ onHeld: () => held++ }).props.onPointerDown({ pointerId: 1 });
  hold(1600);
  assert.equal(held, 1);
});

for (const [what, end] of [["letting go", "onPointerUp"], ["moving off the button", "onPointerLeave"],
  ["the browser taking the pointer", "onPointerCancel"], ["releasing the key", "onKeyUp"]]) {
  test(`${what} mid-hold cancels the stop`, () => {
    mount();
    let held = 0;
    const button = render({ onHeld: () => held++ });
    if (end === "onKeyUp") button.props.onKeyDown(enter); else button.props.onPointerDown({ pointerId: 1 });
    hold(500);
    button.props[end]({ pointerId: 1 });
    hold(2000);
    assert.equal(held, 0);
  });
}

test("a second finger mid-hold cancels the stop", () => {
  mount();
  let held = 0;
  const button = render({ onHeld: () => held++ });
  button.props.onPointerDown({ pointerId: 1, isPrimary: true });
  hold(500);
  button.props.onPointerDown({ pointerId: 2, isPrimary: false });
  hold(2000);
  assert.equal(held, 0);
});
