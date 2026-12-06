import assert from "node:assert/strict";
import { test } from "node:test";
import { Children, createElement, isValidElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const graph = loader({ stubs: { "ui/Tip": { Tip: ({ children }) => children } } });
const { Tabs } = await graph.namespace("ui/Tabs.tsx");
const { Segmented } = await graph.namespace("ui/Segmented.tsx");

const find = (node, match) => {
  if (!isValidElement(node)) return null;
  if (match(node)) return node;
  let found = null;
  Children.forEach(node.props.children, (child) => { found ??= find(child, match); });
  return found;
};

// Renders a row and returns its markup and a key press on it: `at` is the option the key is pressed on; the press
// returns what was chosen and which option took focus. A key the row takes stops there, so a list around it (the
// Runs menu moves its rows on the same keys) does not act on it too.
function row(Row, props) {
  let tree;
  const html = renderToStaticMarkup(createElement(() => (tree = Row(props))));
  const group = find(tree, (el) => el.props.onKeyDown);
  const press = (key, at) => {
    const focused = [];
    const options = props.items.map((_, i) => ({ focus: () => focused.push(i) }));
    let prevented = false, stopped = false;
    group.props.onKeyDown({ key, target: options[at], currentTarget: { querySelectorAll: () => options },
      preventDefault: () => { prevented = true; }, stopPropagation: () => { stopped = true; } });
    assert.equal(stopped, prevented, "a key the row takes goes no further, and one it leaves reaches the page");
    return { chosen: picked.splice(0), focused, prevented };
  };
  return { html, press };
}
const picked = [];
const onChange = (id) => picked.push(id);
const stops = (html, role) => [...html.matchAll(new RegExp(`role="${role}"[^>]*tabindex="(-?\\d)"|tabindex="(-?\\d)"[^>]*role="${role}"`, "g"))].map((m) => m[1] ?? m[2]);

test("tabs are one Tab stop at the open tab; the arrow keys open and focus the next, wrapping and passing a disabled one", () => {
  const items = [{ id: "a", label: "A" }, { id: "b", label: "B", disabled: true }, { id: "c", label: "C" }];
  const { html, press } = row(Tabs, { items, value: "a", onChange, label: "Views" });
  assert.deepEqual(stops(html, "tab"), ["0", "-1", "-1"]);
  assert.deepEqual(press("ArrowRight", 0), { chosen: ["c"], focused: [2], prevented: true });
  assert.deepEqual(press("ArrowRight", 2), { chosen: ["a"], focused: [0], prevented: true });
  assert.deepEqual(press("ArrowLeft", 0), { chosen: ["c"], focused: [2], prevented: true });
  assert.deepEqual(press("End", 0), { chosen: ["c"], focused: [2], prevented: true });
  assert.deepEqual(press("Home", 2), { chosen: ["a"], focused: [0], prevented: true });
  assert.deepEqual(press("Enter", 0), { chosen: [], focused: [], prevented: false });
});

test("a key pressed off the tabs, on a control held beside the open one, moves nothing", () => {
  const items = [{ id: "a", label: "A" }, { id: "b", label: "B" }];
  const { press } = row(Tabs, { items, value: "a", onChange, label: "Views" });
  assert.deepEqual(press("ArrowRight", 5), { chosen: [], focused: [], prevented: false });
});

test("with no tab open, the first that can open is the Tab stop", () => {
  const items = [{ id: "a", label: "A", disabled: true }, { id: "b", label: "B" }];
  const { html } = row(Tabs, { items, value: null, onChange, label: "Views" });
  assert.deepEqual(stops(html, "tab"), ["-1", "0"]);
});

test("a radio group is one Tab stop at its choice; the arrow keys in either axis move the choice", () => {
  const items = [{ id: "x", label: "X" }, { id: "y", label: "Y" }, { id: "z", label: "Z" }];
  const { html, press } = row(Segmented, { items, value: "y", onChange, label: "Side" });
  assert.deepEqual(stops(html, "radio"), ["-1", "0", "-1"]);
  assert.deepEqual(press("ArrowDown", 1), { chosen: ["z"], focused: [2], prevented: true });
  assert.deepEqual(press("ArrowUp", 1), { chosen: ["x"], focused: [0], prevented: true });
  assert.deepEqual(press("ArrowLeft", 0), { chosen: ["z"], focused: [2], prevented: true });
});
