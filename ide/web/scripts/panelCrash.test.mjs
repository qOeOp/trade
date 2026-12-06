import assert from "node:assert/strict";
import { test } from "node:test";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

// One region whose render throws says so in its own place, with a Retry, and draws again when it shows something
// else (#4291). Server rendering skips error boundaries, so the boundary's two steps are called directly.
const { Crashed } = await loader({ sources: ["ui/Crashed", "ui/TextButton"] }).namespace("ui/Crashed.tsx");
const failed = (props) => {
  const boundary = new Crashed(props);
  boundary.state = { ...boundary.state, ...Crashed.getDerivedStateFromError(new TypeError("x is undefined")) };
  return renderToStaticMarkup(boundary.render());
};

test("a region keeps its error while it shows the same thing, and draws again when one part of what it shows changes", () => {
  const view = {}, state = { error: new Error("e"), stack: "", reset: [view, "v@1", 3] };
  assert.equal(Crashed.getDerivedStateFromProps({ reset: [view, "v@1", 3] }, state), null);
  assert.deepEqual(Crashed.getDerivedStateFromProps({ reset: [view, "v@1", 4] }, state), { error: null, stack: "", reset: [view, "v@1", 4] });
  assert.equal(Crashed.getDerivedStateFromProps({ reset: [{}, "v@1", 3] }, state)?.error, null, "a new view draws it again");
});

test("a named region shows its name, the error and a Retry, not the page's crash screen", () => {
  const html = failed({ name: "Details", reset: null, children: null });
  assert.match(html, /Details stopped drawing/);
  assert.match(html, /TypeError: x is undefined/);
  assert.match(html, />Retry</);
  assert.doesNotMatch(html, /Reload the page/);
  assert.match(failed({ reset: null, children: null }), /Reload the page/, "the root keeps its crash screen");
});
